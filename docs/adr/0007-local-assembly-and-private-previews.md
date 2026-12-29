# ADR 0007 · Local decisions and authenticated previews

## Decision

Keep local editing and hosted distribution separate. Sequence format 2 stores decisions as immutable local revisions, with derived files and QC linked after successful rendering. Inspection draws the same frame as export. Existing Timeline revisions stay intact. Local approval votes have no effect on publishing.

Enable hosted playback only for reviewed distribution objects. Supply CLIPPER_REVIEW_ARCHIVE as the trusted, read-only archive root in the tenant process. The existing offline admission tool checks independent rights and QC evidence and produces content-addressed files under the workspace ID. The tenant route verifies session, membership, role, RLS scope, readiness, QC, revocation and expiry, then verifies object path, size and digest before serving a JPEG or MP4 range. Nothing mounts the private directory as static content. A new request checks permissions again, including poster cache hits. The integrity check reads the object on each request and may be expensive at high concurrency.

## Operation and rollback

Rehearse migration 0009 and grants in backend/delivery/operator.sql on a disposable copy first. Run tests/tenant/test_distribution.py and the tenant browser tests. Keep external transfers disabled. The preview route returns unavailable without the configured archive. Unset CLIPPER_REVIEW_ARCHIVE and restart the tenant service to disable it. For application rollback use the previous build with its original contract, retaining additive folder tables and local assemblies. Do not downgrade by dropping project or review data.

Production object-store streaming, managed credentials, signed-off admission from local edits, authorized provider receipts and independent editorial results remain outside local verification.
