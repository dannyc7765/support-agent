import os

import psycopg
import pytest
from app.config import Settings
from app.db import init_db

BASE_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://support:support@127.0.0.1:15432/support")


def fresh_settings(name, folder) -> Settings:
    """A new database, and settings that ignore the developer's .env file."""
    with psycopg.connect(BASE_URL, autocommit=True) as c:
        c.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        c.execute(f"CREATE DATABASE {name}")
    return Settings(_env_file=None, llm_provider="fake", anthropic_api_key="", embedder="hash", chroma_host="",
                    database_url=psycopg.conninfo.make_conninfo(BASE_URL, dbname=name),
                    spend_ledger=folder / "ledger.jsonl")


@pytest.fixture
def settings(tmp_path, worker_id):
    """One database per test, for tests that change data."""
    return fresh_settings(f"support_test_{worker_id}", tmp_path)


@pytest.fixture(scope="module")
def db(tmp_path_factory, worker_id):
    """One database per module, for the permission tests: none of them can change data."""
    settings = fresh_settings(f"support_ro_{worker_id}", tmp_path_factory.mktemp("db"))
    init_db(settings)
    return settings
