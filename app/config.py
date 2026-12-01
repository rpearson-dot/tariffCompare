"""Settings, from the environment (TC_*). Nothing here is read from a file in the repository, and nothing secret has a default."""

from __future__ import annotations

import os
from functools import lru_cache
from importlib import metadata
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


def version() -> str:
    # The image is built from the sources, not pip-installed: it carries its release number in TC_VERSION.
    env = os.environ.get("TC_VERSION", "")
    if env and env != "dev":
        return env
    try:
        return metadata.version("tariffcompare")
    except metadata.PackageNotFoundError:  # pragma: no cover - running from a checkout that is not installed
        return "0.0.0"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TC_", extra="ignore")

    data_dir: Path = Path("/data")
    # Everyone who uses it shares one token. Unset, the API refuses every request (and says so in the log).
    api_token: SecretStr = SecretStr("")
    # The reading of screenshots and PDFs uses Anthropic's API; without a key the reader is switched off.
    anthropic_api_key: SecretStr = SecretStr("")
    anthropic_model: str = "claude-sonnet-5-5"
    anthropic_base: str = "https://api.anthropic.com"
    octopus_base: str = "https://api.octopus.energy"
    github_repo: str = "rpearson-dot/tariffCompare"
    # The wall clock that tariff hours are written in. Times are kept in UTC.
    local_tz: str = "Europe/London"
    # Domestic VAT on energy; tariffs shown without it are put on the same footing.
    vat_rate: float = Field(0.05, ge=0, le=0.5)
    # Gas from a smart meter arrives in cubic metres: kWh = m3 x volume correction x calorific value / 3.6
    gas_calorific_value: float = Field(39.5, gt=30, lt=50)
    gas_volume_correction: float = 1.02264
    # How long a fetched set of readings is kept in memory (they are never written to disk)
    usage_ttl_minutes: int = Field(30, ge=1, le=240)
    # The upper limit of an upload for the reader, in megabytes
    max_upload_mb: int = Field(8, ge=1, le=30)
    update_check: bool = True

    @property
    def db_path(self) -> Path:
        return self.data_dir / "tariffs.db"


@lru_cache
def get_settings() -> Settings:
    return Settings()
