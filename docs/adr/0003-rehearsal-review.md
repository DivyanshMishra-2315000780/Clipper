# Review a sealed rehearsal before planning a cutover

A successful two-pass operator run stores a single digest and summary per workspace under a transaction-scoped advisory lock. No update or delete grants are needed. Recheck imported row counts before recording. Refuse to append mappings in a sealed workspace. Replays compare both records and object bytes. Keep partial work and any failed candidate for operator review. A new freeze should use its own rehearsal workspace.

Only the operator needs the complete manifest. The hosted reader can select the workspace, timestamp and count columns. RLS, current membership, role and MFA checks apply on every request. The UI labels omissions and unassigned history for review and never enables delivery. A missing receipt returns null and the UI omits the report.

Use a separate offline candidate tree for a later freeze. Compare supported rows by original IDs, preserving source relationships and comparing content hashes even when database bytes are unchanged. Return additions, removals and changes as private evidence. No write to the sealed catalog and no delivery changes. The operator must still establish an actual write freeze, confirm the scope of additional data and reconcile remote effects before any authorized live switch.
