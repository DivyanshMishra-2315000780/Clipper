"""Run only on the connection provided by the migration operator."""
from alembic import context

connection = context.config.attributes["connection"]
context.configure(connection=connection, version_table="clipper_alembic_version")
with context.begin_transaction():
    context.run_migrations()
