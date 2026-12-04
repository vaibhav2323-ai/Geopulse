"""Typed runtime configuration loaded from environment variables / a local .env file.

Secrets (Bhoonidhi password, ohsome API key) are read from the environment only and
are never written to disk by TerraMind. `.env` is git-ignored; `.env.example`
contains placeholders only.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def load_dotenv(path: Path | None = None, *, override: bool = False) -> dict[str, str]:
    """Minimal .env loader (KEY=VALUE lines) so python-dotenv is not a hard dependency."""
    path = path or PROJECT_ROOT / ".env"
    loaded: dict[str, str] = {}
    if not path.exists():
        return loaded
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if not key:
            continue
        if override or key not in os.environ:
            os.environ[key] = value
        loaded[key] = value
    return loaded


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data")
    db_path: Path = field(default_factory=lambda: PROJECT_ROOT / "data" / "events.sqlite")
    stac_url: str = "https://planetarycomputer.microsoft.com/api/stac/v1"
    max_search_items: int = 500
    max_roi_km2: float = 2500.0
    max_grid_dimension: int = 1400
    ohsome_api_url: str = "https://api.heigit.org/ohsome-api/v2"
    ohsome_api_key: str | None = None
    bhoonidhi_user_id: str | None = None
    # A Bhoonidhi password may be supplied via BHOONIDHI_PASSWORD for scripts only;
    # it is never logged or stored by TerraMind.
    bhoonidhi_password_set: bool = False

    @property
    def ohsome_enabled(self) -> bool:
        return bool(self.ohsome_api_key)


def get_settings() -> Settings:
    load_dotenv()
    data_dir = Path(os.environ.get("TERRAMIND_DATA_DIR", PROJECT_ROOT / "data"))
    return Settings(
        data_dir=data_dir,
        db_path=Path(os.environ.get("TERRAMIND_DB_PATH", data_dir / "events.sqlite")),
        stac_url=os.environ.get("TERRAMIND_STAC_URL", "https://planetarycomputer.microsoft.com/api/stac/v1"),
        max_search_items=_env_int("TERRAMIND_MAX_SEARCH_ITEMS", 500),
        max_roi_km2=_env_float("TERRAMIND_MAX_ROI_KM2", 2500.0),
        max_grid_dimension=_env_int("TERRAMIND_MAX_GRID_DIMENSION", 1400),
        ohsome_api_url=os.environ.get("OHSOME_API_URL", "https://api.heigit.org/ohsome-api/v2"),
        ohsome_api_key=os.environ.get("OHSOME_API_KEY") or None,
        bhoonidhi_user_id=os.environ.get("BHOONIDHI_USER_ID") or None,
        bhoonidhi_password_set=bool(os.environ.get("BHOONIDHI_PASSWORD")),
    )
