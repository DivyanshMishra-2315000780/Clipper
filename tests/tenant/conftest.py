"""Never accept an existing database URL in migration tests."""
import os
import secrets
import shutil
import socket
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import URL, create_engine


@pytest.fixture(scope="session")
def postgres(tmp_path_factory):
    bindir = os.environ.get("CLIPPER_TEST_PG_BIN")
    if not bindir:
        pytest.skip("Set CLIPPER_TEST_PG_BIN to run the isolated PostgreSQL rehearsal")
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
