"""12-Hour Application-Level Publishing Authorization & Mode Manager."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict

from backend.database import db_session, log_activity, set_app_setting, utc_now_iso


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def get_publishing_auth_status() -> Dict[str, Any]:
    """Check current 12-hour authorization status, auto-expiring if > 12h elapsed."""
    now = datetime.now(timezone.utc)
    just_expired = False
    with db_session() as conn:
        row = conn.execute("SELECT * FROM publishing_authorization WHERE id = 1").fetchone()
        if not row:
            return {
                "mode": "approval",
                "is_authorized": False,
                "emergency_stopped": False,
                "started_at": None,
                "expires_at": None,
                "remaining_seconds": 0,
                "expired": True,
                "reason": "Not initialized",
            }
        data = dict(row)
        expires_dt = _parse_iso(data.get("expires_at"))
        is_auth = bool(data["is_authorized"]) and not bool(data["emergency_stopped"])
        expired = False
        remaining = 0

        if is_auth and expires_dt:
            delta = (expires_dt - now).total_seconds()
            if delta <= 0:
                # 12-hour session expired -> pause publishing, allow video processing to continue
                is_auth = False
                expired = True
                just_expired = True
                exp_reason = "12-hour publishing authorization expired. Please renew permission."
                data["reason"] = exp_reason
                conn.execute(
                    """
                    UPDATE publishing_authorization
                    SET is_authorized = 0, reason = ?
                    WHERE id = 1
                    """,
                    (exp_reason,),
                )
            else:
                remaining = int(delta)
        elif not is_auth:
            expired = True

    if just_expired:
        log_activity("warning", "authorization", "12-hour publishing authorization expired; publishing paused")

    return {
        "mode": data["mode"],
        "is_authorized": is_auth,
        "emergency_stopped": bool(data["emergency_stopped"]),
        "started_at": data.get("started_at"),
        "expires_at": data.get("expires_at"),
        "revoked_at": data.get("revoked_at"),
        "remaining_seconds": remaining,
        "expired": expired,
        "reason": data.get("reason", ""),
    }


def authorize_publishing_session(mode: str = "approval") -> Dict[str, Any]:
    """Grant 12-hour application-level publishing permission."""
    if mode not in ("manual", "approval", "autonomous"):
        raise ValueError("Invalid publishing mode")
    now = datetime.now(timezone.utc)
    expires = now + timedelta(hours=12)
    with db_session() as conn:
        conn.execute(
            """
            UPDATE publishing_authorization
            SET mode = ?, is_authorized = 1, emergency_stopped = 0,
                started_at = ?, expires_at = ?, revoked_at = NULL,
                reason = 'Active 12-hour publishing session authorized by user'
            WHERE id = 1
            """,
            (mode, now.isoformat(), expires.isoformat()),
        )
    set_app_setting("approval_mode", mode)
    log_activity("info", "authorization", f"12-hour publishing session authorized (mode={mode})")
    return get_publishing_auth_status()


def pause_publishing_session(reason: str = "Paused by user") -> Dict[str, Any]:
    with db_session() as conn:
        conn.execute(
            """
            UPDATE publishing_authorization
            SET is_authorized = 0, revoked_at = ?, reason = ?
            WHERE id = 1
            """,
            (utc_now_iso(), reason),
        )
    log_activity("warning", "authorization", f"Publishing session paused: {reason}")
    return get_publishing_auth_status()


def emergency_stop_publishing() -> Dict[str, Any]:
    """Immediate emergency halt for all publishing operations."""
    now = utc_now_iso()
    with db_session() as conn:
        conn.execute(
            """
            UPDATE publishing_authorization
            SET is_authorized = 0, emergency_stopped = 1, revoked_at = ?,
                reason = 'EMERGENCY STOP activated by user'
            WHERE id = 1
            """,
            (now,),
        )
        # Move any queued 'publishing' or 'scheduled' items back to pending_approval
        conn.execute(
            """
            UPDATE publish_queue
            SET status = 'pending_approval', error_message = 'Halted by emergency stop'
            WHERE status IN ('approved', 'scheduled', 'publishing')
            """
        )
    log_activity("error", "authorization", "EMERGENCY STOP PUBLISHING triggered by user")
    return get_publishing_auth_status()


def can_execute_publish(is_manual_trigger: bool = False) -> tuple[bool, str]:
    """Enforce 12-hour authorization gate, emergency stop, and mode rules."""
    status = get_publishing_auth_status()
    if status["emergency_stopped"]:
        return False, "Emergency STOP PUBLISHING is active. Clear by re-authorizing a 12-hour session."
    if not status["is_authorized"]:
        return False, status["reason"] or "12-hour publishing authorization is not active or has expired."
    if status["mode"] == "manual" and not is_manual_trigger:
        return False, "Publishing mode is set to Manual; trigger publishing explicitly."
    return True, "Authorized"
