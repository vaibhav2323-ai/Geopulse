"""Interactive Bhoonidhi LISS-IV catalogue check. Credentials are requested securely.

Reads BHOONIDHI_USER_ID from the environment/.env if present; the password is always
typed at a hidden prompt (or BHOONIDHI_PASSWORD for unattended runs). Nothing is stored.
"""
from datetime import date
from getpass import getpass
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from terramind.bhoonidhi_service import (  # noqa: E402
    LISS4_COLLECTIONS, authenticate, feature_to_observation, logout, search_liss4,
)
from terramind.config import load_dotenv  # noqa: E402

# Approximate small Akurdi/Pimpri bounding box (WGS84). Replace as needed.
GEOMETRY = {
    "type": "Polygon",
    "coordinates": [[[73.75, 18.63], [73.80, 18.63], [73.80, 18.68], [73.75, 18.68], [73.75, 18.63]]],
}

if __name__ == "__main__":
    load_dotenv()
    user_id = os.environ.get("BHOONIDHI_USER_ID") or input("Bhoonidhi user ID: ").strip()
    password = os.environ.get("BHOONIDHI_PASSWORD") or getpass("Bhoonidhi password (hidden): ")
    print("Authenticating with Bhoonidhi...")
    session = authenticate(user_id, password)
    print(f"Authentication successful (token valid ~{int(session.expires_at - __import__('time').time())} s). Searching LISS-IV...")
    for online_only in (True, False):
        items = search_liss4(session.access_token, GEOMETRY, date(2022, 1, 1), date.today(), online_only=online_only,
                             limit=100, collections=LISS4_COLLECTIONS)
        label = "online (API-downloadable)" if online_only else "all (incl. Browse & Order)"
        print(f"\n{label}: {len(items)} item(s)")
        for f in items[:10]:
            o = feature_to_observation(f, GEOMETRY)
            print(f"  {o.date} | {o.collection} | gsd={o.native_resolution_m} | coverage={o.roi_coverage_pct}% | {o.item_id} | {o.quality_flags}")
    if session.refresh_token:
        print("\nLogging out:", "ok" if logout(session.refresh_token) else "not confirmed")
