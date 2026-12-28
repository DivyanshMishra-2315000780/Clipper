"""Isolate storage and configuration before importing the application."""
import os
import tempfile
import secrets
import shutil
import socket
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
    if line and not line.startswith("#") and "=" in line:
        os.environ.pop(line.partition("=")[0], None)

# Keep even collection-time imports away from developer storage and credentials.
sandbox = Path(tempfile.mkdtemp(prefix="clipper-tests-"))
os.environ.update(
    CLIPPER_ENV_FILE=str(sandbox / ".env"),
    STORAGE_ROOT=str(sandbox / "storage"),
    DATABASE_PATH=str(sandbox / "test.db"),
    HF_HUB_OFFLINE="1",
    HF_HOME=str(sandbox / "hf"),
    HUGGINGFACE_HUB_CACHE=str(sandbox / "hf" / "hub"),
)


@pytest.fixture(autouse=True)
def isolate_app(tmp_path, monkeypatch):
    from backend import config

    assert config.ENV_PATH == sandbox / ".env", "Application loaded before test isolation"
    monkeypatch.setattr(config.settings, "storage_root", str(tmp_path / "storage"))
    monkeypatch.setattr(config.settings, "database_path", str(tmp_path / "test.db"))
    for key in ("TMP", "TEMP"):
        monkeypatch.setenv(key, str(tmp_path))


# Never accept an existing database URL in migration tests.
@pytest.fixture(scope="session")
def postgres(tmp_path_factory):
    bindir = os.environ.get("CLIPPER_TEST_PG_BIN")
    if not bindir:
        pytest.skip("Set CLIPPER_TEST_PG_BIN to run the isolated PostgreSQL rehearsal")
    from sqlalchemy import URL, create_engine

    init = shutil.which("initdb", path=bindir)
    ctl = shutil.which("pg_ctl", path=bindir)
    assert init and ctl, "initdb and pg_ctl required in CLIPPER_TEST_PG_BIN"
    root = tmp_path_factory.mktemp("pg")
    cluster = root / "data"
    password = secrets.token_urlsafe(32)
    pwfile = root / "init-password"
    pwfile.write_text(password, encoding="utf-8")
    try:
        subprocess.run([init, "-D", cluster, "-U", "test_admin", "-A", "scram-sha-256",
                        "--pwfile", pwfile, "--no-locale", "-E", "UTF8"], check=True, timeout=90)
    finally:
        pwfile.unlink()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    cmd = [ctl, "-D", cluster, "-w"]
    options = f"-h 127.0.0.1 -p {port}"
    if os.name != "nt":
        options += f" -k {root}"
    subprocess.run([*cmd, "-l", root / "test-server.log", "-o", options, "start"], check=True, timeout=90)
    url = URL.create("postgresql+psycopg", host="127.0.0.1", port=port, username="test_admin",
                     password=password, database="postgres")
    engine = create_engine(url, hide_parameters=True)
    try:
        yield engine
    finally:
        engine.dispose()
        subprocess.run([*cmd, "-m", "fast", "stop"], check=True, timeout=90)


@pytest.fixture(scope="session")
def runtime(postgres):
    from sqlalchemy import event, create_engine
    from backend.tenant.database import migrate

    with postgres.begin() as conn:
        migrate(conn)
        migrate(conn)
        conn.exec_driver_sql("CREATE ROLE clipper_test_runtime NOLOGIN NOSUPERUSER NOBYPASSRLS")
        conn.exec_driver_sql("GRANT SELECT, INSERT ON workspaces, memberships, accounts, "
                             "legacy_sources, legacy_publications TO clipper_test_runtime")
        conn.exec_driver_sql("GRANT SELECT, INSERT ON legacy_projects, legacy_assets, "
                             "legacy_publication_projects TO clipper_test_runtime")
        conn.exec_driver_sql("GRANT SELECT ON login_sessions TO clipper_test_runtime")
        conn.exec_driver_sql("GRANT SELECT, INSERT ON rehearsal_receipts TO clipper_test_runtime")
        conn.exec_driver_sql("""GRANT SELECT, INSERT, UPDATE(phase, epoch, held_at, restored_at, evidence_sha256)
                               ON rehearsal_handoffs TO clipper_test_runtime""")
        conn.exec_driver_sql("CREATE ROLE clipper_test_identity NOLOGIN NOSUPERUSER NOBYPASSRLS")
        conn.exec_driver_sql("GRANT SELECT ON users, memberships TO clipper_test_identity")
        conn.exec_driver_sql("GRANT SELECT, INSERT, UPDATE(revoked_at, updated_at) ON login_sessions TO clipper_test_identity")
        conn.exec_driver_sql("GRANT SELECT, INSERT, UPDATE(consumed_at) ON login_requests TO clipper_test_identity")
    restricted = create_engine(postgres.url, pool_size=1, max_overflow=0, hide_parameters=True)

    @event.listens_for(restricted, "connect")
    def use_restricted_role(dbapi, _):
        dbapi.execute("SET ROLE clipper_test_runtime")
        dbapi.commit()

    try:
        yield restricted
    finally:
        restricted.dispose()
