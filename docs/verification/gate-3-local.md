# Repeat local Gate 3 verification

Set up the Python environment per [tenant runbook](../TENANT_RUNBOOK.md), install psutil==7.1.3 for instrumentation, install frontend and tests/browser dependencies with npm ci, and build the tenant bundle. Set CLIPPER_TEST_PG_BIN to the PostgreSQL 17 bin directory. Tests never accept the application database DSN.

```powershell
$env:CLIPPER_BROWSER_TESTS = '1'
$env:CLIPPER_BENCHMARK = '1'
python -m pytest -q tests/tenant --durations=5
```

The benchmark takes at least 90 seconds. The checked-in [report](../CONCURRENCY_TEST_REPORT.md) describes what was measured. OAuth, resumable uploads and statistics use isolated HTTP transports. The baseline and actual editor acceptance require the local tiny model, Windows speech synthesis and FFmpeg.
