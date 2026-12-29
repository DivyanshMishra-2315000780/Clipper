"""Offline admission of a reviewed MP4 and evidence into a private workspace archive."""

import argparse
from datetime import UTC, datetime
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
from typing import Literal
from uuid import UUID

from imageio_ffmpeg import get_ffmpeg_exe
from pydantic import Field
from sqlalchemy import create_engine

from backend.services.sequence import Sequence, Strict
from backend.tenant.archive import Archive
from backend.tenant.database import workspace_transaction
from .ledger import register_asset, one
from .policy import Metadata, Model, Rights


class Review(Model):
    source: str = Field(min_length=1)
    reviewer: str = Field(min_length=1)
    workspace: UUID
    render_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    evidence_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    lineage_sha256: str | None = Field(None, pattern="^[a-f0-9]{64}$")
    qc_passed: Literal[True]
    rights_confirmed: Literal[True]
    metadata: Metadata
    rights: Rights


def inspect_render(path: Path, seconds: float):
    # No playlist, network or external input formats. Decode both streams outside the DB transaction.
    common = ["-v", "error", "-protocol_whitelist", "file", "-f", "mov", "-i", str(path)]
    probe = subprocess.run(
        ["ffprobe", *common, "-show_entries", "format=duration:stream=codec_type,codec_name", "-of", "json"],
        check=True,
        capture_output=True,
        timeout=30,
    )
    info = json.loads(probe.stdout)
    tracks = sorted((s["codec_type"], s["codec_name"]) for s in info["streams"])
    if (
        tracks != [("audio", "aac"), ("video", "h264")]
        or abs(float(info["format"]["duration"]) - seconds) > 0.1
    ):
        raise ValueError("Require a matching H.264/AAC render")
    subprocess.run(
        [
            get_ffmpeg_exe(),
            "-nostdin",
            "-xerror",
            "-threads",
            "2",
            *common,
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            "-abort_on",
            "empty_output_stream",
            "-f",
            "null",
            "-",
        ],
        check=True,
        capture_output=True,
        timeout=1800,
    )


class AssemblyChecks(Strict):
    video: dict
    audio: dict = Field(min_length=1)
    duration_delta_ms: float = Field(ge=0, le=80)
    start_delta_ms: float = Field(ge=0, le=80)
    lufs: float | None
    peak_dbtp: float | None
    speech_target: bool
    source_sha256: dict[str, str]
    sha256: str
    decisions_sha256: str


class AssemblyRecord(Strict):
    source: str = Field(pattern=r"^assembly:[a-zA-Z0-9_-]{1,96}:[1-9][0-9]*$")
    edit: Sequence
    checks: AssemblyChecks


def verify_lineage(archive: Archive, review: Review):
    if not review.source.startswith("assembly:") or not review.lineage_sha256:
        raise ValueError("Assembly review requires a matching lineage digest")
    path = archive.root / "lineage.json"
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 16_000_000:
        raise ValueError("Missing or invalid assembly evidence")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != review.lineage_sha256:
        raise ValueError("Assembly evidence changed")
    record = AssemblyRecord.model_validate_json(raw)
    checks, edit = record.checks, record.edit
    sources = {clip.source for track in edit.tracks for clip in track.clips if clip.source}
    if (
        not sources
        or set(checks.source_sha256) != sources
        or record.source != review.source
        or checks.sha256 != review.render_sha256
        or checks.decisions_sha256 != edit.decision_digest()
        or abs(edit.duration - 1000 * review.metadata.seconds) > 100
        or checks.audio.get("codec_type") != "audio"
        or checks.video.get("codec_type") != "video"
    ):
        raise ValueError("Review does not match checked assembly")
    for key in sources:
        source = archive.root / "sources" / key
        if source.resolve() != source or not source.is_file():
            raise ValueError("Frozen source evidence unavailable")
        with source.open("rb") as f:
            if file_digest(f, "sha256").hexdigest() != checks.source_sha256[key]:
                raise ValueError("Reviewed source changed")
    archive.store(BytesIO(raw))


def admit(engine, workspace: UUID, frozen: Path, store: Path):
    archive = Archive(frozen, store, workspace)
    review_file, video, evidence = [archive.root / s for s in ("review.json", "render.mp4", "license.bin")]
    if any(p.resolve() != p or not p.is_file() for p in (review_file, video, evidence)):
        raise ValueError("Use regular files in the review folder")
    review = Review.model_validate_json(review_file.read_bytes(), strict=True)
    rights = review.rights
    if (
        review.workspace != workspace
        or rights.expires <= datetime.now(UTC)
        or not rights.modifications
        or not rights.derivatives
        or not rights.platforms
        or not rights.territory
    ):
        raise ValueError("Check workspace and current derivative permissions")
    if review.source.startswith("assembly:") or review.lineage_sha256 is not None:
        verify_lineage(archive, review)
    for path, expected in [(video, review.render_sha256), (evidence, review.evidence_sha256)]:
        with path.open("rb") as src:
            if file_digest(src, "sha256").hexdigest() != expected:
                raise ValueError("The reviewed bytes have changed")
            src.seek(0)
            obj = archive.store(src)
            if obj["sha256"] != expected:
                raise ValueError("File changed while staging")
    staged = archive.folder / review.render_sha256
    inspect_render(staged, review.metadata.seconds)
    evidence_record = review.model_dump(mode="json")
    if review.lineage_sha256 is None:
        evidence_record.pop("lineage_sha256")
    receipt = archive.metadata(evidence_record)["sha256"]
    rights = rights.model_copy(update={"evidence": receipt})
    with workspace_transaction(engine, workspace) as c:
        existing = one(
            c,
            "SELECT id,rights,revoked_at FROM distribution_assets WHERE fingerprint=:f",
            f=review.render_sha256,
        )
        if existing:
            if existing["revoked_at"] or existing["rights"]["evidence"] != receipt:
                raise ValueError("Existing asset requires operator review")
            return existing["id"]
        return register_asset(
            c,
            workspace,
            review.source,
            review.render_sha256,
            staged.stat().st_size,
            review.metadata,
            rights,
            ready=True,
            qc=True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=UUID, required=True)
    parser.add_argument("--frozen", type=Path, required=True)
    parser.add_argument("--store", type=Path, required=True)
    args = parser.parse_args()
    try:
        engine = create_engine(os.environ["CLIPPER_INTAKE_DSN"], hide_parameters=True)
        try:
            print(admit(engine, args.workspace, args.frozen, args.store))
        finally:
            engine.dispose()
    except Exception:
        raise SystemExit("Admission failed. Check private inputs, review, media tools and role.") from None


if __name__ == "__main__":
    main()
