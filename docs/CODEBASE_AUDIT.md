# Independent local audit

Compared Git to the pinned source. Inventory confirmed 103 tracked generated files (27 subtitles, 60 thumbnails, 16 transcripts). The local SQLite library and model folder exist. No live rows read. Appendix A and B in the master provide file and route inventory.

|Area|Decision and observed path|
|---|---|
|Startup and configuration|REPAIR backend/config.py and main.py. Settings were rebound on save and imported modules kept stale objects. Static assets and Uvicorn exercised locally. run.py starts embedded workers and initializes the database, so use isolated paths.|
|Ingestion and rights|REPAIR upload_videos and complete_chunked_upload. Previously promoted incomplete or unverified inputs. REFACTOR discovery_engine.refresh_recommendations and youtube_intel for provenance. Curated scores do not establish trend velocity or rights.|
|Analysis and editing|KEEP _score_story_candidate, _pick_distinct_highlights, shot_planner, subtitle_engine, editing_engine, thumbnail_metadata and longform_engine as regression targets. REMOVE generated speech placeholders in _transcribe_chunked. REFACTOR coverage, silent video and semantic QC after the delivery proof.|
|Identity and persistence|BUILD identity, membership and grants. REPLACE SCHEMA_SQL platform uniqueness in the new database. Existing social_oauth callback, refresh and disconnect operate by platform. No verified tenant boundary.|
|Jobs and publishing|REPLACE worker_queue._claim_next_job for hosted operation. Local process lock cannot fence replicas. enqueue_publish_item selects by platform. Old publish_item_job did not check due time. TikTok initialization and private transfer outcomes are insufficient proof of public visibility. Hold remote posting and keep local exports.|
|Reporting|REPAIR analytics_engine.get_analytics_summary and sync_youtube_published_metrics. Repeated snapshots counted as posts, sync truncated after 25 and global insights affected selection.|
|UI and operations|KEEP React/Vite and studio pages. REFACTOR App.tsx aggregate polling, account selection and platform-specific controls. BUILD independent health, durable outbox, least-privilege roles, CI locks, deployment and recovery drills. No hosted services provisioned.|

Compared aa0bf57 with 82aeea0. Legacy platform-only OAuth updates, Short and Longform queue controls, dashboard polling and worker startup remain confined to local SQLite. Legacy publish_item_job holds external actions. Tenant distribution uses only explicit workspace/account UUIDs. Concurrent uncommitted legacy backend and reliability work is outside this change.
