# Local login rehearsal

On Windows 11 from the repository root, install requirements-tenant.txt in a Python 3.13 virtual environment. Install frontend and tests/browser dependencies in a fresh checkout. Chrome must be available. Point CLIPPER_TEST_PG_BIN at the isolated PostgreSQL binaries.

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix tests/browser ci
python -m backend.tenant.schema
npm.cmd --prefix frontend run build:tenant
$env:CLIPPER_BROWSER_TESTS = '1'
python -m pytest -q tests/tenant tests/test_local_boundaries.py tests/test_analytics.py
```

21 passed in 21.64s. Tenant Chrome exercise took 4.70s. Used a generated test certificate, isolated PostgreSQL and a local signed issuer fixture. No provider calls. Verified code exchange, invalid claims, replay, failed exchange recovery, cookie isolation, workspace membership, MFA, sign-out and expiry. Chrome switched accounts and workspaces, removed account rows after expiry or billing downgrade, and rendered desktop dark and 390 px light layouts. The test stores screenshots under its pytest temporary directory only.

Separate clean frontend install added 215 packages. Production editor built in 4.12s and tenant build in 2.40s. Legacy Chrome smoke passed all ten tabs. These checks establish local behavior only.
