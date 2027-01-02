"""GeoPulse: worldwide change detection from satellite images, with events, forecasts, predictions, monitoring and AI explanations.

The package keeps its first name, `terramind`, so that v0.6.0 scripts, settings and databases go on working."""

__version__ = "1.8.0"
EVENT_SCHEMA_VERSION = "1.0"

import os as _os

_os.environ.setdefault("GDAL_CACHEMAX", "128")      # MB. By itself GDAL keeps 5 % of the memory of the machine; images are read once, so that helps nothing
