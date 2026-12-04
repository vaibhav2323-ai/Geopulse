"""TerraMind HTTP adapter (FastAPI) for the redesigned frontend.

This package only *calls* the existing public functions in `terramind/`. It contains no scientific
processing of its own: search, masking, indices, change detection, classification, regions and event
association all run in the original modules. The original Streamlit app (`app.py`) is unaffected.
"""
__all__ = ["main"]
