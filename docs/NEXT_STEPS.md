# Next engineering task

Gate 2 is active. The OIDC callback, sign-out and account switcher passed local browser tests. Verify a real issuer only in authorized staging. Do not expose legacy routes.

Next implement and test single-writer fencing with crash recovery on isolated databases. Include a suspended delivery state and a receipt-reconciliation hold before rollback. Reconcile reporting retention and stage a restore with operator-approved inputs. Require explicit authorization before moving live data. Keep unassigned history inert. Implement destination grants, durable due scheduling and the three-channel concurrency and failure matrix before enabling provider transfers.

Completed locally: isolated editing baseline, cumulative analytics correction, PostgreSQL catalog replay, tenant membership checks and a separate read-only account endpoint, verified project archive, private rehearsal receipts, administrator summary and offline change preview. See TEST_RESULTS.md.
