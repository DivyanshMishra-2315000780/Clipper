# Engineering decisions

- Keep legacy SQLite for the local editor. No automatic production import or second active writer. PostgreSQL is a separate migration target.
- Set CLIPPER_ENV_FILE before importing backend.config for isolated runs. Tests clear developer settings, choose separate media and SQLite paths, and use offline local speech weights. Keep previously imported Settings references current on refresh.
- A file extension, user upload or license label cannot verify publication rights. New uploads start unverified. Legacy platform-only grants cannot establish destination-specific approval. Hold external transfers while preserving drafts, legacy adapter code and local Spotlight export. Reject scheduled writes explicitly until a due dispatcher exists.
- Use bounded per-session lock stripes for local upload writes and finalization. Validate indexes, exact lengths, coverage, dimensions and duration before moving a partial file. Restore it if database insertion fails. This assumes one local API process.
- Keep already tracked media intact. Ignore new storage artifacts, SQLite sidecars and TypeScript build state. Use an isolated frontend copy for builds.

## Separate PostgreSQL rehearsal

Use [Alembic's shared connection pattern](https://alembic.sqlalchemy.org/en/latest/cookbook.html#sharing-a-connection-across-one-or-more-programmatic-migration-commands) in an explicit transaction. Apply [PostgreSQL row policies](https://www.postgresql.org/docs/17/ddl-rowsecurity.html) with forced RLS and transaction-local UUID context. Provision the runtime role separately with no ownership, superuser, role management or bypass rights. Never give it DDL, TRUNCATE or direct access to the global users table. Context narrows a trusted transaction and does not prove membership.

Use UUIDv5 keyed by workspace, type and legacy ID. Rehearse on a frozen backup with a separate originals directory. Compare persisted values, counts and file hashes before commit. Leave historical entries inert and unassigned because a platform slot may have changed owners. No secret fields are selected. On drift, roll back and reconcile a fresh snapshot. No destructive downgrade.

Latest observation wins within platform, account and post. Resolve unambiguous manual IDs to published records and reject ambiguous links. Keep unassigned history separate. An unavailable component makes an aggregate unavailable. Do not average retention without a known denominator. API statistics are excluded from model feedback. Keep old insight rows untouched. Compare manual results in shadow mode only. Use [YouTube videos.list](https://developers.google.com/youtube/data/reference/rest/v3/videos/list) with batches of up to 50 IDs and match channel metadata before recording.

Separate FastAPI app for tenant reads. Global identity sessions bind an opaque host-only cookie to a PostgreSQL digest, with expiry, revocation and current membership checked on each request. Identity issuance is a trusted server-side function, never a route accepting identity claims. See [tenant runbook](TENANT_RUNBOOK.md). Privileged account reads require MFA. Deny billing-only account reads. Per-role policy is provisional until full authorization review.

Use a separate tenant entry point and same-origin API. Keep the legacy server private. See [login decision](adr/0001-tenant-login.md) for OIDC assumptions and operator boundaries.

Archive project definitions as allowlisted JSON and media as workspace-private objects with verified hashes. Use composite source relationships and retain unverified rights. See [archive decision](adr/0002-frozen-library.md).

Use one sealed receipt per rehearsal workspace. Restrict API fields to counts and timestamp. Compare a subsequent freeze in a separate candidate tree. See [receipt decision](adr/0003-rehearsal-review.md).

Enforce the rehearsal writer lock and receipt check on direct inserts as well as application calls. See [database guard and recovery decision](adr/0004-import-guard.md).

Keep the handoff test separate from live writers. Guard both the disposable SQLite copy and PostgreSQL account inserts, commit suspension first and require matching evidence to release. See [offline handoff](adr/0005-offline-handoff.md).

Use the [distribution boundary](adr/0006-delivery.md) for tenant scheduling. No fallback to platform-only SQLite grants or ambiguous history.

Admission runs offline using a separate role. The review receipt binds the render, evidence and workspace. The operator API cannot attest QC. Serialize channel connection changes against the handoff lock.

Bundle the campaign and local studio as separate dynamic imports. The hosted application remains a separate build. Use a native media clock, accessible controls, CSS perspective and a lazy three-panel WebGL renderer. The original silent motion studies are the only checked-in video exceptions. Use cumulative observations with distinct statement revisions. Preserve absent values and restrict financial rows to administrators and owners.

## V2 local composition foundation

Store append-only decisions per local original in integer milliseconds. Use optimistic base revisions and compare file metadata on render. Keep versions separate from previously approved deliverables. Never route composition exports directly into delivery. A metadata stamp does not replace a content digest for hosted admission.

## 2026-12-29 · Visual redesign V2 and integrated source timeline

Keep the V2 source timeline and generated-short controls separately accessible. Positions use canvas percentages, frame navigation uses reported fps and the crop anchor uses the fraction of discarded source width or height. The finishing filter graph now consumes silence cuts directly to remove an H.264/AAC generation. Limit cold poster/proxy creation to two FFmpeg processes per local service. Preserve the Vite request host on non-default loopback ports for the origin guard. The chart plots reported samples with gaps. It never estimates earnings or extrapolates a retention curve from a single average.

## 2026-12-29 · V2 review verification for 7a3297e

Keep the review archive separate from product assets and Git. Use fresh loopback libraries, a disposable identity issuer, test workspaces and isolated PostgreSQL. An orange pointer marks recorded interaction. Full-length landing stills collapse extra sticky travel only. Timed scrolling retains the actual sequence. Test-only opportunities and the public chart example are disclosed in the review.

## 2026-12-29 · V3 local production and evaluation checkpoint

Use a strict millisecond sequence and one server compositor for frame inspection and MP4. Save immutable SQLite decisions with optimistic concurrency. Keep media execution capacity separate from hosted dispatch. PostgreSQL 0009 adds RLS-scoped folders with composite ownership references. Local editorial decisions are distinct from distribution approval. Store ratings only in a local evaluation database.

## 2026-12-29 · V3 media and verification follow-up

Serve reviewed MP4 ranges and poster JPEGs only after authentication, workspace and object checks. Keep the optional archive read-only. Use direct resize for full-opacity centered fill and a bounded sample search for match assistance. See docs/adr/0007-local-assembly-and-private-previews.md.

## 2026-12-29 · V3 review, revision comparison and offline intake

Canonicalize the versioned edit with sorted JSON keys, bind every source and output by content and retain lineage in the private receipt. Standalone evidence keeps the earlier receipt format. Source copies remain in the frozen review folder. No registration schedules a post. Two-version review pauses the editor and uses a common transport. Calendar moves use only the current account's listed slots and require an explicit request for approval. See [ADR 0007](adr/0007-local-assembly-and-private-previews.md).
