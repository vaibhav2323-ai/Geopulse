"""GeoPulse FastAPI service layer.

A thin HTTP layer over the existing `terramind` package. It contains no scientific algorithms of its own:
every number it returns is computed by `terramind.workflow`, `terramind.comparison`, `terramind.change_analysis`,
`terramind.event_engine` and `terramind.event_store`, exactly as the Streamlit dashboard uses them.
"""
