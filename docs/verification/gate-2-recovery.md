# Rehearsal writer recovery on disposable PostgreSQL

Use the [tenant test setup](gate-2-login.md) and run `python -m pytest -q tests/tenant`. Both the primary and recovery databases belong to the new test cluster. No existing database URL is accepted.

- Observed the second importer blocked using pg_blocking_pids while an uncommitted row held the first workspace lock. An unrelated workspace inserted successfully under a one-second lock timeout. Invalidating the first connection released the lock. The second import sealed a zero-account catalog without the interrupted row. A subsequent direct legacy insert returned SQLSTATE 55000. A native account and independent workspace remained usable.
- Rebuilt the same workspace in a separate database from the synthetic frozen inputs. An intentionally mismatched digest left zero receipts. Retrying with the original digest reproduced the same manifest, unassigned publication, remote ID with leading zeros and unverified rights.
- Full run after the database guard passed 26 tests in 173.26s, including 131.37s for the editor and 16.68s for story and editing. With the additional rebuild check, all 17 tenant tests passed in 23.37s including Chrome. No live failover, database backup restore, staging or provider confirmation was attempted.
