"""Consistent, understandable error responses.

Every error has the shape {"error": {"code", "message", "hint", "detail"}}: `message` and `hint` are written for a
first-time user, `detail` keeps the technical text for the Diagnostics view.
"""
from __future__ import annotations

import sqlite3

from fastapi import HTTPException

from terramind import db

FRIENDLY = {
    "invalid_input": ("Some of the investigation settings are not valid.", "Check the highlighted values and try again."),
    "not_found": ("The requested item does not exist.", "It may have been created in another database or deleted."),
    "insufficient_observations": ("Not enough satellite images were found for this area and period.",
                                  "Widen the date range, allow more cloud cover, or choose a sampling option that keeps more images."),
    "insufficient_clear_imagery": ("The images found were too cloudy over this area to compare.",
                                   "Allow more images, lower 'minimum clear fraction' in Advanced settings, or choose dry-season months."),
    "no_observations": ("The catalogue returned no images for this area and period.",
                        "Check the dates and area, or raise the cloud-cover limit."),
    "source_mismatch": ("The selected images come from a different data source than the one chosen for analysis.",
                        "Search the catalogue again with the selected data source."),
    "authentication": ("The data source refused access.", "Copernicus pixel reads need free S3 keys in the backend .env file. "
                       "See DEPLOYMENT_GUIDE.md › Copernicus. Never paste keys into the browser."),
    "provider_unreachable": ("The satellite data service could not be reached.",
                             "Check the backend's internet connection and try again. Planetary Computer and Copernicus are free services that are occasionally unavailable."),
    "processing_failed": ("The analysis stopped because of an unexpected processing error.",
                          "Try it again. If it happens again, tell the administrator the time or the reference number."),
    "disk_full": ("The server has too little free disk space, so the work was stopped to protect what is stored.", "Free some space, for example under Projects > Storage, then start it again. Everything that was finished is kept."),
    "database_away": ("The database did not answer.", "Nothing that was stored is lost. Try again in a few seconds."),
    "unsupported_provider": ("This data source is not supported for this action.", "Choose Sentinel-2 or Landsat."),
    "conflict": ("This action is not allowed in the event's current state.", "See the allowed next states in the event panel."),
    "landcover_unavailable": ("The land-cover maps needed for this comparison are not available for this area or period.",
                              "The annual land-cover product covers 2017 onward; choose two different years inside its range."),
    "sign_in_required": ("Sign in to use GeoPulse.", "Your session may have ended. Sign in again."),
    "sign_in_failed": ("The user name or password is wrong.", "Check both and try again."),
    "forbidden": ("Your account is not allowed to do this.", "You can read this project but not change it. Switch to a project of your own, or ask the owner for the editor role."),
    "ai_offline": ("The AI model is not running on this server.", "The satellite analysis works without it. An admin can start the AI models (see the deployment guide)."),
    "no_project": ("You have no project yet.", "Create a project to start, or ask somebody to add you to theirs."),
    "rate_limited": ("Too many requests in a short time.", "Wait a moment and try again."),
    "method_not_allowed": ("This address does not support this action.", "See /api/docs for the methods of each address."),
    "busy": ("The backend is already running the maximum number of analyses.", "Wait for the current analysis to finish."),
}


class DiskFull(RuntimeError):
    """Too little space is left to start more work."""


def classify_exception(exc: BaseException) -> str:
    name = type(exc).__name__
    if isinstance(exc, DiskFull) or isinstance(exc, OSError) and exc.errno == 28:
        return "disk_full"
    if name == "ModelOffline":
        return "ai_offline"
    text = str(exc)
    low = text.lower()
    if isinstance(exc, db.Unavailable) and (not isinstance(exc, sqlite3.OperationalError) or "locked" in low or "unable to open" in low):
        return "database_away"
    if name == "LandcoverUnavailable":
        return "landcover_unavailable"
    if name == "SourceMismatchError":
        return "source_mismatch"
    if "at least 2 are required" in text or "observation(s) available after filtering" in text:
        return "insufficient_observations"
    if "Fewer than two observations had enough clear pixels" in text or "No overlapping clear pixels" in text:
        return "insufficient_clear_imagery"
    if name == "CDSEError" or "s3 keys" in low or "403" in low and "copernicus" in low or "unauthorized" in low or "401" in low:
        return "authentication"
    if name in ("ConnectionError", "Timeout", "ReadTimeout", "ConnectTimeout", "APIError", "SSLError") or any(
            s in low for s in ("name or service not known", "failed to establish", "timed out", "temporary failure in name resolution",
                               "connection refused", "max retries exceeded", "curl error", "http response code: 5")):
        return "provider_unreachable"
    if name in ("ValueError", "ROIError", "EventError"):
        return "invalid_input"
    return "processing_failed"


def error_body(code: str, detail: str | None = None, message: str | None = None) -> dict:
    msg, hint = FRIENDLY.get(code, FRIENDLY["processing_failed"])
    return {"error": {"code": code, "message": message or msg, "hint": hint, "detail": detail}}


class ApiError(HTTPException):
    def __init__(self, status: int, code: str, detail: str | None = None, message: str | None = None):
        super().__init__(status_code=status, detail=error_body(code, detail, message))
