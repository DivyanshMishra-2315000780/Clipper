"""Database and storage folder initialization script for ClipForge AI."""

from backend.config import settings
from backend.database import init_db


def main() -> None:
    dirs = settings.ensure_directories()
    init_db()
    print(f"Initialized SQLite database at: {settings.db_file}")
    print(f"Created storage folders under: {dirs['root']}")


if __name__ == "__main__":
    main()
