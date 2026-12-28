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


@pytest.fixture(scope="session")
def fleet(postgres, runtime):
    from sqlalchemy import create_engine, event
    with postgres.begin() as c:
        c.exec_driver_sql("CREATE ROLE fleet NOLOGIN NOSUPERUSER NOBYPASSRLS")
        c.exec_driver_sql("""GRANT SELECT, INSERT, UPDATE ON accounts,workspaces,oauth_grants,oauth_flows,
            workflow_jobs,workflow_outbox,distribution_assets,deliveries,provider_capacity,account_samples TO fleet""")
        c.exec_driver_sql(
            "GRANT SELECT ON rehearsal_handoffs,memberships,login_sessions,account_revenue TO fleet"
        )
        c.exec_driver_sql("GRANT SELECT,INSERT ON workflow_events,operator_events,dependencies TO fleet")
        c.exec_driver_sql("""INSERT INTO provider_capacity(provider,ceiling,reset_at,stopped)
                           VALUES('youtube',100000,now()+interval '1 day',false)""")
    engine = create_engine(postgres.url, pool_size=10, max_overflow=5, hide_parameters=True)

    @event.listens_for(engine, "connect")
    def restricted(conn, _):
        conn.execute("SET ROLE fleet")
        conn.commit()

    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def operator(postgres, fleet):
    from pathlib import Path
    from sqlalchemy import create_engine, event

    with postgres.begin() as c:
        c.exec_driver_sql("CREATE ROLE clipper_distribution NOLOGIN NOSUPERUSER NOBYPASSRLS")
        sql = Path(__file__).resolve().parents[2] / "backend/delivery/operator.sql"
        c.exec_driver_sql(sql.read_text(encoding="utf-8"))
    engine = create_engine(postgres.url, hide_parameters=True)

    @event.listens_for(engine, "connect")
    def restricted(conn, _):
        conn.execute("SET ROLE clipper_distribution")
        conn.commit()

    try:
        yield engine
    finally:
        engine.dispose()
