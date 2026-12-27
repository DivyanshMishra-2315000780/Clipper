"""Persistent SQLite-backed background worker queue with pause, cancel, retry, and recovery."""

from __future__ import annotations

import json
import threading
import time
import traceback
import uuid
from typing import Any, Callable, Dict, Optional

from backend.database import db_session, get_app_setting, log_activity, set_app_setting, utc_now_iso

JobHandler = Callable[[str, str, Dict[str, Any], Callable[[float, str], None]], Any]


class WorkerQueue:
    def __init__(self) -> None:
        self._handlers: Dict[str, JobHandler] = {}
        self._stop_event = threading.Event()
        self._threads: list[threading.Thread] = []
        self._lock = threading.Lock()
        self._active_cancelled: set[str] = set()

    def register_handler(self, job_type: str, handler: JobHandler) -> None:
        self._handlers[job_type] = handler

    def is_paused(self) -> bool:
        return bool(get_app_setting("global_paused", False))

    def set_paused(self, paused: bool) -> None:
        set_app_setting("global_paused", bool(paused))
        log_activity(
            "warning" if paused else "info",
            "system",
            "Global processing PAUSED by user" if paused else "Global processing RESUMED by user",
        )

    def enqueue(
        self,
        job_type: str,
        target_id: str,
        payload: Optional[Dict[str, Any]] = None,
        max_attempts: int = 3,
    ) -> Dict[str, Any]:
        with db_session() as conn:
            # Prevent duplicate concurrent/queued jobs for the same target
            conflict_types = (job_type, "youtube_import") if job_type == "analyze_video" else (job_type,)
            placeholders = ",".join("?" for _ in conflict_types)
            existing = conn.execute(
                f"""
                SELECT * FROM jobs
                WHERE target_id = ? AND job_type IN ({placeholders}) AND status IN ('queued', 'running')
                ORDER BY created_at DESC LIMIT 1
                """,
                (target_id, *conflict_types),
            ).fetchone()
            if existing:
                return dict(existing)

            job_id = f"job_{uuid.uuid4().hex[:12]}"
            now = utc_now_iso()
            conn.execute(
                """
                INSERT INTO jobs (id, job_type, target_id, payload_json, status, progress, stage_message, attempts, max_attempts, created_at)
                VALUES (?, ?, ?, ?, 'queued', 0, 'Queued', 0, ?, ?)
                """,
                (job_id, job_type, target_id, json.dumps(payload or {}), max_attempts, now),
            )
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        log_activity("info", "queue", f"Enqueued {job_type} for {target_id}", {"job_id": job_id})
        return dict(row)

    def update_progress(self, job_id: str, progress: float, stage_message: str) -> None:
        if job_id in self._active_cancelled:
            raise InterruptedError("Job cancelled by user")
        with db_session() as conn:
            conn.execute(
                "UPDATE jobs SET progress = ?, stage_message = ? WHERE id = ?",
                (round(max(0.0, min(100.0, progress)), 1), stage_message, job_id),
            )

    def cancel_job(self, job_id: str) -> bool:
        with self._lock:
            self._active_cancelled.add(job_id)
        with db_session() as conn:
            cur = conn.execute(
                """
                UPDATE jobs
                SET status = 'cancelled', stage_message = 'Cancelled by user', finished_at = ?
                WHERE id = ? AND status IN ('queued', 'running', 'paused')
                """,
                (utc_now_iso(), job_id),
            )
            changed = cur.rowcount > 0
        if changed:
            log_activity("warning", "queue", f"Cancelled job {job_id}")
        return changed

    def retry_job(self, job_id: str) -> bool:
        with self._lock:
            self._active_cancelled.discard(job_id)
        with db_session() as conn:
            cur = conn.execute(
                """
                UPDATE jobs
                SET status = 'queued', progress = 0, stage_message = 'Retry queued',
                    error_message = NULL, started_at = NULL, finished_at = NULL
                WHERE id = ? AND status IN ('failed', 'cancelled')
                """,
                (job_id,),
            )
            changed = cur.rowcount > 0
        if changed:
            log_activity("info", "queue", f"Retried job {job_id}")
        return changed

    def start(self, num_workers: int = 2) -> None:
        if self._threads:
            return
        self._stop_event.clear()
        for i in range(max(1, num_workers)):
            t = threading.Thread(target=self._worker_loop, name=f"clipforge-worker-{i}", daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self) -> None:
        self._stop_event.set()
        for t in self._threads:
            t.join(timeout=2.0)
        self._threads.clear()

    def _claim_next_job(self) -> Optional[Dict[str, Any]]:
        if self.is_paused():
            return None
        with self._lock:
            with db_session() as conn:
                row = conn.execute(
                    """
                    SELECT * FROM jobs
                    WHERE status = 'queued'
                      AND target_id NOT IN (SELECT target_id FROM jobs WHERE status = 'running')
                    ORDER BY created_at ASC
                    LIMIT 1
                    """
                ).fetchone()
                if not row:
                    return None
                job_id = row["id"]
                now = utc_now_iso()
                conn.execute(
                    """
                    UPDATE jobs
                    SET status = 'running', attempts = attempts + 1, started_at = COALESCE(started_at, ?),
                        stage_message = 'Starting...'
                    WHERE id = ? AND status = 'queued'
                    """,
                    (now, job_id),
                )
                updated = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
                return dict(updated) if updated else None

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                job = self._claim_next_job()
                if not job:
                    time.sleep(0.8)
                    continue
                self._execute_job(job)
            except Exception:
                time.sleep(1.0)

    def _execute_job(self, job: Dict[str, Any]) -> None:
        job_id = job["id"]
        job_type = job["job_type"]
        target_id = job["target_id"]
        payload = json.loads(job.get("payload_json") or "{}")
        handler = self._handlers.get(job_type)

        if not handler:
            with db_session() as conn:
                conn.execute(
                    """
                    UPDATE jobs SET status = 'failed', error_message = ?, finished_at = ?
                    WHERE id = ?
                    """,
                    (f"No handler registered for job_type={job_type}", utc_now_iso(), job_id),
                )
            return

        def progress_cb(pct: float, msg: str) -> None:
            self.update_progress(job_id, pct, msg)

        try:
            handler(job_id, target_id, payload, progress_cb)
            with db_session() as conn:
                row = conn.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()
                if row and row["status"] == "cancelled":
                    return
                conn.execute(
                    """
                    UPDATE jobs
                    SET status = 'completed', progress = 100.0, stage_message = 'Completed',
                        error_message = NULL, finished_at = ?
                    WHERE id = ?
                    """,
                    (utc_now_iso(), job_id),
                )
            log_activity("info", "queue", f"Completed {job_type} ({job_id})")
        except InterruptedError:
            with db_session() as conn:
                conn.execute(
                    "UPDATE jobs SET status = 'cancelled', stage_message = 'Cancelled', finished_at = ? WHERE id = ?",
                    (utc_now_iso(), job_id),
                )
        except Exception as exc:
            err_text = f"{exc}\n{traceback.format_exc()[-800:]}"
            with db_session() as conn:
                row = conn.execute("SELECT attempts, max_attempts FROM jobs WHERE id = ?", (job_id,)).fetchone()
                attempts = row["attempts"] if row else 1
                max_attempts = row["max_attempts"] if row else 3
                if attempts < max_attempts:
                    conn.execute(
                        """
                        UPDATE jobs
                        SET status = 'queued', stage_message = ?, error_message = ?
                        WHERE id = ?
                        """,
                        (f"Retrying ({attempts}/{max_attempts}) after error: {exc}", err_text, job_id),
                    )
                    time.sleep(min(6.0, attempts * 2.0))
                else:
                    conn.execute(
                        """
                        UPDATE jobs
                        SET status = 'failed', stage_message = 'Failed', error_message = ?, finished_at = ?
                        WHERE id = ?
                        """,
                        (err_text, utc_now_iso(), job_id),
                    )
            log_activity("error", "queue", f"Job {job_id} ({job_type}) error: {exc}")


worker_queue = WorkerQueue()
