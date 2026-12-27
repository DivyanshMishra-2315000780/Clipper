# Known limitations

- No hosted authentication, tenant API, verified licenses, provider-ready delivery, billing, live analytics certification or staging deployment. Do not expose legacy endpoints publicly.
- Legacy remote queue entries are drafts. Scheduling is unavailable. Spotlight produces local bundles. Do not restart old workers against a live library during a rehearsal.
- File validation checks metadata and chunk integrity by length. Full sandboxed decode, source checksums on direct upload, crash reconciliation between rename and commit and distributed upload locking remain open.
- The strict workflow requires Windows speech synthesis, FFmpeg and real tiny model files. Only CPU inference checked. No licensed editorial benchmark or quality guarantee.
- Existing Git history includes generated subtitles, transcripts and thumbnails. No content removed. The environment and build copies under .tmp are local only.

PostgreSQL is a separate foundation. No login or application role provisioning, verified OIDC principal, hosted API, full asset import or provider grants. The catalog importer hashes originals, does not copy them and expects a trusted frozen snapshot. The legacy editor still uses SQLite.

The local analytics endpoint still scans historical samples, has no scheduled sync or per-tenant retention, and cannot repair ambiguous historical channel bindings. Live YouTube sync was not used. No earnings or performance guarantees.

The session writer is not connected to a managed identity provider. There is no public sign-in, logout endpoint or tenant UI yet. No production role or credential provisioning. No three-channel transfer proof or live upload. The sandbox isolates local files but is not a network sandbox. Keep it loopback-only and free of credentials. Every run retains its isolated directory under .tmp.
