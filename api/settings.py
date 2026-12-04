"""Configuration for the redesigned backend, isolated from the original application.

* Reads `api/.env` (never the project-root `.env` used by the original Streamlit app).
* Uses its own database, `data-redesign/events.sqlite` by default (override with TERRAMIND_DB_PATH in api/.env).
* Refuses to start against the original `data/events.sqlite`, so both apps can never write to the same file.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from terramind import event_store
from terramind.config import Settings, load_dotenv

API_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = API_DIR.parent
API_ENV_FILE = API_DIR / ".env"
ORIGINAL_DB = (PROJECT_ROOT / "data" / "events.sqlite").resolve()
DEFAULT_DB = PROJECT_ROOT / "data-redesign" / "events.sqlite"


class DatabaseIsolationError(RuntimeError):
    pass


@dataclass(frozen=True)
class ApiSettings:
    core: Settings
    db_path: Path
    cors_origins: list[str] = field(default_factory=list)
    run_cache_size: int = 4
    max_workers: int = 2
    logs_dir: Path = PROJECT_ROOT / "logs-redesign"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def load_settings(env_file: Path | None = API_ENV_FILE) -> ApiSettings:
    if env_file is not None:
        load_dotenv(env_file)
    db_path = Path(os.environ.get("TERRAMIND_DB_PATH") or DEFAULT_DB)
    if not db_path.is_absolute():
        db_path = (PROJECT_ROOT / db_path)
    if db_path.resolve() == ORIGINAL_DB:
        raise DatabaseIsolationError(
            f"TERRAMIND_DB_PATH points at the original application's database ({ORIGINAL_DB}). "
            "The redesigned backend must use its own copy (default data-redesign/events.sqlite).")
    data_dir = db_path.parent
    core = Settings(
        data_dir=data_dir,
        db_path=db_path,
        stac_url=os.environ.get("TERRAMIND_STAC_URL", "https://planetarycomputer.microsoft.com/api/stac/v1"),
        max_search_items=_env_int("TERRAMIND_MAX_SEARCH_ITEMS", 500),
        max_roi_km2=float(os.environ.get("TERRAMIND_MAX_ROI_KM2", 2500.0)),
        max_grid_dimension=_env_int("TERRAMIND_MAX_GRID_DIMENSION", 1400),
        ohsome_api_url=os.environ.get("OHSOME_API_URL", "https://api.heigit.org/ohsome-api/v2"),
        ohsome_api_key=os.environ.get("OHSOME_API_KEY") or None,
    )
    origins = [o.strip() for o in os.environ.get("TERRAMIND_API_CORS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]
    return ApiSettings(core=core, db_path=db_path, cors_origins=origins,
                       run_cache_size=max(1, _env_int("TERRAMIND_RUN_CACHE_SIZE", 4)),
                       max_workers=max(1, _env_int("TERRAMIND_API_WORKERS", 2)))


def apply(settings: ApiSettings) -> None:
    """Point the existing event store at the redesign database (same mechanism app.py uses)."""
    event_store.DB_PATH = settings.db_path
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    event_store.init_db()
