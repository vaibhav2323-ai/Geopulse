"""GeoPulse | Satellite Change Intelligence — Streamlit dashboard (v0.4).

Run:  streamlit run app.py
"""
from __future__ import annotations

from datetime import date, timedelta
import json

import folium
from folium.plugins import Draw
import numpy as np
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from terramind import __version__, event_engine, event_store
from terramind.config import get_settings
from terramind.legends import LEGEND_CSS, TIPS, index_help
from terramind.event_engine import LIFECYCLE_STATES, REVIEW_STATUSES, ALLOWED_TRANSITIONS, EventError
from terramind.geo import ROIError, area_km2, bbox_to_polygon, normalize_geometry, roi_bounds, roi_centroid
from terramind.raster_analysis import compare_uploaded_images
from terramind.reporting import build_html_report, run_bundle
from terramind import copernicus_service as cdse
from terramind.sensors import INDEX_DEFINITIONS, SIGNAL_LABELS, STAC_PROFILES, get_profile
from terramind.stac_service import select_observations
from terramind.visualization import png_bytes, time_series_png
from terramind.results_view import render_results
from terramind.workflow import InvestigationParams, check_for_new_observations, discover, run_investigation

st.set_page_config(page_title="GeoPulse Change Intelligence", page_icon="🛰️", layout="wide")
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
    "Thane Creek (Mumbai / Thane, India)": (72.9425, 19.0543, 72.9833, 19.1752),
    "Manhattan (New York, USA)": (-74.02, 40.70, -73.93, 40.82),
    "Rondônia forest frontier (Brazil)": (-63.10, -9.80, -63.00, -9.70),
}

st.markdown(
    """
    <style>
    .block-container {padding-top: 0.9rem; padding-bottom: 1rem; padding-left: 1.6rem; padding-right: 1.6rem; max-width: 100%;}
    h1 {font-size: 1.3rem !important;} h2 {font-size: 1.12rem !important;} h3 {font-size: 1.0rem !important;} h4 {font-size: 0.92rem !important;}
    div[data-testid="stVerticalBlock"] {gap: 0.5rem;}
    div[data-testid="stMetric"] {background: rgba(31,111,139,0.10); border: 1px solid rgba(31,111,139,0.35); padding: 5px 10px; border-radius: 8px;}
    div[data-testid="stMetricValue"] {font-size: 1.15rem !important; line-height: 1.35;}
    div[data-testid="stMetricLabel"] p {font-size: 0.76rem !important;}
    div[data-testid="stMetricDelta"] {font-size: 0.72rem !important;}
    .stTabs [data-baseweb="tab-list"] {gap: 2px;}
    .stTabs [data-baseweb="tab"] {height: 32px; padding: 2px 10px; font-size: 0.85rem;}
    .stTabs [data-baseweb="tab"] p {font-size: 0.85rem;}
    div[data-testid="stExpander"] summary p {font-size: 0.85rem;}
    .stButton button, .stDownloadButton button {padding: 0.2rem 0.75rem; min-height: 2rem; font-size: 0.85rem;}
    label[data-testid="stWidgetLabel"] p {font-size: 0.8rem;}
    div[data-testid="stCaptionContainer"] p {font-size: 0.76rem;}
    .tm-hero {background: linear-gradient(90deg,#0b3d62,#1f6f8b); color: white; padding: 6px 14px; border-radius: 8px; margin-bottom: 4px;}
    .tm-hero h1 {color: white; font-size: 1.1rem !important; margin: 0; padding: 0;}
    .tm-hero p {color: #d8e8f4; margin: 0; font-size: 0.76rem;}
    .tm-sec {font-weight: 600; font-size: 0.92rem; margin: 4px 0 2px 0;}
    .tm-dim {font-weight: 400; opacity: 0.7; font-size: 0.8rem;}
    .tm-badge {display:inline-block; padding:1px 7px; border-radius:9px; font-size:0.74rem; margin-right:4px; background:#e8f0f7; color:#0b3d62;}
    .tm-ok {background:#e3f4e8; color:#1b6b34;} .tm-warn {background:#fff1dc; color:#8a5300;} .tm-off {background:#eee; color:#666;}
    """ + LEGEND_CSS + """
    </style>
    """,
    unsafe_allow_html=True,
)

# Widgets inside a tab that is not drawn lose their state; re-assigning keeps the user's choices while other tabs are open.
_KEEP = ("obs_", "an_", "cmp_", "tl_date", "tl_layer", "tl_change", "tl_bounds", "tl_basemap", "tl_names", "tl_mode", "reg_sel", "reg_metric",
         "play_speed", "play_layer", "play_change", "insp_lat", "insp_lon", "ev_")
for _k in list(st.session_state.keys()):
    if isinstance(_k, str) and _k.startswith(_KEEP):
        try:
            st.session_state[_k] = st.session_state[_k]
        except Exception:  # buttons / uploaders cannot be set; they need no keeping
            pass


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


def _bbox_hits(a, b) -> bool:
    """True when two (west, south, east, north) boxes overlap (used to draw only nearby changes)."""
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


def add_events_layer(fmap, events, name="Detected changes"):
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
    st.markdown(f"<div class='tm-sec'>🛰️ GeoPulse <span class='tm-dim'>v{__version__}</span></div>", unsafe_allow_html=True)
    st.caption("Satellite change intelligence for a selected area")
    st.markdown("<div class='tm-sec'>1 · Selected area</div>", unsafe_allow_html=True)
    roi_method = st.radio("How to choose the area", ["Preset", "Bounding box", "Draw on map", "Upload GeoJSON", "Saved area"],
                          help="Preset places, typed corner coordinates, a shape drawn on the map, a GeoJSON file, or an area you saved.")
    roi_name = st.text_input("Area name", value="Akurdi sample area")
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
        st.caption("Draw a polygon or rectangle on the map in the **Area & Map** tab, then press *Use drawn shape as the area*.")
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
            pick = st.selectbox("Saved area", range(len(saved)), format_func=lambda i: f"{saved[i]['name']} ({saved[i]['roi_id']})")
            roi_geometry = saved[pick]["geometry"]
            roi_name = saved[pick]["name"]
        else:
            roi_error = "No saved areas yet. Save one from the Area & Map tab."

    st.markdown("<div class='tm-sec'>2 · Time period</div>", unsafe_allow_html=True)
    start_date = st.date_input("Start date", value=date(2022, 1, 1), max_value=date.today())
    end_date = st.date_input("End date", value=date.today() - timedelta(days=1), max_value=date.today())

    st.markdown("<div class='tm-sec'>3 · Satellite data source</div>", unsafe_allow_html=True)
    sensor_key = st.selectbox("Satellite images", list(STAC_PROFILES), format_func=lambda k: STAC_PROFILES[k].display_name,
                              help="Sentinel-2 (10 m) from Planetary Computer or Copernicus, or Landsat (30 m, longer history).")
    profile = get_profile(sensor_key)
    max_cloud = st.slider("Maximum cloud coverage (%)", 0, 100, 30, 5, help=TIPS["cloud"])
    st.caption(f"Image resolution **{profile.native_resolution_m:g} m** · indices {', '.join(i.upper() for i in profile.supported_indices)}",
               help=" · ".join(f"{i.upper()}: {index_help(i)}" for i in profile.supported_indices))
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
    roi_error = f"The selected area ({roi_area:.0f} km²) is larger than the limit ({SETTINGS.max_roi_km2:.0f} km²)."
dates_ok = start_date < end_date
ready = bool(roi_geometry) and not roi_error and dates_ok
center = list(reversed(roi_centroid(roi_geometry))) if roi_geometry else [18.65, 73.77]

# ----------------------------------------------------------------------------- header
st.markdown(
    f"<div class='tm-hero'><h1>GeoPulse · Satellite Change Intelligence</h1>"
    f"<p>Find satellite images of an area, measure what changed between dates and keep a record of each change "
    f"· v{__version__}</p></div>",
    unsafe_allow_html=True,
)
all_events = event_store.list_change_events(limit=2000)
k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Total area", f"{roi_area:,.2f} km²" if roi_geometry else "—", f"{roi_area * 100:,.0f} ha" if roi_geometry else None,
          delta_color="off", help=TIPS["total_area"])
k2.metric("Observation period", f"{(end_date - start_date).days} days" if dates_ok else "invalid",
          f"{start_date:%d %b %Y} – {end_date:%d %b %Y}" if dates_ok else None, delta_color="off", help=TIPS["period"])
found_state = st.session_state.get("found")
k3.metric("Satellite images available", len(found_state["observations"]) if found_state else "—",
          (f"{found_state['catalogue_count']} before removing duplicates" if found_state else "search in Satellite Images"),
          delta_color="off", help=TIPS["images"])
k4.metric("Changes detected", len(all_events), help=TIPS["changes_detected"])
k5.metric("Changes to review", sum(1 for e in all_events if e["lifecycle_state"] != "resolved"), help=TIPS["changes_review"])
if roi_error:
    st.error(roi_error)
if not dates_ok:
    st.error("End date must be later than start date.")

TAB_LABELS = ["🗺️ Area & Map", "🛰️ Satellite Images", "📈 Analysis & Comparison", "🧭 Detected Changes", "🧩 Context",
              "🇪🇺 Copernicus", "📄 Reports", "⚙️ Settings & Status"]
try:  # only the open tab is computed (faster); Streamlit >= 1.50
    tabs = st.tabs(TAB_LABELS, key="main_tab", on_change="rerun")
except TypeError:
    tabs = st.tabs(TAB_LABELS)


def is_open(tab) -> bool:
    return getattr(tab, "open", None) is not False

# ============================================================================= Area & Map
with tabs[0]:
    if is_open(tabs[0]):
        left, right = st.columns([1.7, 1])
        with left:
            imagery = st.toggle("Satellite basemap", value=False, help="Esri reference imagery of unknown date; display only, not used in the analysis.")
            fmap = base_map(center, 13, imagery)
            if roi_geometry:
                folium.GeoJson(roi_geometry, name="Selected area", style_function=lambda _: {"color": "#0b3d62", "weight": 3, "fillOpacity": 0.08},
                               tooltip=roi_name).add_to(fmap)
                w, s, e, n = roi_bounds(roi_geometry)
                fmap.fit_bounds([[s, w], [n, e]])
            if all_events:
                add_events_layer(fmap, [e for e in all_events if e.get("bbox") and _bbox_hits(e["bbox"], roi_bounds(roi_geometry))] if roi_geometry else all_events,
                             "Detected changes in this area")
            Draw(export=False, draw_options={"polyline": False, "circle": False, "marker": False, "circlemarker": False,
                                             "polygon": True, "rectangle": True}).add_to(fmap)
            folium.LayerControl(collapsed=True).add_to(fmap)
            map_state = st_folium(fmap, height=480, use_container_width=True, key="roi_map",
                                  returned_objects=["last_active_drawing"])
            drawn = (map_state or {}).get("last_active_drawing")
            if drawn and st.button("Use drawn shape as the area", type="primary"):
                try:
                    st.session_state["drawn_roi"] = normalize_geometry(drawn)
                    st.success("Drawn area stored. Select **Draw on map** in the sidebar if it is not already selected.")
                    st.rerun()
                except ROIError as exc:
                    st.error(str(exc))
            st.caption("Coloured shapes are detected changes stored for this area. The satellite basemap is for orientation only.")
        with right:
            st.markdown("<div class='tm-sec'>Selected area</div>", unsafe_allow_html=True)
            if roi_geometry:
                w, s, e, n = roi_bounds(roi_geometry)
                st.markdown(f"**{roi_name}** · {badge(roi_method)} {badge(roi_geometry['type'])}", unsafe_allow_html=True)
                st.write(f"Total area **{roi_area:,.3f} km²** ({roi_area * 100:,.1f} ha) · W {w:.4f} S {s:.4f} E {e:.4f} N {n:.4f}")
                cells = roi_area * 1e6 / (profile.native_resolution_m ** 2)
                st.caption(f"≈ {cells:,.0f} pixels at {profile.native_resolution_m:g} m image resolution.")
                if roi_area > 400:
                    st.warning("Large area: the analysis will use coarser pixels than the image resolution to stay fast on a laptop.")
                st.download_button("Download area (GeoJSON)", json.dumps({"type": "Feature", "properties": {"name": roi_name}, "geometry": roi_geometry}, indent=2),
                                   file_name="terramind_roi.geojson", mime="application/geo+json")
                watch = st.checkbox("Add to watchlist (check for new images later)")
                if st.button("Save area"):
                    existing = event_store.find_roi_by_geometry(roi_geometry)
                    rid = event_store.save_roi(roi_name, roi_geometry, watch=watch, collection=sensor_key, max_cloud=float(max_cloud),
                                               roi_id=existing["roi_id"] if existing else None)
                    st.success(f"Saved {rid}.")
            st.markdown("<div class='tm-sec'>Watchlist</div>", unsafe_allow_html=True)
            watched = event_store.list_rois(watch_only=True)
            if watched:
                wdf = pd.DataFrame([{"Area": r["name"], "ID": r["roi_id"], "Images": r["collection"], "Last checked": r["last_checked_at"],
                                     "Newest image": r["last_seen_acquisition"]} for r in watched])
                wide(st.dataframe, wdf, hide_index=True)
                if st.button("Check watchlist for new images"):
                    for r in watched:
                        try:
                            res = check_for_new_observations(r)
                            st.write(f"**{r['name']}**: {len(res['new_observations'])} new catalogue observation(s) since {res['checked_from']}.")
                        except Exception as exc:
                            st.error(f"{r['name']}: {exc}")
                st.caption("Checks the catalogue for newly published images; a new image may still be cloudy.")
            else:
                st.caption("No watched areas yet.")

# ============================================================================= Satellite Images
with tabs[1]:
    if is_open(tabs[1]):
        _cat_name = "Copernicus Data Space" if profile.provider == "copernicus-dataspace" else "Microsoft Planetary Computer"
        st.markdown(f"<div class='tm-sec'>Satellite images · {profile.display_name}</div>", unsafe_allow_html=True)
        st.caption(f"Finds every image of the selected area and dates in the {_cat_name} catalogue (up to 500), removes duplicates and "
                   "shows the real capture dates.")
        if st.button("Search catalogue", type="primary", disabled=not ready):
            try:
                with st.spinner("Searching the satellite catalogue…"):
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
            st.warning("The area, dates, data source or cloud limit changed since the last search. Search again to refresh.")
        if found:
            obs = found["observations"]
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Catalogue results", found["catalogue_count"], help="Items returned by the catalogue before removing duplicates.")
            c2.metric("Satellite images available", len(obs), help=TIPS["images"])
            c3.metric("Duplicates removed", len(found["removed"]), help="Same image published twice, or same-day tiles merged into one.")
            c4.metric("Quarters with no image", len(found["gaps_quarter"]), help="3-month periods with no image under the cloud limit.")
            if found.get("truncated"):
                st.warning("The search hit the result limit; shorten the period or lower the cloud limit to see every image.")
            if obs:
                df = pd.DataFrame([o.summary() for o in obs])
                st.markdown("<div class='tm-sec'>Choose images for the analysis</div>", unsafe_allow_html=True)
                s1, s2, s3 = st.columns([1.2, 1, 1.4])
                strategy = s1.selectbox("Pick", ["best_per_quarter", "best_per_month", "best_per_year", "all"],
                                        format_func=lambda s: {"best_per_quarter": "Least cloudy per quarter", "best_per_month": "Least cloudy per month",
                                                               "best_per_year": "Least cloudy per year", "all": "All images"}[s], key="obs_strategy",
                                        help="How images are picked automatically; you can still edit the list below.")
                max_obs = s2.slider("Maximum images", 2, 24, 8, key="obs_max", help="More images give a finer timeline but take longer.")
                season = s3.multiselect("Only these months", list(range(1, 13)),
                                        format_func=lambda m: date(2000, m, 1).strftime("%b"), key="obs_season",
                                        help="Compare the same season each year (e.g. Nov–Feb dry season in India) to avoid crop and monsoon effects.")
                auto = select_observations(obs, strategy, max_obs, season or None)
                id_to_label = {o.item_id: f"{o.date} · {o.platform} · {o.cloud_cover_pct:.1f}% cloud" for o in obs}
                chosen_ids = st.multiselect("Images to analyse (edit to override)", list(id_to_label), default=[o.item_id for o in auto],
                                            format_func=lambda i: id_to_label[i],
                                            key=f"obs_chosen_{strategy}_{max_obs}_{'-'.join(map(str, season))}")
                st.session_state["chosen_ids"] = chosen_ids
                st.session_state["sampling"] = {"strategy": strategy, "max_obs": max_obs, "season": season}
                df["selected"] = df["item_id"].isin(chosen_ids)
                df["Status"] = np.where(df["selected"], "Selected for analysis", "Not selected")
                import altair as alt

                chart = alt.Chart(df).mark_point(filled=True).encode(
                    x=alt.X("date:T", title="Image capture date"),
                    y=alt.Y("cloud_cover_pct:Q", title="Cloud coverage (%)"),
                    color=alt.Color("Status:N", scale=alt.Scale(domain=["Selected for analysis", "Not selected"], range=["#e6550d", "#6baed6"]), legend=None),
                    shape=alt.Shape("Status:N", scale=alt.Scale(domain=["Selected for analysis", "Not selected"], range=["diamond", "circle"]), legend=None),
                    size=alt.condition(alt.datum.selected, alt.value(150), alt.value(40)),
                    opacity=alt.condition(alt.datum.selected, alt.value(1.0), alt.value(0.55)),
                    tooltip=[alt.Tooltip("date:N", title="date"), alt.Tooltip("platform:N", title="satellite"),
                             alt.Tooltip("cloud_cover_pct:Q", title="cloud %", format=".1f"), alt.Tooltip("roi_coverage_pct:Q", title="area covered %", format=".0f"),
                             "Status"],
                ).properties(height=190, title="Image timeline (real capture dates)")
                g1_, g2_ = st.columns([3, 1])
                with g1_:
                    wide(st.altair_chart, chart)
                with g2_:
                    from terramind.legends import series_legend_html

                    st.markdown(series_legend_html([
                        {"colour": "#e6550d", "name": "◆ Selected", "meaning": f"{int(df['selected'].sum())} image(s) to analyse",
                         "period": "", "unit": "% cloud"},
                        {"colour": "#6baed6", "name": "● Not selected", "meaning": f"{int((~df['selected']).sum())} other image(s)", "period": "",
                         "unit": "% cloud"}], f"{start_date:%b %Y} – {end_date:%b %Y}"), unsafe_allow_html=True)
                    st.caption("Height = cloud coverage of the whole image. Lower is better.")
                view_df = pd.DataFrame({
                    "Use": df["selected"], "Image date": pd.to_datetime(df["date"]).dt.date, "Satellite": df["platform"],
                    "Cloud coverage": df["cloud_cover_pct"], "Area covered": df.get("roi_coverage_pct"),
                    "Resolution": df.get("native_resolution_m"), "Image quality": df["quality_flags"].map(lambda f: ", ".join(f) if isinstance(f, list) and f else "ok"),
                })
                page_size = 25
                n_pages = max(1, -(-len(view_df) // page_size))
                pg1, pg2 = st.columns([1, 5])
                page = int(pg1.number_input("Page", 1, n_pages, 1, key="obs_page", help=f"{len(view_df)} images, {page_size} per page")) if n_pages > 1 else 1
                pg2.caption(f"Showing {min(len(view_df), (page - 1) * page_size + 1)}–{min(len(view_df), page * page_size)} of {len(view_df)} images")
                wide(st.dataframe, view_df.iloc[(page - 1) * page_size: page * page_size], hide_index=True,
                     height=min(36 + 35 * min(page_size, len(view_df)), 330),
                     column_config={
                         "Use": st.column_config.CheckboxColumn("Use", help="Selected for the analysis (edit the list above)", width="small"),
                         "Cloud coverage": st.column_config.NumberColumn(format="%.1f%%", help=TIPS["cloud"]),
                         "Area covered": st.column_config.NumberColumn(format="%.0f%%", help=TIPS["coverage"]),
                         "Resolution": st.column_config.NumberColumn(format="%g m", help=TIPS["resolution"]),
                         "Image quality": st.column_config.TextColumn(help="Quality notes from the metadata (e.g. Landsat-7 stripes, old processing)."),
                     })
                with st.expander("Advanced image details (all metadata columns)"):
                    adv = df.drop(columns=["Status"]).rename(columns={
                        "date": "Image date", "platform": "Satellite", "cloud_cover_pct": "Cloud coverage %", "roi_coverage_pct": "Area covered %",
                        "native_resolution_m": "Resolution (m)", "tile_id": "Image tile", "processing_baseline": "Processing version",
                        "quality_flags": "Image quality", "item_id": "Image identifier", "selected": "Selected", "acquired_at": "Capture time (UTC)",
                        "provider": "Provider", "collection": "Collection", "sensor": "Sensor", "bands": "Bands", "crs": "Projection",
                        "access": "Access", "license": "Licence", "processing_status": "Processing status"})
                    wide(st.dataframe, adv, hide_index=True, height=300)
                with st.expander(f"Quarters with no image ({len(found['gaps_quarter'])})"):
                    st.write(", ".join(found["gaps_quarter"]) or "None: every quarter has at least one image under the cloud limit.")
                with st.expander(f"Removed duplicates and merged same-day tiles ({len(found['removed'])})"):
                    if found["removed"]:
                        wide(st.dataframe, pd.DataFrame(found["removed"]), hide_index=True)
                    else:
                        st.write("None.")
                with st.expander("Quick look at one image (provider preview of the full tile)"):
                    pick = st.selectbox("Image", [o.item_id for o in obs], format_func=lambda i: id_to_label[i])
                    o = next(x for x in obs if x.item_id == pick)
                    href = (o.raw.get("assets", {}).get("rendered_preview") or {}).get("href")
                    if href:
                        st.image(href, caption=f"{o.date} full-tile preview rendered by the provider (not cropped to your area)", width=420)
                    else:
                        st.caption("No rendered preview asset in this item.")
                    st.json(o.summary())
            else:
                st.info("No images matched. Widen the period, raise the cloud limit or check the area.")

# ============================================================================= Change analysis
with tabs[2]:
    if is_open(tabs[2]):
        found = st.session_state.get("found")
        if not found:
            st.info("First search for images in the **Satellite Images** tab.")
        else:
            with st.expander("Analysis settings", expanded=st.session_state.get("run") is None):
                a1, a2, a3, a4 = st.columns(4)
                index = a1.selectbox("Index to measure change", profile.supported_indices, format_func=lambda i: INDEX_DEFINITIONS[i]["label"],
                                     key="an_index", help=" · ".join(f"{i.upper()}: {index_help(i)}" for i in profile.supported_indices))
                threshold = a2.slider("Significant change level", 0.05, 0.60, 0.20, 0.01, key="an_thr", help=TIPS["threshold"])
                pair_mode = a3.selectbox("Which images to compare", ["consecutive", "baseline", "first_last"],
                                         format_func=lambda m: {"consecutive": "Each image with the next", "baseline": "First image with each later one",
                                                                "first_last": "First with last only"}[m], key="an_pair")
                min_pixels = a4.number_input("Smallest change to record (pixels)", 1, 500, 6, key="an_minpx",
                                             help="Changed patches smaller than this are not stored as detected changes.")
                b1, b2, b3 = st.columns(3)
                res_options = sorted({float(profile.native_resolution_m), 20.0, 30.0, 60.0})
                res_choice = b1.selectbox("Analysis pixel size", res_options, key="an_res",
                                          format_func=lambda r: f"{r:g} m" + (" (image resolution)" if r == profile.native_resolution_m else ""),
                                          help="Larger pixels run faster but show less detail.")
                min_clear = b2.slider("Minimum cloud-free share per image", 0.1, 1.0, 0.3, 0.05, key="an_clear",
                                      help="Images with less of your area cloud-free than this are skipped.")
                extra = b3.multiselect("Also calculate", [i for i in profile.supported_indices if i != index],
                                       default=[i for i in ("ndwi", "ndbi") if i in profile.supported_indices and i != index], key=f"an_extra_{index}",
                                       help="Extra indices shown in the time series and tables.")
            chosen_ids = st.session_state.get("chosen_ids", [])
            stale = st.session_state.get("found_key") != ((json.dumps(roi_geometry), str(start_date), str(end_date), sensor_key, max_cloud) if roi_geometry else None)
            if stale:
                st.warning("The area, dates, data source or cloud limit changed since the last search. "
                           "Search again in the **Satellite Images** tab before running: images from one source cannot be analysed with another.")
            st.caption(f"{len(chosen_ids)} image(s) selected in the Satellite Images tab. New and updated detected changes are saved locally.")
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
                    st.success(f"Run {result['run_id']}: {len(result['loaded']['usable'])} images used, {len(result['pairs'])} comparisons, "
                               f"{len(result['detections'])} changed patches → {len(result['association']['created'])} new and "
                               f"{len(result['association']['updated'])} updated detected changes.")
                except Exception as exc:
                    bar.empty()
                    st.error(f"Analysis failed: {exc}")
            run = st.session_state.get("run")
            if run:
                render_results(run, center=center, roi_geometry=roi_geometry, badge=badge)
                st.caption("Coloured pixels mark index changes above the chosen level. They can come from real land change, season, haze, "
                           "lighting or small misalignment; they are not verified land-use changes or causes.")

# ============================================================================= Change Events
with tabs[3]:
    if is_open(tabs[3]):
        st.markdown("<div class='tm-sec'>Detected changes <span class='tm-dim'>· stored across runs; each record links the changed patches "
                    "seen on several dates</span></div>", unsafe_allow_html=True)
        f1, f2, f3 = st.columns(3)
        rois = event_store.list_rois()
        roi_names = {r["roi_id"]: r["name"] for r in rois}
        roi_filter = f1.selectbox("Area", ["All"] + list(roi_names), format_func=lambda r: "All" if r == "All" else f"{roi_names[r]} ({r})", key="ev_roi")
        state_filter = f2.selectbox("Status", ["All"] + LIFECYCLE_STATES, key="ev_state",
                                    help="candidate = new; active / monitoring = being followed; verified = confirmed by a person; resolved = closed.")
        cat_filter = f3.selectbox("Type of change", ["All"] + list(SIGNAL_LABELS), key="ev_cat",
                                  format_func=lambda c: "All" if c == "All" else SIGNAL_LABELS[c])
        events = event_store.list_change_events(roi_id=None if roi_filter == "All" else roi_filter,
                                                state=None if state_filter == "All" else state_filter)
        if cat_filter != "All":
            events = [e for e in events if e["change_category"] == cat_filter]
        if not events:
            st.info("No detected changes match. Run an analysis to create them.")
        else:
            edf = pd.DataFrame([{
                "Change ID": e["event_id"], "Type": e.get("category_label"), "Status": e["lifecycle_state"], "Review": e["review_status"],
                "First seen": e.get("first_observed_at"), "Last seen": e.get("last_observed_at"),
                "Started after": (e.get("onset_window") or {}).get("after"), "Area (ha)": e.get("affected_area_ha"),
                "Evidence score*": (e.get("confidence") or {}).get("evidence_score"), "Patches": len(e.get("detection_records", [])),
                "Area name": e.get("roi_name"),
            } for e in events])
            wide(st.dataframe, edf, hide_index=True, height=230, column_config={
                "Area (ha)": st.column_config.NumberColumn(format="%.2f"),
                "Evidence score*": st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.2f",
                                                                   help="Simple 0–1 heuristic, not a probability or accuracy.")})
            st.caption("*Evidence score is a simple heuristic (0–1), not a probability or measured accuracy.")
            import altair as alt

            from terramind.legends import series_legend_html

            tl = edf.copy()
            tl["Started after"] = tl["Started after"].fillna(tl["First seen"])
            if len(tl) > 60:
                tl = tl.sort_values("Area (ha)", ascending=False).head(60)
            label_color = {SIGNAL_LABELS.get(k, k): v for k, v in CATEGORY_COLORS.items()}
            present = [lbl for lbl in label_color if lbl in set(tl["Type"])]
            gantt = alt.Chart(tl).mark_bar(height=8).encode(
                x=alt.X("Started after:T", title="Date"), x2="Last seen:T", y=alt.Y("Change ID:N", sort="-x", title=None),
                color=alt.Color("Type:N", scale=alt.Scale(domain=present, range=[label_color[p_] for p_ in present]), legend=None),
                tooltip=list(tl.columns)).properties(
                height=max(110, 14 * len(tl)), title="When each change started and was last seen" + (" (60 largest)" if len(edf) > 60 else ""))
            gc1, gc2 = st.columns([3, 1])
            with gc1:
                wide(st.altair_chart, gantt)
            with gc2:
                st.markdown(series_legend_html([{"colour": label_color[p_], "name": p_, "meaning": "bars and map shapes", "period": "", "unit": ""}
                                                for p_ in present], "Colours (type of change)"), unsafe_allow_html=True)
                st.caption("Bar: from the earlier image where it started to the last image where it was seen.")
            emap = base_map(center, 12)
            add_events_layer(emap, events)
            b = [e["bbox"] for e in events if e.get("bbox")]
            if b:
                emap.fit_bounds([[min(x[1] for x in b), min(x[0] for x in b)], [max(x[3] for x in b), max(x[2] for x in b)]])
            folium.LayerControl().add_to(emap)
            st_folium(emap, height=380, use_container_width=True, key="events_map", returned_objects=[])

            st.markdown("<div class='tm-sec'>Change details and actions</div>", unsafe_allow_html=True)
            eid = st.selectbox("Detected change", [e["event_id"] for e in events])
            ev = event_store.get_change_event(eid)
            c1, c2 = st.columns([1.3, 1])
            with c1:
                state_kind = "ok" if ev["lifecycle_state"] in ("verified", "monitoring") else "warn"
                st.markdown(f"**{ev['event_id']}** · {badge(ev['category_label'])} {badge(ev['lifecycle_state'], state_kind)} "
                            f"{badge('review: ' + ev['review_status'])}", unsafe_allow_html=True)
                ow = ev.get("onset_window") or {}
                st.write(f"Started between **{ow.get('after')}** and **{ow.get('before')}** · last seen {ev['last_observed_at']} · "
                         f"area ≈ {ev['affected_area_ha']} ha · {len(ev['detection_records'])} patch(es) across {len(ev['observations'])} image(s)")
                if ev["uncertainty"]["flags"]:
                    st.write("Caution notes: " + ", ".join(f"`{f}`" for f in ev["uncertainty"]["flags"]))
                for note in ev["uncertainty"].get("notes", []):
                    st.caption("• " + note)
                det_df = pd.DataFrame([{"Patch": d["detection_id"], "Earlier image": d["before"]["date"], "Later image": d["after"]["date"],
                                        "Area (ha)": d["area_ha"], "Mean index change": d["mean_delta"], "Score": d["evidence_score"],
                                        "Why linked": (d.get("association") or {}).get("reason", "created this change")} for d in ev["detection_records"]])
                wide(st.dataframe, det_df, hide_index=True)
                hist = pd.DataFrame([{"at": h["at"], "action": h["action"], "actor": h["actor"], "details": json.dumps(h["details"])} for h in ev["history"]])
                with st.expander("History (every action recorded)", expanded=False):
                    wide(st.dataframe, hist, hide_index=True)
                with st.expander("Full record (JSON)"):
                    st.json(ev)
            with c2:
                actor = st.text_input("Your name / initials", value="analyst")
                allowed = sorted(ALLOWED_TRANSITIONS[ev["lifecycle_state"]])
                new_state = st.selectbox("Change status to", allowed)
                note = st.text_input("Note (reason)")
                if st.button("Apply status"):
                    try:
                        event_store.upsert_change_event(event_engine.transition(ev, new_state, actor, note))
                        st.rerun()
                    except EventError as exc:
                        st.error(str(exc))
                rstatus = st.selectbox("Review status", REVIEW_STATUSES, index=REVIEW_STATUSES.index(ev["review_status"]))
                if st.button("Save review status"):
                    event_store.upsert_change_event(event_engine.review(ev, rstatus, actor, note))
                    st.rerun()
                hyp = st.text_input("Add a possible explanation")
                if st.button("Add explanation") and hyp.strip():
                    event_store.upsert_change_event(event_engine.add_hypothesis(ev, hyp.strip(), actor))
                    st.rerun()
                same_cat = [e["event_id"] for e in events if e["event_id"] != eid and e["change_category"] == ev["change_category"] and e["lifecycle_state"] != "resolved"]
                if same_cat:
                    other = st.selectbox("Merge another change into this one", same_cat)
                    if st.button("Merge"):
                        p_ev, s_ev = event_engine.merge_events(ev, event_store.get_change_event(other), actor, note)
                        event_store.upsert_change_event(p_ev)
                        event_store.upsert_change_event(s_ev)
                        st.rerun()
                if len(ev["detection_records"]) > 1:
                    to_split = st.multiselect("Move these patches into a new change record", [d["detection_id"] for d in ev["detection_records"]])
                    if st.button("Split") and to_split:
                        try:
                            parent, child = event_engine.split_event(ev, to_split, actor, note)
                            event_store.upsert_change_event(parent)
                            event_store.upsert_change_event(child)
                            st.rerun()
                        except EventError as exc:
                            st.error(str(exc))
                if st.button("Add land-cover context"):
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
                    st.markdown("**Supporting context (not ground truth)**")
                    for r in ev["evidence_records"]:
                        st.caption(f"{r['kind']} · {r.get('year', '')} · {r['source']}")
                        if r.get("composition"):
                            wide(st.dataframe, pd.DataFrame(r["composition"]), hide_index=True)
                if ev.get("hypotheses"):
                    st.markdown("**Possible explanations**")
                    for h in ev["hypotheses"]:
                        st.caption(f"{h['hypothesis_id']} [{h['status']}] {h['statement']}")

# ============================================================================= Context
with tabs[4]:
    if is_open(tabs[4]):
        st.markdown("<div class='tm-sec'>Context for the selected area</div>", unsafe_allow_html=True)
        st.caption("Background layers that help explain changes. They are models or volunteer data with their own errors, not ground truth.")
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
                    x=alt.X("pct:Q", title="% of area"), y=alt.Y("class_name:N", title=None), color="year:N", yOffset="year:N",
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

# ============================================================================= Copernicus
with tabs[5]:
    if is_open(tabs[5]):
        st.markdown("<div class='tm-sec'>Copernicus Data Space · Sentinel-2 and Sentinel-1</div>", unsafe_allow_html=True)
        st.caption("The official EU Copernicus data service. Free account with any email. Catalogue search needs no login. "
                   "Credentials are read from your local .env file only and are never shown or stored by GeoPulse.")
        cs = cdse.credential_status()
        q1, q2, q3 = st.columns(3)
        q1.markdown("**Catalogue search**<br>" + badge("public", "ok"), unsafe_allow_html=True)
        q2.markdown("**Pixel reads (S3 keys)**<br>" + (badge("configured", "ok") if cs["s3_keys"] else badge("not set", "warn")), unsafe_allow_html=True)
        q3.markdown("**Product download (account)**<br>" + (badge("configured", "ok") if cs["account"] else badge("not set", "warn")), unsafe_allow_html=True)
        with st.expander("How to set up Copernicus access (5 minutes, done on your own computer)", expanded=not (cs["s3_keys"] and cs["account"])):
            st.markdown(f"""
1. Register for free at [dataspace.copernicus.eu]({cdse.REGISTER_URL}) (any email works).
2. Open the [S3 key manager]({cdse.S3_KEYS_MANAGER}), log in, click **Add credentials** and copy both keys (the secret is shown once).
3. Open the `.env` file in the project folder (copy `.env.example` if it does not exist) and fill in
   `CDSE_S3_ACCESS_KEY`, `CDSE_S3_SECRET_KEY` and, for full product downloads, `CDSE_USERNAME` and `CDSE_PASSWORD`.
4. Restart the dashboard, then choose **Sentinel-2 L2A via Copernicus Data Space** under *Optical data source* in the sidebar.
5. Optional check from the Anaconda Prompt: `python scripts\\check_copernicus.py`

Never paste these keys into a chat, an email or a commit.
""")
        st.markdown("<div class='tm-sec'>Sentinel-1 radar images for this area (list only)</div>", unsafe_allow_html=True)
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

        st.markdown("<div class='tm-sec'>Download a complete original Sentinel-2 product</div>", unsafe_allow_html=True)
        found_c = st.session_state.get("found")
        cdse_obs = [o for o in (found_c or {}).get("observations", []) if o.provider == "copernicus-dataspace"]
        if not cdse_obs:
            st.info("Search in the Satellite Images tab with *Sentinel-2 L2A via Copernicus Data Space* selected to list products here.")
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
with tabs[6]:
    if is_open(tabs[6]):
        st.markdown("<div class='tm-sec'>Reports and downloads</div>", unsafe_allow_html=True)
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
            r1.download_button("Area report (HTML)", html_doc, file_name=f"terramind_report_{run['run_id']}.html", mime="text/html", type="primary")
            r2.download_button("Run bundle (JSON)", run_bundle(run_id=run["run_id"], params=run["params"], observations=[o.summary() for o in run["chosen"]],
                                                             time_series=run["time_series"], pairs=run["pairs"], events=stored,
                                                             processing_log=run["loaded"]["log"]),
                               file_name=f"terramind_run_{run['run_id']}.json", mime="application/json")
            r3.download_button("Detected changes of this run (GeoJSON)", json.dumps(event_store.events_to_geojson(stored), default=str),
                               file_name=f"terramind_events_{run['run_id']}.geojson", mime="application/geo+json")
            st.caption("The HTML report is self-contained (images embedded). Open it in a browser and use Print → Save as PDF if a PDF is needed.")
        else:
            st.info("Run an analysis to create a report for the selected area.")
        st.markdown("<div class='tm-sec'>All detected changes</div>", unsafe_allow_html=True)
        allev = event_store.list_change_events(with_history=True)
        if allev:
            e1, e2 = st.columns(2)
            e1.download_button("All changes (GeoJSON)", json.dumps(event_store.events_to_geojson(allev), default=str), file_name="terramind_events.geojson")
            e2.download_button("All changes with history (JSON)", json.dumps(allev, indent=2, default=str), file_name="terramind_events.json")
        runs = event_store.list_runs()
        if runs:
            with st.expander(f"Analysis runs ({len(runs)})"):
                wide(st.dataframe, pd.DataFrame([{"run_id": r["run_id"], "created_at": r["created_at"], "roi_id": r["roi_id"],
                                                  **{k: v for k, v in r["summary"].items() if k != "log"}} for r in runs]), hide_index=True)
        legacy = event_store.list_events()
        if legacy:
            with st.expander(f"Older v0.2 change list ({len(legacy)})"):
                ldf = pd.DataFrame(legacy)
                wide(st.dataframe, ldf, hide_index=True)
                st.download_button("Export legacy register (CSV)", ldf.to_csv(index=False), "terramind_events_v02.csv", "text/csv")

# ============================================================================= Status & tools
with tabs[7]:
    if is_open(tabs[7]):
        st.markdown("<div class='tm-sec'>Data sources and status</div>", unsafe_allow_html=True)
        ohsome_badge = badge("key configured", "ok") if SETTINGS.ohsome_enabled else badge("needs key", "warn")
        _cs = cdse.credential_status()
        cdse_keys = "set" if _cs["s3_keys"] else "not set"
        cdse_acct = "set" if _cs["account"] else "not set"
        st.markdown(
            f"""
| Data source / feature | Status in this version |
|---|---|
| Planetary Computer STAC · Sentinel-2 L2A | {badge('implemented', 'ok')} multi-date search, de-duplication, SCL masking, baseline-04.00 offset correction |
| Planetary Computer STAC · Landsat C2 L2 | {badge('implemented', 'ok')} QA_PIXEL masking, scale/offset; Landsat-7 SLC-off flagged |
| Impact Observatory annual land cover | {badge('implemented', 'ok')} land-cover context for the area and its changes (2017–2023) |
| ohsome API v2 (OSM history) | {ohsome_badge} mapped road-length series |
| Copernicus Data Space · Sentinel-2 L2A | {badge('implemented', 'ok')} public search; pixel reads with your S3 keys ({cdse_keys}); full product download with your account ({cdse_acct}) |
| Copernicus Data Space · Sentinel-1 GRD | {badge('partial', 'warn')} catalogue search only; SAR analysis pending |
| NISAR radar | {badge('planned', 'off')} |
| Evidence search, knowledge graph, agents, forecasting | {badge('planned', 'off')} |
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
        with st.expander("How to read the results"):
            st.markdown("""
- **Changed patch (detection)**: an outline where an index changed by more than the chosen level between two images.
- **Detected change (Change Event)**: a stored record that links changed patches seen on several dates in the same place. Every linking decision is saved.
- **Started between**: the change happened after the earlier image and before the later image where it first appeared.
- **Evidence score**: a simple 0–1 heuristic, *not* a probability. No accuracy has been measured.
- **Types** are index signals (e.g. *vegetation-loss signal*), not verified land-use classes or causes.
- **NDVI** vegetation · **NDWI / MNDWI** water · **NDBI** built-up: see the ⓘ next to each index for its meaning.
""")
