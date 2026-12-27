"""Generate the TypeScript contract for tenant reads without connecting to a database."""
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from sqlalchemy import create_engine

from backend.tenant.api import create_app


def main():
    frontend = Path(__file__).resolve().parents[2] / "frontend"
    cli = frontend / "node_modules/openapi-typescript/bin/cli.js"
    node = shutil.which("node")
    if not node or not cli.is_file():
        raise RuntimeError("Install frontend dependencies and Node.js first")
    # SQLAlchemy constructs a lazy pool. OpenAPI only inspects route signatures.
    engine = create_engine("postgresql+psycopg://")
    try:
        schema = create_app(engine).openapi()
    finally:
        engine.dispose()
    with TemporaryDirectory() as temp:
        source = Path(temp) / "openapi.json"
        source.write_text(json.dumps(schema), encoding="utf-8")
        subprocess.run([node, cli, source, "-o", "src/tenant/schema.d.ts"], cwd=frontend, check=True)


if __name__ == "__main__":
    main()
