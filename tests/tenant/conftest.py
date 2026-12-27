import pytest


@pytest.fixture(scope="session")
def identity(postgres, runtime):
    from sqlalchemy import create_engine, event

    engine = create_engine(postgres.url, hide_parameters=True)

    @event.listens_for(engine, "connect")
    def use_identity_role(dbapi, _):
        dbapi.execute("SET ROLE clipper_test_identity")
        dbapi.commit()

    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture(scope="session")
def reader(postgres, runtime):
    """Match the hosted reader's documented grants, without rehearsal write access."""
    from sqlalchemy import create_engine, event

    with postgres.begin() as conn:
        conn.exec_driver_sql("CREATE ROLE clipper_test_reader NOLOGIN NOSUPERUSER NOBYPASSRLS")
        conn.exec_driver_sql("GRANT SELECT ON workspaces, memberships, login_sessions, accounts TO clipper_test_reader")
        conn.exec_driver_sql("""GRANT SELECT (workspace_id, recorded_at, sources, projects, assets,
                               missing_assets, skipped_slots, unassigned_posts, paused_accounts)
                               ON rehearsal_receipts TO clipper_test_reader""")
    engine = create_engine(postgres.url, hide_parameters=True)

    @event.listens_for(engine, "connect")
    def use_reader_role(dbapi, _):
        dbapi.execute("SET ROLE clipper_test_reader")
        dbapi.commit()

    try:
        yield engine
    finally:
        engine.dispose()
