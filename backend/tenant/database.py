"""Explicit migration transactions and fail-closed workspace scope."""
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine


def migrate(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise ValueError("Tenant schema requires a dedicated PostgreSQL database")
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
    config.attributes["connection"] = connection
    command.upgrade(config, "head")


@contextmanager
def workspace_transaction(engine: Engine, workspace_id: UUID):
    """Only accept a workspace resolved by a trusted caller after authorization."""
    if not isinstance(workspace_id, UUID):
        raise ValueError("A workspace UUID is required")
    with engine.begin() as conn:
        privileged = conn.scalar(text(
            "SELECT rolsuper OR rolbypassrls OR rolcreaterole FROM pg_roles WHERE rolname = current_user"
        ))
        if privileged is not False:
            raise PermissionError("Use a restricted runtime role")
        conn.execute(text("SELECT set_config('clipper.workspace_id', :wid, true)"), {"wid": str(workspace_id)})
        yield conn
