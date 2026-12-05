"""Where the schema and the test database come from: shared by fixtures and tests."""

from pathlib import Path

from alembic.config import Config

ROOT = Path(__file__).resolve().parents[1]  # tests run in a temporary directory
POSTGRES_IMAGE = "postgres:17-alpine"  # the version of compose.yaml


def alembic_config(database_url: str) -> Config:
    """Alembic aimed at the given database, from any working directory."""
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url)
    config.attributes["configure_logger"] = False  # keep the structured log handlers
    return config
