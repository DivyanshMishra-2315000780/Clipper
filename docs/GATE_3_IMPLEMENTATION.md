# Gate 3 engineering status

Baseline aa0bf57 passed 30 tests on a private export. Work in backend/delivery, tenant factory, migration 0008, generated frontend types and tests/tenant/test_distribution.py adds a workspace-only distribution boundary. See [account model](ACCOUNT_ARCHITECTURE.md), [worker design](PUBLISHING_ARCHITECTURE.md), [rules](SCHEDULER_DESIGN.md), [OAuth](OAUTH_SETUP.md), [capabilities](PROVIDER_CAPABILITIES.md) and [concurrency results](CONCURRENCY_TEST_REPORT.md).

Local three-channel overlap and injected failures passed. Private provider verification remains blocked. Automatic media ingestion into hosted storage, managed keys, live adapters, infrastructure, recurring automatic selection and migration sign-off remain outstanding. Gate 4 expansion is deferred until delivery proof.

## Operator checkpoint

An explicit [offline admission process](DEPLOYMENT_REQUIREMENTS.md) now verifies reviewed media. Distribution.tsx integrates consent, account selection, preferences, approval, per-channel calendars, progress, revocation, stops, monitoring and history. The web role is exercised separately. Homegrown topic matching is exact only. The old editor has no automatic bridge to the tenant service. The independent three-channel proof passed again, including real worker process loss against simulated provider storage.

The hosted batch planner checks distinct render assignments, shows the reasons for failed choices and uses a stable request key for retries. Blank dates share the preview instant. The latest browser drill recorded three different manual drafts, rejected repeating the same render and exercised session loss and workspace switching. A record in the queue never implies provider acceptance. The hosted performance view reads scoped observations and authorized statement revisions.
