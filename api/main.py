"""FastAPI application: `uvicorn api.main:app --port 8001` (run from the repository root, env terramind-redesign)."""
from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from terramind import __version__

from . import settings as S
from . import state as state_mod
from .routers import context, copernicus, events, meta, rois, runs, search, tools
from .store import LRU, JobManager


def create_app(api_settings: S.ApiSettings | None = None) -> FastAPI:
    cfg = api_settings or S.load_settings()
    S.apply(cfg)
    cfg.logs_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, handlers=[logging.FileHandler(cfg.logs_dir / "api.log", encoding="utf-8"), logging.StreamHandler()])
    state_mod.STATE = state_mod.AppState(settings=cfg, jobs=JobManager(cfg.max_workers, cfg.run_cache_size), searches=LRU(16))

    app = FastAPI(title="TerraMind API (redesign adapter)", version=__version__,
                  description="Thin HTTP adapter over the existing TerraMind Python modules. All search, masking, index, change, "
                              "region and event logic runs in `terramind/`; this API only serialises inputs and outputs.")
    app.add_middleware(CORSMiddleware, allow_origins=cfg.cors_origins, allow_methods=["*"], allow_headers=["*"],
                       expose_headers=["X-TerraMind-Bounds", "Content-Disposition"])
    app.add_middleware(GZipMiddleware, minimum_size=2048)
    for r in (meta.router, search.router, runs.router, events.router, rois.router, context.router, copernicus.router, tools.router):
        app.include_router(r, prefix="/api")
    return app


app = create_app()
