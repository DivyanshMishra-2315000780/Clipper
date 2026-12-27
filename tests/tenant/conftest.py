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
