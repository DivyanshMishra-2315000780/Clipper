"""Project graph for the frozen rehearsal. Never enqueue or activate historical work."""
from datetime import datetime
import json
import math
import sqlite3
from uuid import UUID, uuid5

from backend.tenant.archive import Archive


PROJECT_FILES = {
    "short": {"raw_clip_path": "clips", "edited_clip_path": "clips",
              "subtitle_srt_path": "subtitles", "subtitle_ass_path": "subtitles"},
    "longform": {"output_path": "longform", "subtitle_path": "subtitles"},
}
COMMON_FILES = {"export_path": "exports", "thumbnail_path": "thumbnails"}
COMMON_FIELDS = ("title", "description", "title_alternatives_json", "hashtags_json", "created_at", "updated_at")
EDIT_FIELDS = {
    "short": ("start_time", "end_time", "duration", "purpose", "caption", "cover_text", "editing_style",
              "subtitle_preset", "language", "subtitle_config_json", "keywords_json", "shot_plan_json",
              "subtitle_cues_json", "quality_report_json", "editing_rationale", "platform_metadata_json",
              "narrative_breakdown_json", "criteria_scores_json", "highlight_id", "cycle_id", "clip_index"),
    "longform": ("target_bracket", "actual_duration", "seo_keywords_json", "chapters_json", "pinned_comment",
                 "selected_sections_json", "editing_config_json"),
}


def _metadata(row, fields):
    data = {}
    for key in fields:
        if key in row.keys():
            value = row[key]
            data[key] = json.loads(value) if value and key.endswith("_json") else value
    return data


def collect_library(sql: sqlite3.Connection, archive: Archive, wid: UUID, tables: dict):
    sources = {s["legacy_id"]: s for s in tables["legacy_sources"]}
    publications = {p["legacy_id"]: p for p in tables["legacy_publications"]}
    projects, assets, links = [], [], []
    tables.update(legacy_projects=projects, legacy_assets=assets, legacy_publication_projects=links)

    def row_for(table, key, source_id):
        return dict(id=uuid5(wid, f"{table}:{key}"), workspace_id=wid, legacy_id=key, source_id=source_id)

    def asset(source_id, project_id, kind, blob):
        key = f"{project_id or source_id}:{kind}"
        assets.append(dict(row_for("legacy_assets", key, source_id),
                           project_id=project_id, kind=kind, **blob))

    for row in sql.execute("SELECT * FROM videos ORDER BY id"):
        source = sources[row["id"]]
        digest = source["sha256"]
        asset(source["id"], None, "original", dict(sha256=digest, size_bytes=source["size_bytes"],
                                                   object_key=f"{wid}/{digest}" if digest else None))
        fields = ("title", "duration_seconds", "width", "height", "fps", "format", "source_type",
                  "content_domain", "timeline_json", "speakers_json")
        asset(source["id"], None, "source_metadata", archive.metadata(_metadata(row, fields)))
        if row["audio_path"]:
            asset(source["id"], None, "audio", archive.media("audio", row["audio_path"]))

    for row in sql.execute("""SELECT id, video_id, language, full_text, segments_json, engine_used, chunk_count
                              FROM transcripts ORDER BY id"""):
        data = _metadata(row, row.keys())
        asset(sources[row["video_id"]]["id"], None, "transcript", archive.metadata(data))

    project_ids = {}
    for kind, table in (("short", "clips"), ("longform", "longform_projects")):
        for row in sql.execute(f"SELECT * FROM {table} ORDER BY id"):
            source_id = sources[row["video_id"]]["id"]
            key = f"{kind}:{row['id']}"
            fields = row_for("legacy_projects", key, source_id)
            project_id = fields["id"]
            project_ids[key] = project_id
            if kind == "short":
                start, end = row["start_time"], row["end_time"]
                if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end):
                    raise ValueError("Invalid clip interval")
            stamp = datetime.fromisoformat(row["updated_at"])
            if stamp.utcoffset() is None:
                raise ValueError("Ambiguous project timestamp")
            projects.append(dict(fields, kind=kind, historical_status=row["status"], source_updated_at=stamp))
            definition = _metadata(row, COMMON_FIELDS + EDIT_FIELDS[kind])
            asset(source_id, project_id, "definition", archive.metadata(definition))
            for column, directory in (COMMON_FILES | PROJECT_FILES[kind]).items():
                # Only a ready project is expected to have a completed output.
                required = column in {"edited_clip_path", "output_path"} and row["status"] == "ready"
                if row[column] or required:
                    asset(source_id, project_id, column.removesuffix("_path"), archive.media(directory, row[column]))

    for row in sql.execute("SELECT id, clip_id, longform_id FROM publish_queue ORDER BY id"):
        if row["clip_id"] or row["longform_id"]:
            key = "short:" + row["clip_id"] if row["clip_id"] else "longform:" + row["longform_id"]
            post = publications[row["id"]]
            links.append(dict(row_for("legacy_publication_projects", row["id"], post["source_id"]),
                              project_id=project_ids[key], publication_id=post["id"]))
