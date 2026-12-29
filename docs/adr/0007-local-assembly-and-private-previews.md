# ADR 0007 · Local decisions and authenticated previews

## Decision

Keep local editing and hosted distribution separate. Sequence format 2 stores decisions as immutable local revisions, with derived files and QC linked after successful rendering. Inspection draws the same frame as export. Existing Timeline revisions stay intact. Local approval votes have no effect on publishing.

Enable hosted playback only for reviewed distribution objects. Supply CLIPPER_REVIEW_ARCHIVE as the trusted, read-only archive root in the tenant process. The existing offline admission tool checks independent rights and QC evidence and produces content-addressed files under the workspace ID. The tenant route verifies session, membership, role, RLS scope, readiness, QC, revocation and expiry, then verifies object path, size and digest before serving a JPEG or MP4 range. Nothing mounts the private directory as static content. A new request checks permissions again, including poster cache hits. The integrity check reads the object on each request and may be expensive at high concurrency.

## Operation and rollback

Rehearse migration 0009 and grants in backend/delivery/operator.sql on a disposable copy first. Run tests/tenant/test_distribution.py and the tenant browser tests. Keep external transfers disabled. The preview route returns unavailable without the configured archive. Unset CLIPPER_REVIEW_ARCHIVE and restart the tenant service to disable it. For application rollback use the previous build with its original contract, retaining additive folder tables and local assemblies. Do not downgrade by dropping project or review data.

Production object-store streaming, managed credentials, production reviewer identity and sign-off, authorized provider receipts and independent editorial results remain outside local verification.

## Offline assembly review

1. Render a saved assembly with the current worker. The worker hashes every referenced source before and after rendering, then records the canonical edit digest, stream checks and MP4 digest. Earlier renders lack this evidence. Preserve them and render a new revision for review.
2. In Multitrack use **Review evidence** and **MP4**. These are GET /api/assembly/{key}/{revision}/lineage and /film under the same revision. Preserve the original bytes as lineage.json and render.mp4 in a private frozen folder. The evidence contains the edit, including captions. Keep it out of public review archives. HTTP 409 means the render needs another check or the media changed.
3. Put each original at sources/{key} using its exact source_sha256 map key as the file name. Include license.bin with evidence covering every source and modification. An authorized operator must review the media, rights and QC independently. The application cannot verify a license grant from a digest.
4. For a verified review, supply review.json under the existing backend.delivery.intake.Review contract. Copy the exact assembly:{project}:{revision} source value. Include the SHA-256 of the unmodified lineage.json in lineage_sha256, of render.mp4 in render_sha256 and of license.bin in evidence_sha256. Verify the workspace, named reviewer, metadata, validity window, territory and permitted use.
5. Run the existing offline intake with a restricted role and a separate archive root. Check the receipt in that workspace. A successful rehearsal registers the reviewed asset only. Scheduling, channel approval and delivery remain separate. Standalone receipts retain the prior format.

The assembly contract requires sources and H.264/AAC, with non-negative audio/video start and duration differences no greater than 80 ms. The offline tool decodes the staged render. It verifies the submitted source copies without moving the originals. Protect the frozen folder against writes during verification. The operator and filesystem remain trusted. The receipt is a content identifier and cannot attest to reviewer identity.
