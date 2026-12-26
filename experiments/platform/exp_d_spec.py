"""The four study regions of Experiment D and what the app is asked to do there."""

REGIONS = {
    "Akurdi / Pimpri": ([73.75, 18.63, 73.80, 18.68], [1, 2, 3]),
    "Navi Mumbai": ([73.03, 18.97, 73.10, 19.03], [1, 2, 3]),
    "Thane Creek": ([72.9425, 19.0543, 72.9833, 19.1752], [1, 2, 3]),
    "Manhattan": ([-74.02, 40.70, -73.93, 40.82], [6, 7, 8]),
}
# One clear image per year in the same season, so that crops and leaf fall are not mistaken for change.
investigation = lambda name, box, months: dict(
    roi_name=name,
    bbox=box,
    start="2018-01-01",
    end="2026-12-20",
    strategy="best_per_year",
    season_months=months,
    max_observations=9,
    max_cloud=20,
    index="ndvi",
    extra_indices=["ndbi"],
    detectors=["index", "cnn", "sar"],
    analysis_type="vegetation",
)
MONITOR = lambda name, box: dict(
    name=f"{name} watch", bbox=box, interval_minutes=1440, params=dict(index="ndvi", detectors=["index", "cnn"])
)
