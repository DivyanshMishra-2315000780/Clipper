# Archive frozen editor data separately from executable work

Use a dedicated workspace for each frozen rehearsal. Keep the existing catalog-only entry point for diagnosis. The full path reads checkpointed SQLite in immutable mode, uses only the filename component inside a fixed backup directory for each type, and requires offset-aware timestamps. Capture editor fields through an allowlist. Leave legacy authorization, credentials, jobs and rights assertions behind.

Use deterministic workspace UUIDs for projects, asset references and publication links. Composite keys bind the workspace and source. A historical project cannot grant rights. A publication retains its remote ID but has no destination assignment. New UUIDs for short and long-form projects include the kind even when legacy IDs coincide.

Keep bytes under a workspace UUID and SHA-256 in operator-private local storage. Flush a same-directory temporary file, link without replacement and re-read the target. Deduplicate identical objects only inside each workspace. On failure a complete unreferenced object may remain for reconciliation. Database rollback cannot undo file operations. Preserve existing objects, including suspect ones. Two equivalent passes yield a content-addressed private manifest. A copied tree can be checked using its separately saved digest. A complete manifest documents known omissions and does not authorize cutover.

This local adapter assumes trusted, offline, access-controlled trees with hard link support and Python 3.13. Protect copies and manifests as sensitive data. Cloud storage permissions, lifecycle and authorized staging restore remain separate gates.
