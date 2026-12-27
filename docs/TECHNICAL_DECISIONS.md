# Engineering decisions

- Keep legacy SQLite for the local editor. No automatic production import or second active writer. PostgreSQL is a separate migration target.
- Set CLIPPER_ENV_FILE before importing backend.config for isolated runs. Tests clear developer settings, choose separate media and SQLite paths, and use offline local speech weights. Keep previously imported Settings references current on refresh.
- A file extension, user upload or license label cannot verify publication rights. New uploads start unverified. Legacy platform-only grants cannot establish destination-specific approval. Hold external transfers while preserving drafts, legacy adapter code and local Spotlight export. Reject scheduled writes explicitly until a due dispatcher exists.
- Use bounded per-session lock stripes for local upload writes and finalization. Validate indexes, exact lengths, coverage, dimensions and duration before moving a partial file. Restore it if database insertion fails. This assumes one local API process.
- Keep already tracked media intact. Ignore new storage artifacts, SQLite sidecars and TypeScript build state. Use an isolated frontend copy for builds.
