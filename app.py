"""TerraMind | ROI Change Intelligence — Streamlit dashboard (prototype v0.3).

Run:  streamlit run app.py
"""
from __future__ import annotations

from datetime import date, timedelta
import json
import os
import tempfile

import folium
from folium.plugins import Draw
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from terramind import EVENT_SCHEMA_VERSION, __version__, event_engine, event_store
from terramind.bhoonidhi_service import (
    LISS4_COLLECTION,
    LISS4_COLLECTIONS,
    BhoonidhiError,
    authenticate as bhoonidhi_authenticate,
    download_liss4_product,
    feature_to_observation,
    search_liss4,
    summarize_feature as summarize_bhoonidhi_feature,
    token_from_session_state,
)
from terramind.config import get_settings
from terramind.event_engine import LIFECYCLE_STATES, REVIEW_STATUSES, ALLOWED_TRANSITIONS, EventError
from terramind.geo import ROIError, area_km2, bbox_to_polygon, normalize_geometry, roi_bounds, roi_centroid
from terramind.raster_analysis import compare_uploaded_images
from terramind.reporting import build_html_report, run_bundle
from terramind import copernicus_service as cdse
from terramind.sensors import INDEX_DEFINITIONS, SIGNAL_LABELS, STAC_PROFILES, LISS4_MX70, get_profile
from terramind.stac_service import select_observations
from terramind.visualization import png_bytes, time_series_png
from terramind.results_view import render_results
from terramind.workflow import InvestigationParams, check_for_new_observations, discover, run_investigation

st.set_page_config(page_title="TerraMind ROI Intelligence", page_icon="🛰️", layout="wide")
SETTINGS = get_settings()
event_store.DB_PATH = SETTINGS.db_path
event_store.init_db()

ESRI_TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
ESRI_ATTR = "Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community"
CATEGORY_COLORS = {
    "vegetation_loss_signal": "#b2182b", "vegetation_gain_signal": "#1b7837",
    "water_increase_signal": "#2166ac", "water_decrease_signal": "#8c510a",
    "builtup_or_bare_increase_signal": "#e08214", "builtup_or_bare_decrease_signal": "#7b3294",
}
PRESETS = {
    "Akurdi / Pimpri (Pune, India)": (73.75, 18.63, 73.80, 18.68),
    "Pimpri-Chinchwad wider area (Pune, India)": (73.72, 18.58, 73.86, 18.72),
    "Navi Mumbai airport area (India)": (73.03, 18.97, 73.10, 19.03),
    "Manhattan (New York, USA)": (-74.02, 40.70, -73.93, 40.82),
    "Rondônia forest frontier (Brazil)": (-63.10, -9.80, -63.00, -9.70),
}

st.markdown(
    """
    <style>
    .block-container {padding-top: 1.2rem; padding-bottom: 2rem;}
    div[data-testid="stMetric"] {background: rgba(31,111,139,0.08); border: 1px solid rgba(31,111,139,0.35); padding: 10px 12px; border-radius: 10px;}
    .tm-hero {background: linear-gradient(90deg,#0b3d62,#1f6f8b); color: white; padding: 14px 20px; border-radius: 12px; margin-bottom: 10px;}
    .tm-hero h1 {color: white; font-size: 1.6rem; margin: 0; padding: 0;}
    .tm-hero p {color: #d8e8f4; margin: 2px 0 0 0; font-size: 0.92rem;}
    .tm-badge {display:inline-block; padding:2px 8px; border-radius:10px; font-size:0.78rem; margin-right:4px; background:#e8f0f7; color:#0b3d62;}
    .tm-ok {background:#e3f4e8; color:#1b6b34;} .tm-warn {background:#fff1dc; color:#8a5300;} .tm-off {background:#eee; color:#666;}
    </style>
    """,
    unsafe_allow_html=True,
)


def badge(text: str, kind: str = "") -> str:
    return f"<span class='tm-badge tm-{kind}'>{text}</span>"


def wide(fn, *args, **kwargs):
    """Call a Streamlit element full-width across Streamlit versions."""
    try:
        return fn(*args, width="stretch", **kwargs)
    except Exception:  # older Streamlit: width must be an int -> use the legacy flag
        return fn(*args, use_container_width=True, **kwargs)


def base_map(center, zoom=12, imagery=False) -> folium.Map:
    fmap = folium.Map(location=center, zoom_start=zoom, tiles=None, control_scale=True)
    folium.TileLayer("OpenStreetMap", name="OpenStreetMap", show=not imagery).add_to(fmap)
    folium.TileLayer(ESRI_TILES, attr=ESRI_ATTR, name="Esri World Imagery (reference basemap)", show=imagery).add_to(fmap)
    return fmap


def add_events_layer(fmap, events, name="Change Events"):
    fg = folium.FeatureGroup(name=name)
    for e in events:
        if not e.get("geometry"):
            continue
        color = CATEGORY_COLORS.get(e["change_category"], "#444")
        tip = (f"{e['event_id']}<br>{e.get('category_label')}<br>{e.get('first_observed_at')} → {e.get('last_observed_at')}"
               f"<br>{e.get('affected_area_ha')} ha · {e['lifecycle_state']}")
        folium.GeoJson(e["geometry"], style_function=lambda _, c=color: {"color": c, "weight": 2, "fillColor": c, "fillOpacity": 0.35},
                       tooltip=folium.Tooltip(tip)).add_to(fg)
    fg.add_to(fmap)


# ----------------------------------------------------------------------------- sidebar
with st.sidebar:
    st.markdown(f"### 🛰️ TerraMind <span style='font-size:0.8rem;color:#777'>v{__version__}</span>", unsafe_allow_html=True)
    st.caption("ROI change intelligence prototype")
    st.subheader("1 · Region of interest")
    roi_method = st.radio("ROI input", ["Preset", "Bounding box", "Draw on map", "Upload GeoJSON", "Saved ROI"])
    roi_name = st.text_input("ROI name", value="Akurdi sample ROI")
    roi_geometry, roi_error = None, None
    if roi_method == "Preset":
        preset = st.selectbox("Location preset", list(PRESETS))
        roi_geometry = bbox_to_polygon(*PRESETS[preset])
        st.caption("Presets are approximate demonstration rectangles.")
    elif roi_method == "Bounding box":
        c1, c2 = st.columns(2)
        west = c1.number_input("West lon", value=73.75, format="%.5f")
        south = c1.number_input("South lat", value=18.63, format="%.5f")
        east = c2.number_input("East lon", value=73.80, format="%.5f")
        north = c2.number_input("North lat", value=18.68, format="%.5f")
        try:
            roi_geometry = bbox_to_polygon(west, south, east, north)
        except ROIError as exc:
            roi_error = str(exc)
    elif roi_method == "Draw on map":
        roi_geometry = st.session_state.get("drawn_roi")
        st.caption("Draw a polygon or rectangle on the map in the **ROI & Map** tab, then press *Use drawn shape as ROI*.")
        if not roi_geometry:
            roi_error = "No polygon drawn yet."
    elif roi_method == "Upload GeoJSON":
        up = st.file_uploader("GeoJSON (Polygon/MultiPolygon, WGS84)", type=["geojson", "json"])
        if up is not None:
            try:
                roi_geometry = normalize_geometry(up.getvalue().decode("utf-8"))
            except ROIError as exc:
                roi_error = str(exc)
        else:
            roi_error = "Upload a GeoJSON file."
    else:
        saved = event_store.list_rois()
        if saved:
            pick = st.selectbox("Saved ROI", range(len(saved)), format_func=lambda i: f"{saved[i]['name']} ({saved[i]['roi_id']})")
            roi_geometry = saved[pick]["geometry"]
            roi_name = saved[pick]["name"]
        else:
            roi_error = "No saved ROIs yet. Save one from the ROI & Map tab."

    st.subheader("2 · Time period")
    start_date = st.date_input("Start date", value=date(2022, 1, 1), max_value=date.today())
    end_date = st.date_input("End date", value=date.today() - timedelta(days=1), max_value=date.today())

    st.subheader("3 · Optical data source")
    sensor_key = st.selectbox("Sensor / collection", list(STAC_PROFILES), format_func=lambda k: STAC_PROFILES[k].display_name)
    profile = get_profile(sensor_key)
    max_cloud = st.slider("Max scene cloud cover (%)", 0, 100, 30, 5,
                          help="Scene-level metadata filter. Pixel-level clouds are masked separately using the quality layer.")
    st.caption(f"Native resolution: **{profile.native_resolution_m:g} m** · indices: {', '.join(i.upper() for i in profile.supported_indices)}")
    if profile.provider == "copernicus-dataspace" and not cdse.credential_status()["s3_keys"]:
        st.warning("Copernicus search works without an account. To analyse pixels, add free CDSE S3 keys to `.env` "
                   "(see the 🇪🇺 Copernicus tab).")

if roi_geometry:
    try:
        roi_geometry = normalize_geometry(roi_geometry)
    except ROIError as exc:
        roi_error, roi_geometry = str(exc), None
roi_area = area_km2(roi_geometry) if roi_geometry else 0.0
if roi_geometry and roi_area > SETTINGS.max_roi_km2:
    roi_error = f"ROI area {roi_area:.0f} km² exceeds the prototype limit ({SETTINGS.max_roi_km2:.0f} km²)."
dates_ok = start_date < end_date
ready = bool(roi_geometry) and not roi_error and dates_ok
center = list(reversed(roi_centroid(roi_geometry))) if roi_geometry else [18.65, 73.77]

# ----------------------------------------------------------------------------- header
st.markdown(
    f"<div class='tm-hero'><h1>TerraMind · ROI Change Intelligence</h1>"
    f"<p>Observe → Detect → Remember: multi-date satellite discovery, spectral change signals and persistent Change Events "
    f"· prototype v{__version__} · event schema {EVENT_SCHEMA_VERSION}</p></div>",
    unsafe_allow_html=True,
)
all_events = event_store.list_change_events(limit=2000)
k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("ROI area", f"{roi_area:,.2f} km²" if roi_geometry else "—")
k2.metric("Period", f"{(end_date - start_date).days} days" if dates_ok else "invalid")
found_state = st.session_state.get("found")
k3.metric("Observations found", len(found_state["observations"]) if found_state else "—")
k4.metric("Stored Change Events", len(all_events))
k5.metric("Open events", sum(1 for e in all_events if e["lifecycle_state"] != "resolved"))
if roi_error:
    st.error(roi_error)
if not dates_ok:
    st.error("End date must be later than start date.")

tabs = st.tabs(["🗺️ ROI & Map", "🛰️ Observations", "📈 Change analysis", "🧭 Change Events", "🧩 Context",
                "🇮🇳 Bhoonidhi LISS-IV", "🇪🇺 Copernicus", "📄 Reports", "⚙️ Status & tools"])

# ============================================================================= ROI & Map
with tabs[0]:
    left, right = st.columns([1.7, 1])
    with left:
        imagery = st.toggle("Satellite basemap (reference only)", value=False)
        fmap = base_map(center, 13, imagery)
        if roi_geometry:
            folium.GeoJson(roi_geometry, name="ROI", style_function=lambda _: {"color": "#0b3d62", "weight": 3, "fillOpacity": 0.08},
                           tooltip=roi_name).add_to(fmap)
            w, s, e, n = roi_bounds(roi_geometry)
            fmap.fit_bounds([[s, w], [n, e]])
        if all_events:
            add_events_layer(fmap, all_events, "Stored Change Events")
        Draw(export=False, draw_options={"polyline": False, "circle": False, "marker": False, "circlemarker": False,
                                         "polygon": True, "rectangle": True}).add_to(fmap)
        folium.LayerControl(collapsed=True).add_to(fmap)
        map_state = st_folium(fmap, height=480, use_container_width=True, key="roi_map",
                              returned_objects=["last_active_drawing"])
        drawn = (map_state or {}).get("last_active_drawing")
        if drawn and st.button("Use drawn shape as ROI", type="primary"):
            try:
                st.session_state["drawn_roi"] = normalize_geometry(drawn)
                st.success("Drawn ROI stored. Select **Draw on map** in the sidebar if it is not already selected.")
                st.rerun()
            except ROIError as exc:
                st.error(str(exc))
        st.caption("The satellite basemap is a static Esri reference layer with unknown acquisition dates; it is not used in analysis.")
    with right:
        st.subheader("ROI summary")
        if roi_geometry:
            w, s, e, n = roi_bounds(roi_geometry)
            st.markdown(f"**{roi_name}** · {badge(roi_method)} {badge(roi_geometry['type'])}", unsafe_allow_html=True)
            st.write(f"Area ≈ **{roi_area:,.3f} km²** · bounds W {w:.4f} S {s:.4f} E {e:.4f} N {n:.4f}")
            cells = roi_area * 1e6 / (profile.native_resolution_m ** 2)
            st.write(f"≈ {cells:,.0f} pixels at the native {profile.native_resolution_m:g} m resolution of the selected sensor.")
            if roi_area > 400:
                st.warning("Large ROI: analysis will use a coarser grid than native resolution to stay laptop-friendly.")
            st.download_button("Download ROI GeoJSON", json.dumps({"type": "Feature", "properties": {"name": roi_name}, "geometry": roi_geometry}, indent=2),
                               file_name="terramind_roi.geojson", mime="application/geo+json")
            watch = st.checkbox("Add to watchlist (check for new observations later)")
            if st.button("Save ROI"):
                existing = event_store.find_roi_by_geometry(roi_geometry)
                rid = event_store.save_roi(roi_name, roi_geometry, watch=watch, collection=sensor_key, max_cloud=float(max_cloud),
                                           roi_id=existing["roi_id"] if existing else None)
                st.success(f"Saved {rid}.")
        st.subheader("Watchlist")
        watched = event_store.list_rois(watch_only=True)
        if watched:
            wdf = pd.DataFrame([{k: r[k] for k in ("roi_id", "name", "collection", "last_checked_at", "last_seen_acquisition")} for r in watched])
            wide(st.dataframe, wdf, hide_index=True)
            if st.button("Check watchlist for new observations"):
                for r in watched:
                    try:
                        res = check_for_new_observations(r)
                        st.write(f"**{r['name']}**: {len(res['new_observations'])} new catalogue observation(s) since {res['checked_from']}.")
                    except Exception as exc:
                        st.error(f"{r['name']}: {exc}")
            st.caption("Manual catalogue poll (foundation for scheduled monitoring). A newly *published* item is not a guaranteed new clear acquisition.")
        else:
            st.caption("No watched ROIs yet.")

# ============================================================================= Observations
with tabs[1]:
    st.subheader(f"Historical observations · {profile.display_name}")
    _cat_name = "Copernicus Data Space" if profile.provider == "copernicus-dataspace" else "Microsoft Planetary Computer"
    st.caption(f"Searches the public {_cat_name} STAC catalogue for every item intersecting the ROI and period "
               "(up to 500), removes duplicates and shows actual acquisition dates.")
    if st.button("Search catalogue", type="primary", disabled=not ready):
        try:
            with st.spinner("Querying the STAC catalogue…"):
                params0 = InvestigationParams(roi_name, roi_geometry, start_date, end_date, sensor=sensor_key, max_cloud=float(max_cloud))
                st.session_state["found"] = discover(params0, max_items=SETTINGS.max_search_items)
                st.session_state["found_key"] = (json.dumps(roi_geometry), str(start_date), str(end_date), sensor_key, max_cloud)
                st.session_state.pop("run", None)
            st.rerun()
        except Exception as exc:
            st.error(f"Catalogue search failed: {exc}")
            _host = "stac.dataspace.copernicus.eu" if profile.provider == "copernicus-dataspace" else "planetarycomputer.microsoft.com"
            st.info(f"Check your internet connection and that {_host} is reachable from this network.")
    found = st.session_state.get("found")
    current_key = (json.dumps(roi_geometry), str(start_date), str(end_date), sensor_key, max_cloud) if roi_geometry else None
    if found and st.session_state.get("found_key") != current_key:
        st.warning("ROI, dates, sensor or cloud limit changed since the last search. Search again to refresh.")
    if found:
        obs = found["observations"]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Catalogue items", found["catalogue_count"])
        c2.metric("Unique observations", len(obs))
        c3.metric("Duplicates / merged", len(found["removed"]))
        c4.metric("Quarters without data", len(found["gaps_quarter"]))
        if found.get("truncated"):
            st.warning("The search hit the item limit; narrow the period or lower the cloud limit to see all observations.")
        if obs:
            df = pd.DataFrame([o.summary() for o in obs])
            st.markdown("**Sampling for analysis**")
            s1, s2, s3 = st.columns([1.2, 1, 1.4])
            strategy = s1.selectbox("Strategy", ["best_per_quarter", "best_per_month", "best_per_year", "all"],
                                    format_func=lambda s: {"best_per_quarter": "Least cloudy per quarter", "best_per_month": "Least cloudy per month",
                                                           "best_per_year": "Least cloudy per year", "all": "All observations"}[s])
            max_obs = s2.slider("Max observations to process", 2, 24, 8)
            season = s3.multiselect("Restrict to months (same-season comparison)", list(range(1, 13)),
                                    format_func=lambda m: date(2000, m, 1).strftime("%b"),
                                    help="E.g. Nov–Feb for dry-season comparisons in India; reduces phenology effects.")
            auto = select_observations(obs, strategy, max_obs, season or None)
            id_to_label = {o.item_id: f"{o.date} · {o.platform} · {o.cloud_cover_pct:.1f}% cloud" for o in obs}
            chosen_ids = st.multiselect("Observations to analyse (edit to override)", list(id_to_label), default=[o.item_id for o in auto],
                                        format_func=lambda i: id_to_label[i])
            st.session_state["chosen_ids"] = chosen_ids
            st.session_state["sampling"] = {"strategy": strategy, "max_obs": max_obs, "season": season}
            df["selected"] = df["item_id"].isin(chosen_ids)
            import altair as alt

            chart = alt.Chart(df).mark_circle(size=90).encode(
                x=alt.X("date:T", title="Acquisition date"),
                y=alt.Y("cloud_cover_pct:Q", title="Scene cloud cover (%)"),
                color=alt.Color("selected:N", scale=alt.Scale(domain=[True, False], range=["#d6604d", "#4393c3"]), title="Selected"),
                tooltip=["date:T", "item_id", "platform", "cloud_cover_pct", "roi_coverage_pct", "tile_id", "quality_flags"],
            ).properties(height=230, title="Observation timeline (actual acquisition dates)")
            wide(st.altair_chart, chart)
            show_cols = ["date", "platform", "cloud_cover_pct", "roi_coverage_pct", "native_resolution_m", "tile_id", "processing_baseline", "quality_flags", "item_id", "selected"]
            wide(st.dataframe, df[[c for c in show_cols if c in df.columns]], hide_index=True, height=260)
            with st.expander(f"Periods without a usable observation ({len(found['gaps_quarter'])} quarters)"):
                st.write(", ".join(found["gaps_quarter"]) or "None: every quarter has at least one observation under the cloud limit.")
            with st.expander(f"Removed duplicates and merged same-day tiles ({len(found['removed'])})"):
                if found["removed"]:
                    wide(st.dataframe, pd.DataFrame(found["removed"]), hide_index=True)
                else:
                    st.write("None.")
            with st.expander("Quick-look of a single observation (provider-rendered full-tile preview)"):
                pick = st.selectbox("Observation", [o.item_id for o in obs], format_func=lambda i: id_to_label[i])
                o = next(x for x in obs if x.item_id == pick)
                href = (o.raw.get("assets", {}).get("rendered_preview") or {}).get("href")
                if href:
                    st.image(href, caption=f"{o.date} full-tile preview rendered by Planetary Computer (not cropped to the ROI)", width=420)
                else:
                    st.caption("No rendered preview asset in this item.")
                st.json(o.summary())
        else:
            st.info("No observations matched. Widen the period, raise the cloud limit or check the ROI.")

# ============================================================================= Change analysis
with tabs[2]:
    st.subheader("Multi-temporal change analysis")
    found = st.session_state.get("found")
    if not found:
        st.info("First search the catalogue in the **Observations** tab.")
    else:
        a1, a2, a3, a4 = st.columns(4)
        index = a1.selectbox("Change index", profile.supported_indices, format_func=lambda i: INDEX_DEFINITIONS[i]["label"])
        threshold = a2.slider("|Δ index| threshold", 0.05, 0.60, 0.20, 0.01)
        pair_mode = a3.selectbox("Comparison", ["consecutive", "baseline", "first_last"],
                                 format_func=lambda m: {"consecutive": "Consecutive pairs", "baseline": "First vs each later",
                                                        "first_last": "First vs last only (v0.2 mode)"}[m])
        min_pixels = a4.number_input("Minimum detection size (pixels)", 1, 500, 6)
        b1, b2, b3 = st.columns(3)
        res_options = sorted({float(profile.native_resolution_m), 20.0, 30.0, 60.0})
        res_choice = b1.selectbox("Analysis cell size", res_options,
                                  format_func=lambda r: f"{r:g} m" + (" (native)" if r == profile.native_resolution_m else ""))
        min_clear = b2.slider("Min clear fraction of ROI per observation", 0.1, 1.0, 0.3, 0.05)
        extra = b3.multiselect("Also compute (time series)", [i for i in profile.supported_indices if i != index],
                               default=[i for i in ("ndwi", "ndbi") if i in profile.supported_indices and i != index])
        chosen_ids = st.session_state.get("chosen_ids", [])
        stale = st.session_state.get("found_key") != ((json.dumps(roi_geometry), str(start_date), str(end_date), sensor_key, max_cloud) if roi_geometry else None)
        if stale:
            st.warning("The ROI, dates, data source or cloud limit changed since the last catalogue search. "
                       "Search again in the **Observations** tab before running: observations from one source cannot be analysed with another.")
        st.caption(f"{len(chosen_ids)} observation(s) selected in the Observations tab. New and updated Change Events are saved locally.")
        if st.button("Run multi-temporal analysis", type="primary", disabled=len(chosen_ids) < 2 or not ready or stale):
            bar = st.progress(0.0, text="Starting…")
            try:
                samp = st.session_state.get("sampling", {})
                params = InvestigationParams(roi_name, roi_geometry, start_date, end_date, sensor=sensor_key, max_cloud=float(max_cloud),
                                             strategy=samp.get("strategy", "best_per_quarter"), max_observations=samp.get("max_obs", 8),
                                             season_months=samp.get("season", []), index=index, extra_indices=extra, threshold=threshold,
                                             resolution_m=float(res_choice), pair_mode=pair_mode, min_pixels=int(min_pixels),
                                             min_clear_fraction=float(min_clear), max_grid_dimension=SETTINGS.max_grid_dimension,
                                             max_roi_km2=SETTINGS.max_roi_km2)
                result = run_investigation(params, discovered=found, selected_ids=chosen_ids,
                                           progress=lambda msg, frac: bar.progress(min(1.0, frac), text=msg))
                st.session_state["run"] = result
                bar.empty()
                st.success(f"Run {result['run_id']}: {len(result['loaded']['usable'])} usable observations, {len(result['pairs'])} comparisons, "
                           f"{len(result['detections'])} detections → {len(result['association']['created'])} new and "
                           f"{len(result['association']['updated'])} updated Change Events.")
            except Exception as exc:
                bar.empty()
                st.error(f"Analysis failed: {exc}")
        run = st.session_state.get("run")
        if run:
            render_results(run, center=center, roi_geometry=roi_geometry, badge=badge)
            st.info("Interpretation: coloured pixels mark index differences above the threshold. They can reflect real land-cover change, "
                    "season, residual cloud/shadow, illumination or mis-registration. They are not verified land-use transitions or causes.")

# ============================================================================= Change Events
with tabs[3]:
    st.subheader("Persistent Change Event register")
    f1, f2, f3 = st.columns(3)
    rois = event_store.list_rois()
    roi_names = {r["roi_id"]: r["name"] for r in rois}
    roi_filter = f1.selectbox("ROI", ["All"] + list(roi_names), format_func=lambda r: "All" if r == "All" else f"{roi_names[r]} ({r})")
    state_filter = f2.selectbox("Lifecycle state", ["All"] + LIFECYCLE_STATES)
    cat_filter = f3.selectbox("Category", ["All"] + list(SIGNAL_LABELS), format_func=lambda c: "All" if c == "All" else SIGNAL_LABELS[c])
    events = event_store.list_change_events(roi_id=None if roi_filter == "All" else roi_filter,
                                            state=None if state_filter == "All" else state_filter)
    if cat_filter != "All":
        events = [e for e in events if e["change_category"] == cat_filter]
    if not events:
        st.info("No Change Events match. Run a multi-temporal analysis to create candidate events.")
    else:
        edf = pd.DataFrame([{
            "event_id": e["event_id"], "category": e.get("category_label"), "state": e["lifecycle_state"], "review": e["review_status"],
            "first observed": e.get("first_observed_at"), "last observed": e.get("last_observed_at"),
            "onset after": (e.get("onset_window") or {}).get("after"), "area ha": e.get("affected_area_ha"),
            "score*": (e.get("confidence") or {}).get("evidence_score"), "detections": len(e.get("detection_records", [])),
            "roi": e.get("roi_name"),
        } for e in events])
        wide(st.dataframe, edf, hide_index=True, height=240)
        st.caption("*Evidence score is an uncalibrated heuristic (0–1), not a probability or accuracy.")
        import altair as alt

        tl = edf.copy()
        tl["onset after"] = tl["onset after"].fillna(tl["first observed"])
        gantt = alt.Chart(tl).mark_bar(height=10).encode(
            x=alt.X("onset after:T", title="Date"), x2="last observed:T", y=alt.Y("event_id:N", sort="-x", title=None),
            color=alt.Color("category:N"), tooltip=list(tl.columns)).properties(
            height=max(120, 22 * len(tl)), title="Event timeline (bar = onset-window start → last observed)")
        wide(st.altair_chart, gantt)
        emap = base_map(center, 12)
        add_events_layer(emap, events)
        b = [e["bbox"] for e in events if e.get("bbox")]
        if b:
            emap.fit_bounds([[min(x[1] for x in b), min(x[0] for x in b)], [max(x[3] for x in b), max(x[2] for x in b)]])
        folium.LayerControl().add_to(emap)
        st_folium(emap, height=380, use_container_width=True, key="events_map", returned_objects=[])

        st.markdown("#### Event detail and actions")
        eid = st.selectbox("Event", [e["event_id"] for e in events])
        ev = event_store.get_change_event(eid)
        c1, c2 = st.columns([1.3, 1])
        with c1:
            state_kind = "ok" if ev["lifecycle_state"] in ("verified", "monitoring") else "warn"
            st.markdown(f"**{ev['event_id']}** · {badge(ev['category_label'])} {badge(ev['lifecycle_state'], state_kind)} "
                        f"{badge('review: ' + ev['review_status'])}", unsafe_allow_html=True)
            ow = ev.get("onset_window") or {}
            st.write(f"Onset between **{ow.get('after')}** and **{ow.get('before')}** · last observed {ev['last_observed_at']} · "
                     f"area ≈ {ev['affected_area_ha']} ha · {len(ev['detection_records'])} detection(s) across {len(ev['observations'])} observation(s)")
            if ev["uncertainty"]["flags"]:
                st.write("Uncertainty flags: " + ", ".join(f"`{f}`" for f in ev["uncertainty"]["flags"]))
            for note in ev["uncertainty"].get("notes", []):
                st.caption("• " + note)
            det_df = pd.DataFrame([{"detection": d["detection_id"], "before": d["before"]["date"], "after": d["after"]["date"],
                                    "area ha": d["area_ha"], "mean Δ": d["mean_delta"], "score": d["evidence_score"],
                                    "association": (d.get("association") or {}).get("reason", "created event")} for d in ev["detection_records"]])
            wide(st.dataframe, det_df, hide_index=True)
            hist = pd.DataFrame([{"at": h["at"], "action": h["action"], "actor": h["actor"], "details": json.dumps(h["details"])} for h in ev["history"]])
            with st.expander("Event history (audit trail)", expanded=False):
                wide(st.dataframe, hist, hide_index=True)
            with st.expander("Full event document (JSON)"):
                st.json(ev)
        with c2:
            actor = st.text_input("Analyst name / initials", value="analyst")
            allowed = sorted(ALLOWED_TRANSITIONS[ev["lifecycle_state"]])
            new_state = st.selectbox("Move lifecycle state to", allowed)
            note = st.text_input("Note (reason)")
            if st.button("Apply lifecycle transition"):
                try:
                    event_store.upsert_change_event(event_engine.transition(ev, new_state, actor, note))
                    st.rerun()
                except EventError as exc:
                    st.error(str(exc))
            rstatus = st.selectbox("Review status", REVIEW_STATUSES, index=REVIEW_STATUSES.index(ev["review_status"]))
            if st.button("Save review status"):
                event_store.upsert_change_event(event_engine.review(ev, rstatus, actor, note))
                st.rerun()
            hyp = st.text_input("Add a candidate explanation (hypothesis)")
            if st.button("Add hypothesis") and hyp.strip():
                event_store.upsert_change_event(event_engine.add_hypothesis(ev, hyp.strip(), actor))
                st.rerun()
            same_cat = [e["event_id"] for e in events if e["event_id"] != eid and e["change_category"] == ev["change_category"] and e["lifecycle_state"] != "resolved"]
            if same_cat:
                other = st.selectbox("Merge another event into this one", same_cat)
                if st.button("Merge events"):
                    p_ev, s_ev = event_engine.merge_events(ev, event_store.get_change_event(other), actor, note)
                    event_store.upsert_change_event(p_ev)
                    event_store.upsert_change_event(s_ev)
                    st.rerun()
            if len(ev["detection_records"]) > 1:
                to_split = st.multiselect("Split these detections into a new event", [d["detection_id"] for d in ev["detection_records"]])
                if st.button("Split event") and to_split:
                    try:
                        parent, child = event_engine.split_event(ev, to_split, actor, note)
                        event_store.upsert_change_event(parent)
                        event_store.upsert_change_event(child)
                        st.rerun()
                    except EventError as exc:
                        st.error(str(exc))
            if st.button("Attach land-cover context (io-lulc)"):
                try:
                    from terramind.landcover_service import class_composition, find_item, landcover_evidence, read_landcover
                    from terramind.raster_analysis import make_grid, roi_mask
                    from terramind.stac_service import open_catalog

                    cat = open_catalog()
                    g = make_grid(ev["geometry"], 10.0, 600)
                    msk = roi_mask(ev["geometry"], g)
                    years_done = set()
                    for when in (ow.get("after") or ev["first_observed_at"], ev["last_observed_at"]):
                        item, yr = find_item(cat, ev["geometry"], int(when[:4]))
                        if item is None or yr in years_done:
                            continue
                        years_done.add(yr)
                        comp = class_composition(read_landcover(item, g), msk, g.pixel_area_m2)
                        event_engine.add_evidence(ev, landcover_evidence(comp, yr, item.id, f"event polygon {ev['event_id']}"), actor)
                    event_store.upsert_change_event(ev)
                    st.rerun()
                except Exception as exc:
                    st.error(f"Land-cover context failed: {exc}")
            if ev.get("evidence_records"):
                st.markdown("**Evidence records (context, not ground truth)**")
                for r in ev["evidence_records"]:
                    st.caption(f"{r['kind']} · {r.get('year', '')} · {r['source']}")
                    if r.get("composition"):
                        wide(st.dataframe, pd.DataFrame(r["composition"]), hide_index=True)
            if ev.get("hypotheses"):
                st.markdown("**Hypotheses**")
                for h in ev["hypotheses"]:
                    st.caption(f"{h['hypothesis_id']} [{h['status']}] {h['statement']}")

# ============================================================================= Context
with tabs[4]:
    st.subheader("Contextual evidence for the ROI")
    st.caption("Context layers help interpret signals. They are models or crowd-sourced data with their own errors, not ground truth.")
    cA, cB = st.columns(2)
    with cA:
        st.markdown("**Land cover (Impact Observatory/Esri 10 m annual LULC, 2017–2023, CC-BY-4.0)**")
        y1, y2 = st.columns(2)
        ya = y1.number_input("Year A", 2017, 2023, max(2017, min(2023, start_date.year)))
        yb = y2.number_input("Year B", 2017, 2023, min(2023, max(2017, end_date.year)))
        if st.button("Compare land cover", disabled=not ready):
            try:
                from terramind.landcover_service import class_composition, find_item, read_landcover
                from terramind.raster_analysis import make_grid, roi_mask
                from terramind.stac_service import open_catalog

                cat = open_catalog()
                g = make_grid(roi_geometry, 10.0, 800)
                msk = roi_mask(roi_geometry, g)
                comps = {}
                for yr in dict.fromkeys((int(ya), int(yb))):
                    item, y = find_item(cat, roi_geometry, yr)
                    if item is None:
                        st.warning(f"No land-cover item for {yr}.")
                        continue
                    comps[y] = class_composition(read_landcover(item, g), msk, g.pixel_area_m2)
                st.session_state["lc_comps"] = comps
            except Exception as exc:
                st.error(f"Land-cover retrieval failed: {exc}")
        comps = st.session_state.get("lc_comps")
        if comps:
            rows = [{"year": str(y), **r} for y, lst in comps.items() for r in lst]
            ldf = pd.DataFrame(rows)
            import altair as alt

            wide(st.altair_chart, alt.Chart(ldf).mark_bar().encode(
                x=alt.X("pct:Q", title="% of ROI"), y=alt.Y("class_name:N", title=None), color="year:N", yOffset="year:N",
                tooltip=["year", "class_name", "pct", "area_ha"]).properties(height=260))
            wide(st.dataframe, ldf, hide_index=True)
    with cB:
        st.markdown("**OpenStreetMap mapped road length over time (ohsome API v2)**")
        if not SETTINGS.ohsome_enabled:
            st.info("Disabled: the ohsome API v2 requires a free API key (v1 shuts down 30 Nov 2026). Add `OHSOME_API_KEY=` to `.env` and restart.")
        elif st.button("Get road length series", disabled=not ready):
            try:
                from terramind.ohsome_service import feature_length_series

                st.session_state["osm_roads"] = feature_length_series(
                    roi_geometry, start_date.replace(month=1, day=1), end_date, api_key=SETTINGS.ohsome_api_key, base_url=SETTINGS.ohsome_api_url)
            except Exception as exc:
                st.error(str(exc))
        res = st.session_state.get("osm_roads")
        if res:
            sdf = pd.DataFrame(res["series"])
            sdf["km"] = sdf["value"] / 1000.0
            wide(st.line_chart, sdf.set_index("timestamp")["km"])
            st.caption("Mapped length reflects OSM editing history, not construction dates. © OpenStreetMap contributors (ODbL).")

# ============================================================================= Bhoonidhi
with tabs[5]:
    st.subheader("ISRO Bhoonidhi · Resourcesat LISS-IV (5.8 m)")
    st.caption("Authenticated catalogue search and original-product download through the official Bhoonidhi API, plus a product inspector. "
               "Credentials are sent only to bhoonidhi-api.nrsc.gov.in and are never written to project files.")
    bc1, bc2 = st.columns(2)
    bhoo_user = bc1.text_input("Bhoonidhi user ID", value=SETTINGS.bhoonidhi_user_id or "", key="bhoo_user")
    bhoo_password = bc2.text_input("Bhoonidhi password", type="password", key="bhoo_password")
    colls = st.multiselect("Collections", LISS4_COLLECTIONS, default=[LISS4_COLLECTION])
    online_only = st.checkbox("Only products available for direct API download (Online = Y)", value=True)
    if st.button("Search Bhoonidhi catalogue", type="primary", disabled=not ready):
        st.session_state.pop("bhoo_features", None)
        st.session_state.pop("bhoo_downloaded", None)
        if not bhoo_user.strip() or not bhoo_password:
            st.error("Enter your registered Bhoonidhi user ID and password.")
        else:
            try:
                with st.spinner("Authenticating and searching Bhoonidhi…"):
                    sess = bhoonidhi_authenticate(bhoo_user, bhoo_password)
                    feats = search_liss4(sess.access_token, roi_geometry, start_date, end_date, online_only=online_only, limit=500,
                                         collections=colls or [LISS4_COLLECTION], max_pages=3)
                st.session_state.update({"bhoo_access_token": sess.access_token, "bhoo_refresh_token": sess.refresh_token,
                                         "bhoo_token_expires_at": sess.expires_at, "bhoo_user_id_for_refresh": bhoo_user.strip(),
                                         "bhoo_features": feats})
                st.success(f"{len(feats)} LISS-IV item(s) returned.")
            except BhoonidhiError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Unexpected Bhoonidhi error: {exc}")
    feats = st.session_state.get("bhoo_features", [])
    if feats:
        obs_b = [feature_to_observation(f, roi_geometry) for f in feats]
        bdf = pd.DataFrame([o.summary() for o in obs_b])
        wide(st.dataframe, bdf[[c for c in ["date", "platform", "collection", "native_resolution_m", "cloud_cover_pct", "roi_coverage_pct", "quality_flags", "item_id"] if c in bdf.columns]], hide_index=True)
        summaries = [summarize_bhoonidhi_feature(f) for f in feats]
        idx = st.selectbox("Product to download", range(len(summaries)), format_func=lambda i: f"{summaries[i]['acquisition_date']} | {summaries[i]['item_id']}")
        sel = summaries[idx]
        online = str(sel["online"]).strip().upper() in {"Y", "YES", "TRUE", "1", "Y (QUERY FILTERED)"}
        if not online:
            st.warning("Not marked Online=Y. Delayed products can only be ordered through Bhoonidhi Browse & Order.")
        elif st.button("Download selected product"):
            try:
                sess = token_from_session_state(st.session_state, st.session_state.get("bhoo_user_id_for_refresh", ""))
                with st.spinner("Downloading (do not start another download)…"):
                    dl = download_liss4_product(sess.access_token, sel["item_id"], sel["collection"] or LISS4_COLLECTION)
                st.session_state["bhoo_downloaded"] = {"filename": dl.filename, "content": dl.content, "content_type": dl.content_type,
                                                       "members": dl.archive_members, "item_id": sel["item_id"]}
                st.success(f"Downloaded {dl.filename} ({len(dl.content) / 1e6:.2f} MB).")
            except BhoonidhiError as exc:
                st.error(str(exc))
        dl = st.session_state.get("bhoo_downloaded")
        if dl:
            st.download_button("Save original product to your computer", dl["content"], file_name=dl["filename"], mime=dl["content_type"])
    elif "bhoo_features" in st.session_state:
        st.info("No LISS-IV items returned for this ROI/period. Try wider dates, include Online=N products to see orderable items, or use Browse & Order.")

    st.markdown("---")
    st.markdown("#### LISS-IV product inspector")
    st.caption("Inspect a real product before analysis: actual file layout, CRS, pixel size, data type, nodata, band descriptions and metadata files. "
               "Then confirm which file/band is Green (B2), Red (B3) and NIR (B4) to render a false-colour preview.")
    src_choice = st.radio("Product source", ["Upload a product (ZIP/TIFF)", "Use the product downloaded above"], horizontal=True)
    product_path = None
    if src_choice.startswith("Upload"):
        upl = st.file_uploader("LISS-IV product", type=["zip", "tif", "tiff"], key="liss_upload")
        if upl is not None:
            product_path = os.path.join(tempfile.mkdtemp(prefix="tm_liss_"), os.path.basename(upl.name))
            with open(product_path, "wb") as fh:
                fh.write(upl.getvalue())
    elif st.session_state.get("bhoo_downloaded"):
        d = st.session_state["bhoo_downloaded"]
        product_path = os.path.join(tempfile.mkdtemp(prefix="tm_liss_"), os.path.basename(d["filename"]))
        with open(product_path, "wb") as fh:
            fh.write(d["content"])
    if product_path and st.button("Inspect product"):
        from terramind.liss4_product import inspect_product

        try:
            st.session_state["liss_inspect"] = inspect_product(product_path)
        except Exception as exc:
            st.error(f"Inspection failed: {exc}")
    insp = st.session_state.get("liss_inspect")
    if insp:
        for w in insp["warnings"]:
            st.warning(w)
        for e in insp["errors"]:
            st.error(e)
        if insp["rasters"]:
            wide(st.dataframe, pd.DataFrame([r.as_row() for r in insp["rasters"]]), hide_index=True)
        if insp["metadata_files"]:
            with st.expander(f"Metadata files ({len(insp['metadata_files'])})"):
                mf = st.selectbox("File", range(len(insp["metadata_files"])), format_func=lambda i: insp["metadata_files"][i]["file"])
                st.code(insp["metadata_files"][mf]["preview"])
        if insp["rasters"]:
            options = [(r.path, b) for r in insp["rasters"] for b in range(1, r.count + 1)]

            def label(o):
                return f"{os.path.basename(o[0])} · band {o[1]}"

            def default_for(band):
                for i, (pth, b) in enumerate(options):
                    r = next(x for x in insp["rasters"] if x.path == pth)
                    if r.suggested_band == band:
                        return i
                return 0

            m1, m2, m3 = st.columns(3)
            g_src = m1.selectbox("Green = B2", options, index=default_for("B2"), format_func=label)
            r_src = m2.selectbox("Red = B3", options, index=default_for("B3"), format_func=label)
            n_src = m3.selectbox("NIR = B4", options, index=default_for("B4"), format_func=label)
            st.caption("Suggestions come from file names/descriptions only. Confirm against the product metadata before relying on them.")
            if st.button("Render false-colour preview"):
                from terramind.liss4_product import false_color_preview

                try:
                    prev = false_color_preview({"B2": g_src, "B3": r_src, "B4": n_src})
                    st.image(prev["false_color"], caption="LISS-IV false colour (R=NIR, G=Red, B=Green), downsampled preview")
                    st.caption(prev["note"])
                except Exception as exc:
                    st.error(str(exc))
    with st.expander("LISS-IV sensor notes and access policy"):
        for n in LISS4_MX70.notes:
            st.write("• " + n)
        st.write("• Published API limits: auth 20/hour/IP, search 3/s/IP, download 2/min/IP, 5 concurrent downloads. Online=N products need Browse & Order.")

# ============================================================================= Copernicus
with tabs[6]:
    st.subheader("Copernicus Data Space Ecosystem · Sentinel-2 and Sentinel-1")
    st.caption("The official EU Copernicus data service. Free account with any email. Catalogue search needs no login. "
               "Credentials are read from your local .env file only and are never shown or stored by TerraMind.")
    cs = cdse.credential_status()
    q1, q2, q3 = st.columns(3)
    q1.markdown("**Catalogue search**<br>" + badge("public", "ok"), unsafe_allow_html=True)
    q2.markdown("**Pixel reads (S3 keys)**<br>" + (badge("configured", "ok") if cs["s3_keys"] else badge("not set", "warn")), unsafe_allow_html=True)
    q3.markdown("**Product download (account)**<br>" + (badge("configured", "ok") if cs["account"] else badge("not set", "warn")), unsafe_allow_html=True)
    with st.expander("How to set up Copernicus access (5 minutes, done on your own computer)", expanded=not (cs["s3_keys"] and cs["account"])):
        st.markdown(f"""
1. Register for free at [dataspace.copernicus.eu]({cdse.REGISTER_URL}) (any email works).
2. Open the [S3 key manager]({cdse.S3_KEYS_MANAGER}), log in, click **Add credentials** and copy both keys (the secret is shown once).
3. Open the `.env` file in the TerraMind folder (copy `.env.example` if it does not exist) and fill in
   `CDSE_S3_ACCESS_KEY`, `CDSE_S3_SECRET_KEY` and, for full product downloads, `CDSE_USERNAME` and `CDSE_PASSWORD`.
4. Restart the dashboard, then choose **Sentinel-2 L2A via Copernicus Data Space** under *Optical data source* in the sidebar.
5. Optional check from the Anaconda Prompt: `python scripts\\check_copernicus.py`

Never paste these keys into a chat, an email or a commit.
""")
    st.markdown("#### Sentinel-1 radar scenes for this ROI (catalogue only)")
    st.caption("Sentinel-1 C-band radar sees through cloud and works at night, which helps in the monsoon. "
               "This build lists the available scenes; SAR backscatter change analysis is a pending feature.")
    if st.button("Search Sentinel-1 GRD", disabled=not ready):
        try:
            with st.spinner("Searching the CDSE catalogue…"):
                st.session_state["s1_found"] = cdse.search_sentinel1(cdse.open_catalog(), roi_geometry, start_date, end_date, max_items=200)
        except Exception as exc:
            st.error(f"Sentinel-1 search failed: {exc}")
    s1_found = st.session_state.get("s1_found")
    if s1_found is not None:
        st.write(f"{len(s1_found)} Sentinel-1 IW GRD scenes between {start_date} and {end_date}.")
        if s1_found:
            wide(st.dataframe, pd.DataFrame(s1_found), hide_index=True)

    st.markdown("#### Download a complete original Sentinel-2 product")
    found_c = st.session_state.get("found")
    cdse_obs = [o for o in (found_c or {}).get("observations", []) if o.provider == "copernicus-dataspace"]
    if not cdse_obs:
        st.info("Search the catalogue in the Observations tab with *Sentinel-2 L2A via Copernicus Data Space* selected to list products here.")
    else:
        pick_obs = st.selectbox("Product", cdse_obs, format_func=lambda o: f"{o.date} · cloud {o.cloud_cover_pct}% · {o.item_id}")
        pid = cdse.product_id_from_item(pick_obs.raw)
        if st.button("Show product size"):
            try:
                st.session_state["cdse_info"] = cdse.product_info(pid)
            except cdse.CDSEError as exc:
                st.error(str(exc))
        info = st.session_state.get("cdse_info")
        if info and info.get("id") == pid:
            st.write(f"**{info['name']}** · {info['size_bytes'] / 1e9:.2f} GB · online: {info['online']}")
        totp = st.text_input("2FA code (only if two-factor login is on for your CDSE account)", type="password", key="cdse_totp")
        dest = SETTINGS.data_dir / "copernicus"
        if st.button(f"Download to {dest}", disabled=not cs["account"]):
            try:
                bar = st.progress(0.0, text="Logging in…")
                token = cdse.token_from_env(totp=totp or None)
                meta = cdse.product_info(pid)

                def _p(done, total):
                    if total:
                        bar.progress(min(done / total, 1.0), text=f"{done / 1e6:,.0f} / {total / 1e6:,.0f} MB")

                path = cdse.download_product(pid, token, dest, expected_md5=meta.get("md5"), progress=_p)
                st.success(f"Downloaded and MD5-verified: {path}")
            except cdse.CDSEError as exc:
                st.error(str(exc))
        if not cs["account"]:
            st.caption("Set CDSE_USERNAME and CDSE_PASSWORD in .env to enable downloads.")

# ============================================================================= Reports
with tabs[7]:
    st.subheader("Reports and exports")
    run = st.session_state.get("run")
    if run:
        roi_info = {"name": run["params"]["roi_name"], "area_km2": area_km2(run["params"]["geometry"]),
                    "start": run["params"]["start"], "end": run["params"]["end"]}
        imgs = {}
        try:
            idx_keys = [c.replace("_median", "") for c in (run["time_series"][0].keys() if run["time_series"] else []) if c.endswith("_median")]
            imgs["_timeseries"] = time_series_png(run["time_series"], idx_keys)
        except Exception:
            pass
        for p in run["pairs"][:6]:
            if "arrays" in p:
                tag = f"{p['before']['date']}→{p['after']['date']}"
                imgs[f"Before {p['before']['date']}"] = png_bytes(p["arrays"]["before_rgb"])
                imgs[f"After {p['after']['date']}"] = png_bytes(p["arrays"]["after_rgb"])
                imgs[f"Δ{p['index'].upper()} {tag}"] = png_bytes(p["arrays"]["diverging"])
        stored = [ev for ev in (event_store.get_change_event(e["event_id"]) for e in run["events"]) if ev]
        ctx = [{**r, "title": f"{e['event_id']} · {r['kind']} {r.get('year', '')}"} for e in stored for r in e.get("evidence_records", [])]
        html_doc = build_html_report(
            roi=roi_info, params={k: v for k, v in run["params"].items() if k != "geometry"},
            search_summary={"catalogue_count": run["found"]["catalogue_count"], "unique": len(run["found"]["observations"]),
                            "processed": len(run["loaded"]["usable"]), "gaps": run["found"].get("gaps_quarter", [])},
            observations=[o.summary() for o in run["chosen"]], time_series=run["time_series"], pairs=run["pairs"], events=stored,
            images=imgs, context=ctx, run_id=run["run_id"])
        r1, r2, r3 = st.columns(3)
        r1.download_button("ROI investigation report (HTML)", html_doc, file_name=f"terramind_report_{run['run_id']}.html", mime="text/html", type="primary")
        r2.download_button("Run bundle (JSON)", run_bundle(run_id=run["run_id"], params=run["params"], observations=[o.summary() for o in run["chosen"]],
                                                         time_series=run["time_series"], pairs=run["pairs"], events=stored,
                                                         processing_log=run["loaded"]["log"]),
                           file_name=f"terramind_run_{run['run_id']}.json", mime="application/json")
        r3.download_button("Run events (GeoJSON)", json.dumps(event_store.events_to_geojson(stored), default=str),
                           file_name=f"terramind_events_{run['run_id']}.geojson", mime="application/geo+json")
        st.caption("The HTML report is self-contained (images embedded). Open it in a browser and use Print → Save as PDF if a PDF is needed.")
    else:
        st.info("Run a multi-temporal analysis to generate an ROI investigation report.")
    st.markdown("#### Whole event register")
    allev = event_store.list_change_events(with_history=True)
    if allev:
        e1, e2 = st.columns(2)
        e1.download_button("All events (GeoJSON)", json.dumps(event_store.events_to_geojson(allev), default=str), file_name="terramind_events.geojson")
        e2.download_button("All events (JSON documents with history)", json.dumps(allev, indent=2, default=str), file_name="terramind_events.json")
    runs = event_store.list_runs()
    if runs:
        with st.expander(f"Analysis runs ({len(runs)})"):
            wide(st.dataframe, pd.DataFrame([{"run_id": r["run_id"], "created_at": r["created_at"], "roi_id": r["roi_id"],
                                              **{k: v for k, v in r["summary"].items() if k != "log"}} for r in runs]), hide_index=True)
    legacy = event_store.list_events()
    if legacy:
        with st.expander(f"Legacy v0.2 event register ({len(legacy)})"):
            ldf = pd.DataFrame(legacy)
            wide(st.dataframe, ldf, hide_index=True)
            st.download_button("Export legacy register (CSV)", ldf.to_csv(index=False), "terramind_events_v02.csv", "text/csv")

# ============================================================================= Status & tools
with tabs[8]:
    st.subheader("Providers and implementation status")
    ohsome_badge = badge("key configured", "ok") if SETTINGS.ohsome_enabled else badge("needs key", "warn")
    _cs = cdse.credential_status()
    cdse_keys = "set" if _cs["s3_keys"] else "not set"
    cdse_acct = "set" if _cs["account"] else "not set"
    st.markdown(
        f"""
| Provider / capability | Status in this build |
|---|---|
| Planetary Computer STAC · Sentinel-2 L2A | {badge('implemented', 'ok')} multi-date search, de-duplication, SCL masking, baseline-04.00 offset correction |
| Planetary Computer STAC · Landsat C2 L2 | {badge('implemented', 'ok')} QA_PIXEL masking, scale/offset; Landsat-7 SLC-off flagged |
| Impact Observatory annual land cover | {badge('implemented', 'ok')} context composition for ROI and events (2017–2023) |
| Bhoonidhi LISS-IV | {badge('partial', 'warn')} auth, search, pagination, download, product inspector; radiometric analysis pending a real product |
| ohsome API v2 (OSM history) | {ohsome_badge} mapped road-length series |
| Copernicus Data Space · Sentinel-2 L2A | {badge('implemented', 'ok')} public search; pixel reads with your S3 keys ({cdse_keys}); full product download with your account ({cdse_acct}) |
| Copernicus Data Space · Sentinel-1 GRD | {badge('partial', 'warn')} catalogue search only; SAR analysis pending |
| NISAR radar | {badge('planned', 'off')} |
| Evidence RAG, Neo4j, agents, forecasting | {badge('planned', 'off')} event schema already reserves fields |
""",
        unsafe_allow_html=True,
    )
    st.caption(f"Local database: `{event_store.DB_PATH}`")
    with st.expander("Image-pair fallback (non-geospatial demo)"):
        st.warning("Compares two ordinary images pixel by pixel. No georeferencing, satellite provenance, index or area: never present it as satellite analysis.")
        u1, u2 = st.columns(2)
        bu = u1.file_uploader("Earlier image", type=["png", "jpg", "jpeg"], key="before_img")
        au = u2.file_uploader("Later image", type=["png", "jpg", "jpeg"], key="after_img")
        thr = st.slider("Difference threshold", 0.05, 0.5, 0.18, 0.01, key="upl_thr")
        if bu and au and st.button("Compare images"):
            r = compare_uploaded_images(bu, au, thr)
            x1, x2, x3 = st.columns(3)
            x1.image(r["before_rgb"], caption="Earlier")
            x2.image(r["after_rgb"], caption="Later")
            x3.image(r["heatmap"], caption=f"Difference ({r['changed_pct']:.2f}% of pixels)")
            st.caption(r["note"])
    with st.expander("How to read TerraMind outputs"):
        st.markdown("""
- **Detection**: a polygon where a spectral index changed by more than the threshold between two observations.
- **Change Event**: a persistent record linking detections across dates when category, overlap/adjacency and time-gap criteria pass. Every association decision is stored.
- **Onset window**: the change happened after the earlier and before the later acquisition of the first detection.
- **Evidence score**: transparent heuristic, *not* a calibrated probability. No accuracy has been measured.
- **Categories** are signals (e.g. *vegetation-loss signal*), never verified land-use classes or causes.
""")
