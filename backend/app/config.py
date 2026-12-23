from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    llm_provider: Literal["fake", "anthropic"] = "fake"
    anthropic_api_key: SecretStr = SecretStr("")
    anthropic_model: str = "claude-opus-5-6"
    anthropic_effort: Literal["low", "medium", "high"] = "low"
    spend_cap_usd: float = 5.00
    spend_ledger: Path = ROOT / "var" / "spend_ledger.jsonl"

    # Local development passwords only. The compose file binds the database to 127.0.0.1.
    database_url: str = "postgresql://support:support@127.0.0.1:15432/support"
    agent_db_password: str = "agent_ro"
    chroma_host: str = ""  # empty = in-process ChromaDB
    chroma_port: int = 8000
    embedder: Literal["minilm", "hash"] = "minilm"
    data_dir: Path = ROOT / "data"

    llm_timeout_s: float = 60
    kb_timeout_s: float = 10
    sql_timeout_ms: int = 3000


@lru_cache
def get_settings() -> Settings:
    return Settings()
