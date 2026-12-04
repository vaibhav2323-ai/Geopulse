"""Detailed results view of a completed multi-temporal run (Streamlit), organised in six sections.

It only *reads* the output of `workflow.run_investigation` (scenes, usable observations, grid, pairs,
search results). Search and analysis are not changed or re-run here. Every number, map and sentence is
computed from the run's real, cloud-masked rasters; masked pixels are reported as unavailable, never as
"no change".
"""
from __future__ import annotations

import json
from datetime import date
from typing import Any, Callable

import folium
import numpy as np
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from .comparison import (CHANGE_PALETTES, DEFAULT_PALETTE, DIFFERENCE_STOPS, INTENSITY_STOPS, animation_gif, change_boundaries,
                         change_timeline, class_rgba, compare_two, count_rgba, difference_rgba, inspect_point, intensity_rgba,
                         observation_timeline, palette_hex, period_palette, ramp_legend_html, sector_polygon, timeline_rgba)
from .sensors import INDEX_DEFINITIONS
from .visualization import geotiff_bytes, index_legend_html, index_rgba, mask_to_rgba, overlay_for_folium

ESRI_TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
ESRI_ATTR = "Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community"
CATEGORY_COLORS = {
    "vegetation_loss_signal": "#b2182b", "vegetation_gain_signal": "#1b7837",
    "water_increase_signal": "#2166ac", "water_decrease_signal": "#8c510a",
    "builtup_or_bare_increase_signal": "#e08214", "builtup_or_bare_decrease_signal": "#7b3294",
}
SECTION_LABELS = ["📊 Overview", "🗺️ Interactive map", "🔀 Temporal comparison", "📈 Change statistics",
                  "🧭 Regional analysis", "📚 Data & methodology", "📋 Pair details & detections"]
CLASS_NAMES = {"decrease": "Decrease", "increase": "Increase", "moderate": "Moderate change", "unchanged": "No significant change",
               "not_comparable": "Unavailable (cloud / shadow / nodata)"}


# ----------------------------------------------------------------------------- small helpers
def _wide(fn, *args, **kwargs):
    try:
        return fn(*args, width="stretch", **kwargs)
    except TypeError:
        return fn(*args, use_container_width=True, **kwargs)


def _zoom_for(roi_geometry, width_px: int = 700) -> int:
    """Zoom level that fits the ROI in a map ~width_px wide (used as the initial view, so a map rendered in a
    hidden tab still opens on the ROI instead of the whole world)."""
    import math

    from .geo import roi_bounds

    w, s, e, n = roi_bounds(roi_geometry)
    span = max(e - w, (n - s) * 1.3, 1e-4)
    return int(max(3, min(17, math.floor(math.log2(360.0 * width_px / (256.0 * span))))))


def _fit_when_visible(m, roi_geometry) -> None:
    """Re-fit the map to the ROI when its container becomes visible (Leaflet cannot fit bounds while the
    Streamlit tab holding the map is hidden; found in the v0.3.2 live test)."""
    from branca.element import MacroElement
    from jinja2 import Template

    from .geo import roi_bounds

    w, s, e, n = roi_bounds(roi_geometry)

    class FitWhenVisible(MacroElement):
        _template = Template("""
        {% macro script(this, kwargs) %}
        (function(){
          var map = {{ this.map_name }};
          var b = [[{{ this.s }}, {{ this.w }}], [{{ this.n }}, {{ this.e }}]];
          var done = false;
          function check(){
            var c = map.getContainer();
            if (c.offsetWidth > 0 && c.offsetHeight > 0) {
              map.invalidateSize();
              if (!done) { map.fitBounds(b); done = true; }
            }
          }
          if (window.ResizeObserver) { new ResizeObserver(check).observe(map.getContainer()); }
          var n = 0; var t = setInterval(function(){ check(); if (done || ++n > 60) clearInterval(t); }, 500);
        })();
        {% endmacro %}
        """)

        def __init__(self):
            super().__init__()
            self._name = "FitWhenVisible"
            self.map_name = m.get_name()
            self.w, self.s, self.e, self.n = w, s, e, n

    m.add_child(FitWhenVisible())


def _map(center, roi_geometry, basemap: str = "OpenStreetMap", zoom: int | None = None) -> folium.Map:
    m = folium.Map(location=list(center), zoom_start=zoom or _zoom_for(roi_geometry), tiles=None, control_scale=True)
    osm = folium.TileLayer("OpenStreetMap", name="OpenStreetMap", show=basemap == "OpenStreetMap")
    esri = folium.TileLayer(ESRI_TILES, attr=ESRI_ATTR, name="Esri World Imagery", show=basemap != "OpenStreetMap")
    osm.add_to(m)
    esri.add_to(m)
    return m


def _fit(m, roi_geometry):
    from .geo import roi_bounds

    w, s, e, n = roi_bounds(roi_geometry)
    m.fit_bounds([[s, w], [n, e]])
    if hasattr(m, "m1"):  # DualMap
        _fit_when_visible(m.m1, roi_geometry)
        _fit_when_visible(m.m2, roi_geometry)
    else:
        _fit_when_visible(m, roi_geometry)


def _roi_layer(m, roi_geometry, color="#0b3d62"):
    folium.GeoJson(roi_geometry, name="ROI", style_function=lambda _: {"color": color, "weight": 2, "fillOpacity": 0}).add_to(m)


def _scene_image(scene: dict, layer: str, index: str):
    """Return (image, valid_or_None) for an imagery layer of a loaded scene."""
    if layer.startswith("False"):
        img = scene.get("false_color") if scene.get("false_color") is not None else scene["rgb"]
        return img, scene["inside"]
    if layer.endswith("map"):
        return index_rgba(scene["indices"][index], scene["valid"], index), None
    return scene["rgb"], scene["inside"]


def _legend_classes(pal: dict[str, str], summary: dict | None, show_unchanged: bool, idx_label: str) -> str:
    s = summary or {}
    items = [("decrease", f"{idx_label} decrease ≥ {s.get('threshold', '')}", s.get("decrease_ha")),
             ("increase", f"{idx_label} increase ≥ {s.get('threshold', '')}", s.get("increase_ha"))]
    if s.get("moderate_threshold") is not None:
        items.append(("moderate", f"moderate ({s['moderate_threshold']:g} ≤ |Δ| < {s['threshold']:g})", s.get("moderate_ha")))
    if show_unchanged:
        items.append(("unchanged", "no significant change", s.get("unchanged_ha")))
    items.append(("not_comparable", "unavailable (cloud / nodata)", s.get("not_comparable_ha")))
    return " &nbsp; ".join(f"<span style='color:{pal[k]};font-size:1.1rem'>■</span> {t}" + (f": <b>{v:,.1f} ha</b>" if v is not None else "")
                           for k, t, v in items)


def _boundary_layer(polys: list[dict], pal: dict[str, str], name: str = "Change boundaries") -> folium.FeatureGroup:
    fg = folium.FeatureGroup(name=name)
    for p in polys:
        c = pal.get(p["class"], "#333")
        tip = (f"{p['id']} · {CLASS_NAMES.get(p['class'], p['class'])} · {p['area_ha']:.2f} ha"
               + (f" · mean Δ {p['mean_delta']:+.3f}" if p.get("mean_delta") is not None else "")
               + (f" · {p['sector']}" if p.get("sector") else ""))
        folium.GeoJson(p["geometry"], style_function=lambda _, c=c: {"color": c, "weight": 1.5, "fill": False, "fillOpacity": 0},
                       tooltip=tip).add_to(fg)
    return fg


def _cache(name: str, key: tuple, fn: Callable[[], Any], keep: int = 6):
    """Tiny per-session memo (results depend only on the run and the chosen settings)."""
    store = st.session_state.setdefault(f"_rv_{name}", {})
    if key not in store:
        if len(store) >= keep:
            store.pop(next(iter(store)))
        store[key] = fn()
    return store[key]


def _swipe_html(m: folium.Map, left_layer, right_layer, left_label: str, right_label: str) -> None:
    """Add a swipe slider: `right_layer` (an ImageOverlay) is clipped to the right of a draggable divider."""
    from branca.element import MacroElement
    from jinja2 import Template

    class Swipe(MacroElement):
        _template = Template("""
        {% macro script(this, kwargs) %}
        (function(){
          var map = {{ this.map_name }};
          var right = {{ this.right_name }};
          var box = L.DomUtil.create('div', '', map.getContainer());
          box.style.cssText = 'position:absolute;left:0;right:0;bottom:8px;z-index:1000;text-align:center;pointer-events:none';
          box.innerHTML = '<span style="background:#fff;padding:2px 6px;border-radius:4px;font:12px sans-serif;float:left;margin-left:8px">◀ {{ this.left_label }}</span>'
            + '<span style="background:#fff;padding:2px 6px;border-radius:4px;font:12px sans-serif;float:right;margin-right:8px">{{ this.right_label }} ▶</span>';
          var line = L.DomUtil.create('div', '', map.getContainer());
          line.style.cssText = 'position:absolute;top:0;bottom:0;width:3px;background:#fff;box-shadow:0 0 4px #000;z-index:999;pointer-events:none';
          var range = L.DomUtil.create('input', '', map.getContainer());
          range.type = 'range'; range.min = 0; range.max = 1000; range.value = 500;
          range.style.cssText = 'position:absolute;top:50%;left:0;width:100%;z-index:1001;margin:0;opacity:0.85;cursor:ew-resize';
          L.DomEvent.disableClickPropagation(range);
          range.addEventListener('mousedown', function(){ map.dragging.disable(); });
          range.addEventListener('touchstart', function(){ map.dragging.disable(); });
          document.addEventListener('mouseup', function(){ map.dragging.enable(); });
          document.addEventListener('touchend', function(){ map.dragging.enable(); });
          function clip(){
            var el = right.getElement ? right.getElement() : null;
            var size = map.getSize();
            var x = size.x * range.value / 1000;
            line.style.left = (x - 1) + 'px';
            if (!el) return;
            var mr = map.getContainer().getBoundingClientRect();
            var er = el.getBoundingClientRect();
            var local = (x - (er.left - mr.left)) * (el.offsetWidth / Math.max(er.width, 1));
            el.style.clipPath = 'inset(0px 0px 0px ' + Math.max(0, local) + 'px)';
          }
          range.addEventListener('input', clip);
          map.on('move zoom zoomend resize viewreset moveend', clip);
          setTimeout(clip, 300);
        })();
        {% endmacro %}
        """)

        def __init__(self):
            super().__init__()
            self._name = "TerraMindSwipe"
            self.map_name = m.get_name()
            self.right_name = right_layer.get_name()
            self.left_label = left_label.replace("'", "")
            self.right_label = right_label.replace("'", "")

    m.add_child(Swipe())


# ----------------------------------------------------------------------------- main entry point
def render_results(run: dict, *, center: tuple[float, float], roi_geometry: dict, badge: Callable[[str], str]) -> None:
    import altair as alt
    import streamlit.components.v1 as components

    grid = run["grid"]
    profile = run["profile"]
    usable = run["loaded"]["usable"]
    scenes = run["loaded"]["scenes"]
    run_index = run["params"]["index"]
    run_thr = float(run["params"]["threshold"])
    labels = [o.date for o in usable]
    seq = [(o.date, scenes[o.item_id]) for o in usable]
    rid = run["run_id"]

    st.markdown(f"{badge(profile.display_name)} {badge(f'cell {grid.resolution_m:.1f} m')} {badge(str(grid.crs))} "
                f"{badge(INDEX_DEFINITIONS[run_index]['label'])} {badge('threshold ' + str(run['params']['threshold']))} "
                f"{badge(f'{len(usable)} processed dates')}", unsafe_allow_html=True)
    if grid.resolution_m > profile.native_resolution_m + 0.5:
        st.info(f"Analysis grid is {grid.resolution_m:.1f} m (coarser than native {profile.native_resolution_m:g} m) to keep processing light.")
    if len(labels) < 2:
        st.warning("At least two usable observations are needed for the detailed view.")
        return

    # ------------------------------------------------------------------ shared comparison settings
    with st.container(border=True):
        st.markdown("**Comparison settings** (used by every section below)")
        c1, c2, c3, c4, c5 = st.columns([1, 1, 1, 1, 1])
        b_label = c1.selectbox("Before (period A)", labels[:-1], index=0, key="cmp_before")
        a_opts = [x for x in labels if x > b_label]
        a_label = c2.selectbox("After (period B)", a_opts, index=len(a_opts) - 1, key="cmp_after")
        idx_opts = [i for i in profile.supported_indices if i in seq[0][1]["indices"]]
        cmp_index = c3.selectbox("Index", idx_opts, index=idx_opts.index(run_index) if run_index in idx_opts else 0,
                                 format_func=lambda i: INDEX_DEFINITIONS[i]["label"], key="cmp_index")
        thr = float(c4.slider("Strong change |Δ| ≥", 0.05, 0.6, run_thr, 0.01, key="cmp_thr"))
        mod_default = round(max(0.02, min(thr / 2, thr - 0.01)), 2)
        mod_on = c5.toggle("Show moderate change (yellow)", value=True, key="cmp_mod_on")
        mod_thr = None
        if mod_on:
            mod_thr = float(c5.slider("Moderate |Δ| ≥", 0.01, max(0.02, round(thr - 0.01, 2)), min(mod_default, round(thr - 0.01, 2)), 0.01,
                                      key="cmp_mod"))
            if mod_thr >= thr:
                mod_thr = None
        d1, d2, d3, d4 = st.columns([1.6, 1, 1, 1])
        palette = d1.selectbox("Colour scheme", list(CHANGE_PALETTES), index=list(CHANGE_PALETTES).index(DEFAULT_PALETTE), key="cmp_palette")
        sector_choice = d2.radio("Regions", ["3 × 3", "5 × 5"], horizontal=True, key="cmp_grid")
        show_unchanged = d3.checkbox("Draw unchanged (light grey)", value=False, key="cmp_show_unchanged")
        min_patch = int(d4.number_input("Min. boundary size (pixels)", 1, 500, max(4, int(run["params"].get("min_pixels", 6))), key="cmp_min_px"))
    sgrid = (3, 3) if sector_choice.startswith("3") else (5, 5)
    pal = palette_hex(palette)
    cl = INDEX_DEFINITIONS[cmp_index]["label"]
    sb, sa = scenes[usable[labels.index(b_label)].item_id], scenes[usable[labels.index(a_label)].item_id]
    ckey = (rid, b_label, a_label, cmp_index, thr, mod_thr, sgrid)
    try:
        cmp = _cache("cmp", ckey, lambda: compare_two(sb, sa, grid, index=cmp_index, threshold=thr, before_label=b_label, after_label=a_label,
                                                       extra_indices=[i for i in sb["indices"] if i != cmp_index], sector_grid=sgrid,
                                                       moderate_threshold=mod_thr))
    except RuntimeError as exc:
        st.error(f"These two dates cannot be compared: {exc}")
        return
    sm = cmp["summary"]
    polys = _cache("bnd", ckey + (min_patch,), lambda: change_boundaries(cmp["masks"], grid, signed_delta=cmp["signed_delta"],
                                                                         min_pixels=min_patch, sectors=cmp["sectors"]))
    tl = _cache("tl", (rid, cmp_index, thr, sgrid), lambda: change_timeline(seq, grid, index=cmp_index, threshold=thr, sector_grid=sgrid))
    cls_img = class_rgba(cmp["masks"], palette=palette, show_unchanged=show_unchanged)
    legend_html = _legend_classes(pal, sm, show_unchanged, cl)
    sectors_df = pd.DataFrame(cmp["sectors"]).drop(columns=["window"])
    ranked = sectors_df[sectors_df["comparable_pct"] > 0].sort_values("changed_pct", ascending=False)

    try:  # keep the open section across reruns (Prev / Next, settings changes); Streamlit >= 1.50
        sec = st.tabs(SECTION_LABELS, key="results_section", on_change="rerun")
    except TypeError:
        sec = st.tabs(SECTION_LABELS)

    # ================================================================== 1. Overview
    with sec[0]:
        from .geo import area_km2

        span = (date.fromisoformat(labels[-1]) - date.fromisoformat(labels[0])).days
        st.markdown(f"#### {run['params'].get('roi_name', 'ROI')} · {labels[0]} → {labels[-1]} ({span} days)")
        o1, o2, o3, o4, o5 = st.columns(5)
        o1.metric("ROI area (analysis grid)", f"{sm['roi_area_ha']:,.1f} ha", f"polygon {area_km2(roi_geometry) * 100:,.1f} ha", delta_color="off",
                  help="All statistics use the pixels whose centres fall inside the ROI on the analysis grid; the exact polygon area "
                       "differs slightly because of the pixel edges.")
        o2.metric("Dates processed", f"{len(usable)}", f"of {run['found'].get('catalogue_count', len(run['found']['observations']))} catalogued", delta_color="off")
        o3.metric("Comparable area (A vs B)", f"{sm['comparable_area_ha']:,.1f} ha", f"{sm['comparable_pct_of_roi']:.0f}% of ROI", delta_color="off")
        o4.metric("Area affected (strong change)", f"{sm['decrease_ha'] + sm['increase_ha']:,.1f} ha", f"{sm['affected_pct_of_roi']:.2f}% of ROI", delta_color="off")
        o5.metric(f"Median {cl}", f"{sm['median_after']:.3f}" if sm["median_after"] is not None else "—",
                  f"{sm['median_change']:+.3f} since {b_label}" if sm["median_change"] is not None else None)
        p1, p2, p3, p4, p5 = st.columns(5)
        p1.metric("Decreased", f"{sm['decrease_ha']:,.1f} ha")
        p2.metric("Increased", f"{sm['increase_ha']:,.1f} ha")
        p3.metric("Moderate change", f"{sm['moderate_ha']:,.1f} ha" if mod_thr is not None else "off")
        p4.metric("Unchanged", f"{sm['unchanged_ha']:,.1f} ha")
        p5.metric("Unavailable", f"{sm['not_comparable_ha']:,.1f} ha", f"{sm['not_comparable_pct_of_roi']:.1f}% of ROI", delta_color="off")
        st.markdown(f"**Key findings ({b_label} → {a_label})**")
        extra = []
        ok_periods = [p for p in tl["periods"] if "error" not in p]
        if ok_periods:
            top_p = max(ok_periods, key=lambda p: p["decrease_ha"] + p["increase_ha"])
            extra.append(f"Across all {tl['n_periods']} consecutive periods, the largest change happened between {top_p['from']} and "
                         f"{top_p['to']} ({top_p['decrease_ha']:.1f} ha decrease, {top_p['increase_ha']:.1f} ha increase).")
        extra.append(f"{tl['summary']['ever_changed_ha']:.1f} ha changed strongly in at least one period, {tl['summary']['changed_repeatedly_ha']:.1f} ha "
                     f"in two or more periods; {tl['summary']['never_comparable_ha']:.1f} ha was never cloud-free in two consecutive dates.")
        if len(polys):
            big = max(polys, key=lambda p: p["area_ha"])
            extra.append(f"The largest single changed patch ({big['id']}, {CLASS_NAMES[big['class']].lower()}) covers {big['area_ha']:.2f} ha "
                         f"around {big['lat']:.5f}, {big['lon']:.5f}" + (f" in the {big['sector']} region." if big.get("sector") else "."))
        st.markdown("\n".join(f"- {f}" for f in cmp["findings"] + extra))
        i1, i2, i3 = st.columns(3)
        i1.image(sb["rgb"], caption=f"A · {b_label} (true colour)", clamp=True)
        i2.image(sa["rgb"], caption=f"B · {a_label} (true colour)", clamp=True)
        comp = sa["rgb"][..., :3].astype(float)
        alpha = cls_img[..., 3:4] / 255.0
        i3.image((comp * (1 - alpha) + cls_img[..., :3] * alpha).astype(np.uint8), caption="Change classes on B", clamp=True)
        st.markdown(legend_html, unsafe_allow_html=True)
        ts = pd.DataFrame(run["time_series"])
        if not ts.empty:
            med_cols = [c for c in ts.columns if c.endswith("_median")]
            long = ts.melt(id_vars=["date", "roi_clear_pct"], value_vars=med_cols, var_name="index", value_name="median")
            long["index"] = long["index"].str.replace("_median", "").str.upper()
            line = alt.Chart(long).mark_line(point=True).encode(
                x=alt.X("date:T", title="Acquisition date"), y=alt.Y("median:Q", title="Median over clear ROI pixels"),
                color="index:N", tooltip=["date:T", "index", "median", "roi_clear_pct"]).properties(height=240, title="Index time series (all processed dates)")
            _wide(st.altair_chart, line)
        st.caption("Changes are spectral-index differences above a threshold. They show where and how much the index changed, "
                   "not why; season, residual cloud or mis-registration can also cause them. See Data & methodology.")

    # ================================================================== 2. Interactive map
    with sec[1]:
        def _step(delta: int) -> None:
            cur = st.session_state.get("tl_date", labels[-1])
            i = labels.index(cur) if cur in labels else len(labels) - 1
            st.session_state["tl_date"] = labels[max(0, min(len(labels) - 1, i + delta))]

        n1, n2, n3 = st.columns([0.6, 6, 0.6])
        n1.button("◀ Prev", on_click=_step, args=(-1,), key="tl_prev", use_container_width=True)
        sel = n2.select_slider("Observation date", options=labels, value=labels[-1], key="tl_date")
        n3.button("Next ▶", on_click=_step, args=(1,), key="tl_next", use_container_width=True)
        k = labels.index(sel)
        scene_k = seq[k][1]
        m1, m2, m3, m4 = st.columns([1.2, 1.4, 1, 1])
        layer = m1.radio("Imagery", ["True colour", "False colour (NIR-R-G)", f"{cl} map", "None (basemap only)"], key="tl_layer")
        change_ref = m2.radio("Change overlay", ["Since previous date", f"Since period A ({b_label})", "None"], key="tl_change")
        bounds_on = m3.checkbox("Change boundaries", value=False, key="tl_bounds")
        basemap = m3.radio("Basemap", ["OpenStreetMap", "Esri imagery"], key="tl_basemap")
        names_on = m4.checkbox("Look up place names (OSM)", value=True, key="tl_names",
                               help="One request to OpenStreetMap Nominatim per click; coordinates are always shown.")
        ref_label = labels[k - 1] if change_ref.startswith("Since previous") and k > 0 else (b_label if change_ref.startswith("Since period") else None)
        tl_cmp = None
        tl_polys: list[dict] = []
        if ref_label and ref_label != sel and ref_label < sel:
            sr = scenes[usable[labels.index(ref_label)].item_id]
            try:
                tl_cmp = _cache("tlcmp", (rid, ref_label, sel, cmp_index, thr, mod_thr, sgrid),
                                lambda: compare_two(sr, scene_k, grid, index=cmp_index, threshold=thr, before_label=ref_label, after_label=sel,
                                                    sector_grid=sgrid, moderate_threshold=mod_thr))
                if bounds_on:
                    tl_polys = _cache("tlbnd", (rid, ref_label, sel, cmp_index, thr, mod_thr, min_patch),
                                      lambda: change_boundaries(tl_cmp["masks"], grid, signed_delta=tl_cmp["signed_delta"], min_pixels=min_patch,
                                                                sectors=tl_cmp["sectors"]))
            except RuntimeError as exc:
                st.warning(f"No change overlay: {exc}")
        elif change_ref != "None":
            st.caption("No change overlay for this date (the reference date must be earlier than the selected date).")
        left, right = st.columns([1.65, 1])
        with left:
            mt = _map(center, roi_geometry, "OpenStreetMap" if basemap == "OpenStreetMap" else "Esri")
            if not layer.startswith("None"):
                img, valid = _scene_image(scene_k, layer, cmp_index)
                ov, bnds = overlay_for_folium(img, grid, valid)
                folium.raster_layers.ImageOverlay(ov, bounds=bnds, name=f"{sel} · {layer}", opacity=1.0).add_to(mt)
            if tl_cmp:
                ov2, b2 = overlay_for_folium(class_rgba(tl_cmp["masks"], palette=palette, show_unchanged=show_unchanged), grid)
                folium.raster_layers.ImageOverlay(ov2, bounds=b2, name=f"Change {ref_label} → {sel}", opacity=1.0).add_to(mt)
            if tl_polys:
                _boundary_layer(tl_polys, pal).add_to(mt)
            pt = st.session_state.get("inspect_pt")
            if pt:
                folium.CircleMarker([pt[0], pt[1]], radius=7, color="#000", weight=2, fill=True, fill_color="#fff", fill_opacity=0.6,
                                    tooltip="Inspected point").add_to(mt)
            _roi_layer(mt, roi_geometry)
            _fit(mt, roi_geometry)
            folium.LayerControl(collapsed=True).add_to(mt)
            out = st_folium(mt, height=500, use_container_width=True, key=f"imap_{rid}", returned_objects=["last_clicked"])
            clicked = (out or {}).get("last_clicked")
            if clicked and (clicked.get("lat"), clicked.get("lng")) != st.session_state.get("_last_click_seen"):
                st.session_state["_last_click_seen"] = (clicked.get("lat"), clicked.get("lng"))
                st.session_state["inspect_pt"] = (float(clicked["lat"]), float(clicked["lng"]))
                st.rerun()
            leg = []
            if layer.endswith("map"):
                leg.append(index_legend_html(cmp_index, cl))
            if tl_cmp:
                leg.append(_legend_classes(pal, tl_cmp["summary"], show_unchanged, cl))
            if leg:
                st.markdown("<br>".join(leg), unsafe_allow_html=True)
            st.caption(f"{sel} · {usable[k].platform} · scene cloud {usable[k].cloud_cover_pct}% · ROI clear {100 * scene_k['clear_fraction']:.1f}%"
                       + (f" · change vs {ref_label}: {tl_cmp['summary']['decrease_ha']:.1f} ha decrease, {tl_cmp['summary']['increase_ha']:.1f} ha increase"
                          if tl_cmp else "") + ". Click anywhere on the map to inspect that location.")
        with right:
            st.markdown("**Location inspector**")
            with st.expander("Enter coordinates instead of clicking", expanded=False):
                cc1, cc2 = st.columns(2)
                lat_in = cc1.number_input("Latitude", value=float(center[0]), format="%.6f", key="insp_lat")
                lon_in = cc2.number_input("Longitude", value=float(center[1]), format="%.6f", key="insp_lon")
                if st.button("Inspect", key="insp_go"):
                    st.session_state["inspect_pt"] = (float(lat_in), float(lon_in))
            pt = st.session_state.get("inspect_pt")
            if not pt:
                st.info("Click a point on the map (or enter coordinates) to see its values on every date and how it changed.")
            else:
                insp_before = ref_label if tl_cmp else b_label
                insp_after = sel if tl_cmp else a_label
                info = inspect_point(pt[0], pt[1], seq, grid, index=cmp_index, threshold=thr, moderate_threshold=mod_thr,
                                     before_label=insp_before, after_label=insp_after, sectors=cmp["sectors"])
                place = None
                if names_on:
                    from .place_names import reverse_geocode

                    place = reverse_geocode(pt[0], pt[1])
                st.markdown(f"**{(place or {}).get('locality') or 'Location'}**" + (f"  \n<small>{place['display_name']}</small>" if place else ""),
                            unsafe_allow_html=True)
                st.markdown(f"Lat {info['lat']:.6f}, Lon {info['lon']:.6f}" + (f" · grid cell row {info['row']}, col {info['col']} "
                                                                             f"({info['cell_m']:g} m, {info['crs']})" if "row" in info else ""))
                if info["status"] != "ok":
                    st.warning(info["message"])
                else:
                    klass = info["classification"]
                    st.markdown(f"Period **{info['before']} → {info['after']}** · "
                                f"<span style='background:{pal[klass]};color:{'#000' if klass in ('moderate', 'unchanged') else '#fff'};"
                                f"padding:2px 8px;border-radius:8px'>{CLASS_NAMES[klass]}</span>"
                                + (f" · region {info['sector']}" if info.get("sector") else ""), unsafe_allow_html=True)
                    if info.get("reason"):
                        st.caption("Unavailable because the pixel was " + info["reason"] + ".")
                    cdf = pd.DataFrame(info["changes"]).drop(columns=["index"]).rename(columns={
                        "label": "Index", "before": info["before"], "after": info["after"], "abs_change": "Change", "pct_change": "% change",
                        "class": "Class"})
                    _wide(st.dataframe, cdf, hide_index=True)
                    st.caption("% change is blank when the earlier value is near zero (|value| < 0.05) or unavailable.")
                    sdf = pd.DataFrame(info["series"])
                    if cmp_index in sdf:
                        ch = alt.Chart(sdf.dropna(subset=[cmp_index])).mark_line(point=True).encode(
                            x=alt.X("date:T", title=None), y=alt.Y(f"{cmp_index}:Q", title=cl), tooltip=["date", cmp_index]).properties(
                            height=170, title=f"{cl} at this pixel ({info['available_dates']}/{len(sdf)} dates cloud-free)")
                        _wide(st.altair_chart, ch)
                    if place:
                        st.caption(place["attribution"])
                if st.button("Clear point", key="insp_clear"):
                    st.session_state.pop("inspect_pt", None)
                    st.rerun()
        with st.expander("▶ Playback: animate the observation sequence", expanded=False):
            pc1, pc2, pc3 = st.columns(3)
            speed = pc1.select_slider("Seconds per frame", [0.4, 0.7, 1.0, 1.5, 2.0], value=1.0, key="play_speed")
            play_layer = pc2.radio("Frames", ["True colour", "False colour (NIR-R-G)"], key="play_layer")
            play_change = pc3.checkbox("Overlay change since previous frame", value=True, key="play_change")
            if st.button("Build animation", key="play_build"):
                frames, overlays = [], []
                for i, (lbl, sc) in enumerate(seq):
                    img = sc["rgb"] if play_layer == "True colour" else (sc.get("false_color") if sc.get("false_color") is not None else sc["rgb"])
                    frames.append((lbl, img))
                    ov_i = None
                    if play_change and i > 0:
                        try:
                            ci = compare_two(seq[i - 1][1], sc, grid, index=cmp_index, threshold=thr, moderate_threshold=mod_thr)
                            ov_i = class_rgba(ci["masks"], palette=palette)
                        except RuntimeError:
                            ov_i = None
                    overlays.append(ov_i)
                st.session_state["play_gif"] = animation_gif(frames, inside=seq[0][1]["inside"], duration_ms=int(speed * 1000), overlays=overlays)
            if st.session_state.get("play_gif"):
                st.image(st.session_state["play_gif"], caption="Real processed frames in date order (pixels outside the ROI dimmed)")
                st.download_button("Download animation (GIF)", st.session_state["play_gif"], file_name=f"terramind_timeline_{rid}.gif", mime="image/gif")

    # ================================================================== 3. Temporal comparison
    with sec[2]:
        v1, v2, v3 = st.columns([2.2, 1.3, 1])
        view = v1.radio("View", ["Side-by-side (synced)", "Swipe slider", "Difference map", "Change intensity heatmap", "Classified change + boundaries"],
                        horizontal=True, key="cmp_view")
        layer_c = v2.radio("Imagery", ["True colour", "False colour (NIR-R-G)", f"{cl} map"], horizontal=False, key="cmp_layer")
        bnd_c = v3.checkbox("Boundaries", value=False, key="cmp_bounds")
        vmax = round(max(0.3, thr * 2.5), 2)
        if view.startswith("Side"):
            from folium.plugins import DualMap

            dm = DualMap(location=list(center), zoom_start=_zoom_for(roi_geometry, 450), tiles=None)
            for mm in (dm.m1, dm.m2):
                folium.TileLayer("OpenStreetMap", name="OpenStreetMap").add_to(mm)
            for mm, sc_, lab in ((dm.m1, sb, b_label), (dm.m2, sa, a_label)):
                img, valid = _scene_image(sc_, layer_c, cmp_index)
                ov_, bb_ = overlay_for_folium(img, grid, valid)
                folium.raster_layers.ImageOverlay(ov_, bounds=bb_, name=f"{lab} · {layer_c}").add_to(mm)
            ovc, bbc = overlay_for_folium(cls_img, grid)
            folium.raster_layers.ImageOverlay(ovc, bounds=bbc, name="Change classes", show=True).add_to(dm.m2)
            folium.raster_layers.ImageOverlay(ovc, bounds=bbc, name="Change classes", show=False).add_to(dm.m1)
            if bnd_c and polys:
                _boundary_layer(polys, pal).add_to(dm.m2)
                _boundary_layer(polys, pal).add_to(dm.m1)
            for mm in (dm.m1, dm.m2):
                _roi_layer(mm, roi_geometry)
            _fit(dm, roi_geometry)
            folium.LayerControl(collapsed=True).add_to(dm)
            st.caption(f"Left: A · {b_label} · Right: B · {a_label} with change classes. Zoom and pan are synchronised.")
            components.html(dm.get_root().render(), height=500)
        elif view.startswith("Swipe"):
            ms = _map(center, roi_geometry)
            img_b, val_b = _scene_image(sb, layer_c, cmp_index)
            img_a, val_a = _scene_image(sa, layer_c, cmp_index)
            ovb, bbb = overlay_for_folium(img_b, grid, val_b)
            ova, bba = overlay_for_folium(img_a, grid, val_a)
            lb = folium.raster_layers.ImageOverlay(ovb, bounds=bbb, name=f"A · {b_label}")
            la = folium.raster_layers.ImageOverlay(ova, bounds=bba, name=f"B · {a_label}")
            lb.add_to(ms)
            la.add_to(ms)
            if bnd_c and polys:
                _boundary_layer(polys, pal).add_to(ms)
            _roi_layer(ms, roi_geometry)
            _fit(ms, roi_geometry)
            _swipe_html(ms, lb, la, f"A {b_label}", f"B {a_label}")
            st.caption("Drag the slider across the map: left of the line shows A, right shows B. Zoom and pan as usual.")
            components.html(ms.get_root().render(), height=520)
        else:
            md = _map(center, roi_geometry, "Esri")
            img, valid = _scene_image(sa, layer_c, cmp_index)
            ovi, bbi = overlay_for_folium(img, grid, valid)
            folium.raster_layers.ImageOverlay(ovi, bounds=bbi, name=f"B · {a_label} · {layer_c}", show=False).add_to(md)
            if view.startswith("Difference"):
                rgba = difference_rgba(cmp["signed_delta"], cmp["masks"]["valid"], vmax=vmax, inside=cmp["masks"]["inside"])
                lg = ramp_legend_html(DIFFERENCE_STOPS, f"−{vmax:g}", f"+{vmax:g}", f"Δ{cl} ({a_label} − {b_label})")
            elif view.startswith("Change intensity"):
                rgba = intensity_rgba(cmp["signed_delta"], cmp["masks"]["valid"], vmax=vmax, min_abs=mod_thr or 0.0)
                lg = ramp_legend_html(INTENSITY_STOPS, f"{mod_thr or 0:g}", f"≥{vmax:g}", f"|Δ{cl}| magnitude")
            else:
                rgba = cls_img
                lg = legend_html
            ovd, bbd = overlay_for_folium(rgba, grid)
            folium.raster_layers.ImageOverlay(ovd, bounds=bbd, name=view).add_to(md)
            if bnd_c and polys:
                _boundary_layer(polys, pal).add_to(md)
            _roi_layer(md, roi_geometry, "#ffffff")
            _fit(md, roi_geometry)
            folium.LayerControl(collapsed=True).add_to(md)
            st_folium(md, height=500, use_container_width=True, key=f"cmpmap_{rid}_{view}", returned_objects=[])
            st.markdown(lg, unsafe_allow_html=True)

        st.markdown("#### Timeline of observations")
        trows = observation_timeline(run["found"], run["chosen"], usable, run["loaded"]["log"])
        tdf = pd.DataFrame(trows)
        if not tdf.empty:
            colors = alt.Scale(domain=["processed", "excluded", "not selected", "no observation in quarter"],
                               range=["#1f6f8b", "#e08214", "#bdbdbd", "#d7191c"])
            tchart = alt.Chart(tdf).mark_point(filled=True, size=90).encode(
                x=alt.X("date:T", title=None), y=alt.Y("status:N", title=None, sort=["processed", "excluded", "not selected", "no observation in quarter"]),
                color=alt.Color("status:N", scale=colors, legend=None),
                shape=alt.Shape("status:N", scale=alt.Scale(domain=["processed", "excluded", "not selected", "no observation in quarter"],
                                                           range=["circle", "triangle", "circle", "cross"]), legend=None),
                tooltip=["date", "status", "platform", "cloud_cover_pct", "note"]).properties(height=170)
            _wide(st.altair_chart, tchart)
            gaps = run["found"].get("gaps_quarter") or []
            st.caption(f"{sum(tdf['status'] == 'processed')} processed, {sum(tdf['status'] == 'excluded')} excluded (too cloudy or failed), "
                       f"{sum(tdf['status'] == 'not selected')} catalogued but not selected by the sampling strategy"
                       + (f"; quarters with no observation at all: {', '.join(gaps)}" if gaps else "; no empty quarters") + ".")
        st.markdown("#### Compare several periods")
        default_multi = labels if len(labels) <= 4 else [labels[0], labels[len(labels) // 2], labels[-1]]
        multi = st.multiselect("Choose two or more dates (shown in chronological order)", labels, default=default_multi, key="cmp_multi")
        multi = sorted(multi)
        if len(multi) >= 2:
            mlayer = st.radio("Show", ["True colour", f"{cl} map", "Change since previous selected date"], horizontal=True, key="cmp_multi_layer")
            cols = st.columns(min(len(multi), 4))
            rows = []
            for j, lbl in enumerate(multi):
                scj = scenes[usable[labels.index(lbl)].item_id]
                cj = None
                if j > 0:
                    try:
                        cj = compare_two(scenes[usable[labels.index(multi[j - 1])].item_id], scj, grid, index=cmp_index, threshold=thr,
                                         before_label=multi[j - 1], after_label=lbl, moderate_threshold=mod_thr)
                        rows.append({"from": multi[j - 1], "to": lbl, "decrease ha": cj["summary"]["decrease_ha"], "increase ha": cj["summary"]["increase_ha"],
                                     "moderate ha": cj["summary"]["moderate_ha"], "changed % of comparable": cj["summary"]["changed_pct"],
                                     "comparable % of ROI": cj["summary"]["comparable_pct_of_roi"],
                                     f"median {cl} change": cj["summary"]["median_change"]})
                    except RuntimeError as exc:
                        rows.append({"from": multi[j - 1], "to": lbl, "note": str(exc)})
                if mlayer == "True colour":
                    pic = scj["rgb"]
                elif mlayer.endswith("map"):
                    pic = index_rgba(scj["indices"][cmp_index], scj["valid"], cmp_index)
                else:
                    if cj is None:
                        pic = scj["rgb"]
                    else:
                        ci = class_rgba(cj["masks"], palette=palette, show_unchanged=show_unchanged)
                        a_ = ci[..., 3:4] / 255.0
                        pic = (scj["rgb"][..., :3] * (1 - a_) + ci[..., :3] * a_).astype(np.uint8)
                cols[j % len(cols)].image(pic, caption=lbl + (" (first)" if j == 0 and mlayer.startswith("Change") else ""), clamp=True)
            if rows:
                _wide(st.dataframe, pd.DataFrame(rows), hide_index=True)
        else:
            st.info("Select at least two dates.")

        st.markdown("#### When did each place change?")
        mode = st.radio("Colour pixels by", ["Most recent change period", "First change period", "Number of periods with change"],
                        horizontal=True, key="tl_mode")
        rgba_t = count_rgba(tl["change_count"]) if mode.startswith("Number") else timeline_rgba(
            tl["last_change"] if mode.startswith("Most") else tl["first_change"], tl["n_periods"])
        mh = _map(center, roi_geometry, "Esri")
        ov3, b3 = overlay_for_folium(rgba_t, grid)
        folium.raster_layers.ImageOverlay(ov3, bounds=b3, name=mode).add_to(mh)
        _roi_layer(mh, roi_geometry, "#ffffff")
        _fit(mh, roi_geometry)
        folium.LayerControl(collapsed=True).add_to(mh)
        st_folium(mh, height=420, use_container_width=True, key=f"tl_hist_{rid}_{mode}", returned_objects=[])
        if mode.startswith("Number"):
            st.caption("Light yellow = changed in one period, dark red = changed in several periods (possible repeated disturbance, "
                       "seasonal effects or noise). Transparent = no strong change.")
        else:
            st.markdown(" ".join(f"<span style='color:rgb{c}'>■</span> {tl['labels'][i]} → {tl['labels'][i + 1]}"
                                 for i, c in enumerate(period_palette(tl["n_periods"]))), unsafe_allow_html=True)

    # ================================================================== 4. Change statistics
    with sec[3]:
        st.markdown(f"**Area statistics, {b_label} → {a_label}** (areas on the {grid.resolution_m:.1f} m analysis grid in {grid.crs}, an equal-scale "
                    "UTM projection; pixel area × count)")
        area_rows = [
            ("Total ROI", sm["roi_area_ha"], 100.0, None),
            ("Comparable (cloud-free in both)", sm["comparable_area_ha"], sm["comparable_pct_of_roi"], 100.0),
            ("Decreased (strong)", sm["decrease_ha"], None, None), ("Increased (strong)", sm["increase_ha"], None, None),
            ("Moderate change", sm["moderate_ha"] if mod_thr is not None else None, None, None),
            ("No significant change", sm["unchanged_ha"], None, None),
            ("Unavailable (masked in either date)", sm["not_comparable_ha"], sm["not_comparable_pct_of_roi"], None),
        ]
        roi_ha = sm["roi_area_ha"] or 1
        comp_ha = sm["comparable_area_ha"] or 1
        adf = pd.DataFrame([{"Category": n, "Area (ha)": v, "% of ROI": round(100 * v / roi_ha, 3) if v is not None else None,
                             "% of comparable": (round(100 * v / comp_ha, 3) if v is not None and not n.startswith(("Total", "Unavailable")) else None)}
                            for n, v, _, _ in area_rows if v is not None])
        g1, g2 = st.columns([1.2, 1])
        with g1:
            _wide(st.dataframe, adf, hide_index=True)
            st.caption(f"Percent affected = (decreased + increased) / comparable area = {sm['changed_pct']:.3f}%. "
                       f"Net change (increase − decrease) = {sm['net_change_ha']:+,.2f} ha.")
        cdf = pd.DataFrame(cmp["classes"])
        cdf["colour"] = cdf["class"].map(pal)
        with g2:
            donut = alt.Chart(cdf).mark_arc(innerRadius=55).encode(
                theta="area_ha:Q", color=alt.Color("label:N", scale=alt.Scale(domain=list(cdf["label"]), range=list(cdf["colour"])), title=None),
                tooltip=["label", "area_ha", "pct_of_roi"]).properties(height=250, title="Share of the ROI")
            _wide(st.altair_chart, donut)
        h1, h2 = st.columns(2)
        hdf = pd.DataFrame(cmp["histogram"])
        hdf = hdf[hdf["pixels"] > 0].copy()
        if not hdf.empty:
            mid = (hdf["delta_from"] + hdf["delta_to"]) / 2
            hdf["class"] = np.where(mid <= -thr, "decrease", np.where(mid >= thr, "increase",
                                    np.where((mod_thr is not None) & (mid.abs() >= (mod_thr or 9)), "moderate", "unchanged")))
            hist = alt.Chart(hdf).mark_bar().encode(
                x=alt.X("delta_from:Q", bin=alt.Bin(binned=True, step=0.05), title=f"Δ{cl} (B − A)"), x2="delta_to:Q",
                y=alt.Y("area_ha:Q", title="Area (ha)"),
                color=alt.Color("class:N", scale=alt.Scale(domain=["decrease", "moderate", "unchanged", "increase"],
                                                           range=[pal["decrease"], pal["moderate"], pal["unchanged"], pal["increase"]]), title=None),
                tooltip=["delta_from", "delta_to", "area_ha"]).properties(height=250, title="Distribution of index change (0.05 bins)")
            with h1:
                _wide(st.altair_chart, hist)
        pdf_ = pd.DataFrame([p for p in tl["periods"] if "error" not in p])
        with h2:
            if not pdf_.empty:
                pdf_["period"] = pdf_["from"] + " → " + pdf_["to"]
                long_ = pdf_.melt(id_vars=["period"], value_vars=["decrease_ha", "increase_ha"], var_name="direction", value_name="ha")
                long_["direction"] = long_["direction"].map({"decrease_ha": "decrease", "increase_ha": "increase"})
                bar = alt.Chart(long_).mark_bar().encode(
                    x=alt.X("period:N", sort=None, title=None), y=alt.Y("ha:Q", title="Area (ha)"),
                    color=alt.Color("direction:N", scale=alt.Scale(domain=["decrease", "increase"], range=[pal["decrease"], pal["increase"]]), title=None),
                    xOffset="direction:N", tooltip=["period", "direction", "ha"]).properties(height=250, title="Period-wise change (consecutive dates)")
                _wide(st.altair_chart, bar)
        if not pdf_.empty:
            st.markdown("**Period-wise statistics**")
            _wide(st.dataframe, pdf_[["period", "decrease_ha", "increase_ha", "changed_pct", "comparable_ha"]].rename(columns={
                "decrease_ha": "Decrease ha", "increase_ha": "Increase ha", "changed_pct": "Changed % of comparable", "comparable_ha": "Comparable ha"}),
                hide_index=True)
        if any("error" in p for p in tl["periods"]):
            st.caption("Periods without comparable pixels: " + ", ".join(f"{p['from']} → {p['to']}" for p in tl["periods"] if "error" in p))
        st.markdown(f"**Region-wise % change ({sgrid[0]} × {sgrid[1]} regions)**")
        if not ranked.empty:
            rl = ranked.melt(id_vars=["sector"], value_vars=["decrease_pct", "increase_pct"] + (["moderate_pct"] if mod_thr is not None else []),
                             var_name="kind", value_name="pct")
            rl["kind"] = rl["kind"].str.replace("_pct", "")
            rchart = alt.Chart(rl).mark_bar().encode(
                y=alt.Y("sector:N", sort=list(ranked["sector"]), title=None), x=alt.X("pct:Q", stack=True, title="% of the region's comparable area"),
                color=alt.Color("kind:N", scale=alt.Scale(domain=["decrease", "increase", "moderate"], range=[pal["decrease"], pal["increase"], pal["moderate"]]),
                                title=None), tooltip=["sector", "kind", "pct"]).properties(height=max(160, 18 * len(ranked)))
            _wide(st.altair_chart, rchart)
            hi_, lo_ = ranked.head(3), ranked.tail(3).iloc[::-1]
            r1, r2 = st.columns(2)
            r1.markdown("**Highest change**\n" + "\n".join(f"- {r.sector}: {r.changed_pct:.2f}% ({r.decrease_ha:.1f} ha ↓, {r.increase_ha:.1f} ha ↑)" for r in hi_.itertuples()))
            r2.markdown("**Most stable**\n" + "\n".join(f"- {r.sector}: {r.changed_pct:.2f}% (comparable {r.comparable_pct:.0f}%)" for r in lo_.itertuples()))
        if cmp["per_index"]:
            st.markdown("**All indices for this pair**")
            _wide(st.dataframe, pd.DataFrame(cmp["per_index"]).drop(columns=["key"]).rename(columns={
                "index": "Index", "median_before": f"Median {b_label}", "median_after": f"Median {a_label}", "median_change": "Median change",
                "pct_change_of_median": "% change of median", "pct_pixels_decrease": f"% pixels Δ ≤ −{thr:g}",
                "pct_pixels_increase": f"% pixels Δ ≥ +{thr:g}"}), hide_index=True)
        if polys:
            st.markdown(f"**Changed patches (boundaries ≥ {min_patch} pixels, largest first)**")
            _wide(st.dataframe, pd.DataFrame([{k_: p.get(k_) for k_ in ("id", "class", "area_ha", "mean_delta", "min_delta", "max_delta", "lat", "lon", "sector")}
                                              for p in polys[:50]]), hide_index=True, height=260)
        export = {k_: v_ for k_, v_ in cmp.items() if k_ not in ("masks", "signed_delta", "diverging")}
        e1, e2, e3, e4 = st.columns(4)
        e1.download_button("Statistics (JSON)", json.dumps(export, indent=2, default=str),
                           file_name=f"terramind_compare_{b_label}_{a_label}_{cmp_index}.json", mime="application/json")
        cls_code = np.zeros((grid.height, grid.width), dtype=np.uint8)
        cls_code[cmp["masks"]["unchanged"]] = 1
        cls_code[cmp["masks"]["decrease"]] = 2
        cls_code[cmp["masks"]["increase"]] = 3
        cls_code[cmp["masks"]["moderate"]] = 4
        e2.download_button("Classes (GeoTIFF)", geotiff_bytes(cls_code, grid, nodata=None),
                           file_name=f"terramind_classes_{b_label}_{a_label}_{cmp_index}.tif", mime="image/tiff",
                           help="0 unavailable/outside ROI, 1 unchanged, 2 decrease, 3 increase, 4 moderate")
        e3.download_button("Boundaries (GeoJSON)", json.dumps({"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": p["geometry"], "properties": {k_: v_ for k_, v_ in p.items() if k_ != "geometry"}} for p in polys]}),
            file_name=f"terramind_boundaries_{b_label}_{a_label}_{cmp_index}.geojson", mime="application/geo+json")
        e4.download_button("Regions (CSV)", sectors_df.to_csv(index=False), file_name=f"terramind_regions_{b_label}_{a_label}.csv", mime="text/csv")

    # ================================================================== 5. Regional analysis
    with sec[4]:
        metric = st.radio("Colour regions by", ["changed_pct", "decrease_pct", "increase_pct"] + (["moderate_pct"] if mod_thr is not None else []),
                          horizontal=True, key="reg_metric",
                          format_func=lambda x: {"changed_pct": "Strong change %", "decrease_pct": "Decrease %", "increase_pct": "Increase %",
                                                 "moderate_pct": "Moderate %"}[x])
        names = [s_["sector"] for s_ in cmp["sectors"] if s_["roi_area_ha"] > 0]
        cur = st.session_state.get("reg_sel")
        rmap = _map(center, roi_geometry, "Esri")
        vmax_r = max(1.0, float(sectors_df[metric].max() or 1))
        base_col = {"changed_pct": (255, 120, 0), "decrease_pct": tuple(CHANGE_PALETTES[palette]["decrease"]),
                    "increase_pct": tuple(CHANGE_PALETTES[palette]["increase"]), "moderate_pct": tuple(CHANGE_PALETTES[palette]["moderate"])}[metric]
        for s_ in cmp["sectors"]:
            if s_["roi_area_ha"] <= 0:
                continue
            t_ = min(1.0, (s_[metric] or 0) / vmax_r)
            fill = "#%02x%02x%02x" % tuple(int(255 + (c - 255) * t_) for c in base_col)
            folium.GeoJson(sector_polygon(grid, s_["window"]),
                           style_function=lambda _, c=fill, on=(s_["sector"] == cur): {"color": "#000" if on else "#333", "weight": 4 if on else 1,
                                                                                         "fillColor": c, "fillOpacity": 0.6},
                           tooltip=f"{s_['sector']}: {s_['changed_pct']:.2f}% changed · ↓ {s_['decrease_ha']:.1f} ha · ↑ {s_['increase_ha']:.1f} ha").add_to(rmap)
        _roi_layer(rmap, roi_geometry, "#ffffff")
        _fit(rmap, roi_geometry)
        rc1, rc2 = st.columns([1.2, 1])
        with rc1:
            rout = st_folium(rmap, height=430, use_container_width=True, key=f"regmap_{rid}_{sgrid}_{metric}", returned_objects=["last_clicked"])
            rclick = (rout or {}).get("last_clicked")
            if rclick and (rclick.get("lat"), rclick.get("lng")) != st.session_state.get("_reg_click_seen"):
                st.session_state["_reg_click_seen"] = (rclick.get("lat"), rclick.get("lng"))
                from .comparison import pixel_at

                rcx = pixel_at(grid, float(rclick["lat"]), float(rclick["lng"]))
                if rcx:
                    for s_ in cmp["sectors"]:
                        r0, r1_, c0, c1_ = s_["window"]
                        if r0 <= rcx[0] < r1_ and c0 <= rcx[1] < c1_ and s_["sector"] in names:
                            st.session_state["reg_sel"] = s_["sector"]
                            st.rerun()
            st.caption("Click a region on the map (or pick it from the list) for its details. Darker = more change.")
        with rc2:
            if st.session_state.get("reg_sel") not in names:
                st.session_state["reg_sel"] = ranked["sector"].iloc[0] if not ranked.empty else names[0]
            region = st.selectbox("Region", names, key="reg_sel")
            r = next(s_ for s_ in cmp["sectors"] if s_["sector"] == region)
            poly = sector_polygon(grid, r["window"])
            xs = [p_[0] for p_ in poly["coordinates"][0]]
            ys = [p_[1] for p_ in poly["coordinates"][0]]
            rank = list(ranked["sector"]).index(region) + 1 if region in list(ranked["sector"]) else None
            st.markdown(f"### {region}" + (f" · rank {rank} of {len(ranked)} by change" if rank else ""))
            st.caption(f"Bounds: {min(ys):.5f}–{max(ys):.5f} N, {min(xs):.5f}–{max(xs):.5f} E · ROI area in region {r['roi_area_ha']:.1f} ha · "
                       f"comparable {r['comparable_pct']:.0f}%")
            q1, q2, q3 = st.columns(3)
            q1.metric("Decrease", f"{r['decrease_ha']:.1f} ha", f"{r['decrease_pct']:.2f}%", delta_color="off")
            q2.metric("Increase", f"{r['increase_ha']:.1f} ha", f"{r['increase_pct']:.2f}%", delta_color="off")
            q3.metric("Moderate", f"{r['moderate_ha']:.1f} ha" if mod_thr is not None else "off", f"{r['moderate_pct']:.2f}%" if mod_thr is not None else None,
                      delta_color="off")
            mb, ma = r.get(f"{cmp_index}_median_before"), r.get(f"{cmp_index}_median_after")
            if mb is not None and ma is not None:
                st.markdown(f"Median {cl}: **{mb:.3f} → {ma:.3f}** ({ma - mb:+.3f}" + (f", {100 * (ma - mb) / abs(mb):+.1f}%" if abs(mb) >= 0.05 else "") + ")")
            sp = pd.DataFrame([x for x in tl["sector_periods"] if x["sector"] == region])
            if not sp.empty:
                sp["period"] = sp["from"] + " → " + sp["to"]
                lsp = sp.melt(id_vars=["period"], value_vars=["decrease_ha", "increase_ha"], var_name="direction", value_name="ha")
                lsp["direction"] = lsp["direction"].astype(str).str.replace("_ha", "")
                lsp["period"] = lsp["period"].astype(str)
                lsp["ha"] = lsp["ha"].astype(float)
                _wide(st.altair_chart, alt.Chart(lsp).mark_bar().encode(
                    x=alt.X("period:N", sort=list(dict.fromkeys(lsp["period"])), title=None, axis=alt.Axis(labelAngle=-30)),
                    y=alt.Y("sum(ha):Q", title="ha", stack=True),
                    color=alt.Color("direction:N", scale=alt.Scale(domain=["decrease", "increase"], range=[pal["decrease"], pal["increase"]]), title=None),
                    tooltip=["period", "direction", "ha"]).properties(height=200, title=f"{region}: change in each period"))
                _wide(st.dataframe, sp[["period", "decrease_ha", "increase_ha", "changed_pct", "comparable_pct"]].rename(columns={
                    "period": "Period", "decrease_ha": "Decrease ha", "increase_ha": "Increase ha", "changed_pct": "Changed %",
                    "comparable_pct": "Comparable %"}), hide_index=True)
            rp = [p for p in polys if p.get("sector") == region]
            if rp:
                st.caption(f"{len(rp)} changed patches in this region; largest: " + ", ".join(f"{p['id']} {p['area_ha']:.2f} ha ({p['class']})" for p in rp[:5]))
            else:
                st.caption("No changed patches above the minimum boundary size in this region.")
        st.markdown("**All regions**")
        _wide(st.dataframe, sectors_df.rename(columns={"sector": "Region", "roi_area_ha": "ROI ha", "comparable_pct": "Comparable %",
                                                        "decrease_ha": "Decrease ha", "increase_ha": "Increase ha", "changed_pct": "Changed %",
                                                        "decrease_pct": "Decrease %", "increase_pct": "Increase %", "moderate_ha": "Moderate ha",
                                                        "moderate_pct": "Moderate %", "unchanged_pct": "Unchanged %"}).drop(columns=["row", "col"]),
              hide_index=True, height=300)

    # ================================================================== 6. Data & methodology
    with sec[5]:
        from .stac_service import STAC_URL

        stac_url = STAC_URL
        if profile.provider == "copernicus-dataspace":
            from .copernicus_service import STAC_URL as CDSE_STAC

            stac_url = CDSE_STAC
        st.markdown("#### Data sources")
        _wide(st.dataframe, pd.DataFrame([
            {"Item": "Imagery", "Value": f"{profile.display_name} ({profile.collection})"},
            {"Item": "Provider / catalogue", "Value": f"{profile.provider} · {stac_url}"},
            {"Item": "Access / licence", "Value": f"{profile.access} · {profile.license or 'see provider terms'}"},
            {"Item": "Native resolution", "Value": f"{profile.native_resolution_m:g} m"},
            {"Item": "Cloud / quality mask", "Value": profile.mask_method},
            {"Item": "Basemaps", "Value": "OpenStreetMap tiles; Esri World Imagery (display only, not analysed)"},
            {"Item": "Place names", "Value": "OpenStreetMap Nominatim reverse geocoding (on click only, cached)"},
        ]), hide_index=True)
        st.markdown("#### Observations used")
        obs_df = pd.DataFrame([{**{k_: o.summary().get(k_) for k_ in ("date", "item_id", "platform", "cloud_cover_pct", "tile_id", "processing_baseline")},
                                "status": "processed" if o in usable else o.processing_status} for o in run["chosen"]])
        _wide(st.dataframe, obs_df, hide_index=True)
        st.markdown("#### Analysis parameters")
        params = {k_: v_ for k_, v_ in run["params"].items() if k_ != "geometry"}
        _wide(st.dataframe, pd.DataFrame([{"Parameter": k_, "Value": str(v_)} for k_, v_ in params.items()]
                                         + [{"Parameter": "analysis grid", "Value": f"{grid.width} × {grid.height} cells, {grid.resolution_m:.2f} m, {grid.crs}"},
                                            {"Parameter": "comparison shown", "Value": f"{b_label} → {a_label}, {cl}, strong |Δ| ≥ {thr:g}"
                                             + (f", moderate |Δ| ≥ {mod_thr:g}" if mod_thr is not None else "")}]), hide_index=True)
        st.markdown("#### Method")
        idx_lines = "\n".join(f"- **{d['label']}**: {d['description']}" for k_, d in INDEX_DEFINITIONS.items() if k_ in idx_opts)
        st.markdown(f"""
1. **Search.** STAC search of the catalogue for the ROI and date range with a scene-cloud limit; duplicates removed, observations sampled with the chosen strategy.
2. **Load.** For each date the needed bands are read from cloud-optimised files and warped to one common grid ({grid.crs}, {grid.resolution_m:.1f} m), so every
   date is pixel-aligned (same CRS and resolution). Reflectance uses the provider's scale and offset (Sentinel-2 baseline ≥ 04.00: −1000 DN offset).
3. **Mask.** Cloud, cloud shadow, snow and nodata pixels are removed with the {profile.mask_method} quality layer. Dates with too few clear ROI pixels are excluded.
4. **Indices.**
{idx_lines}
5. **Change.** Δ = index(B) − index(A) per pixel, only where both dates are clear. Strong decrease: Δ ≤ −{thr:g}; strong increase: Δ ≥ +{thr:g}"""
                    + (f"; moderate: {mod_thr:g} ≤ |Δ| < {thr:g}" if mod_thr is not None else "") + f""";
   otherwise no significant change. Pixels masked in either date are **unavailable**, never counted as unchanged.
6. **Areas and percentages.** Area = pixel count × {grid.pixel_area_m2:.1f} m² on the UTM grid. "% of comparable" divides by the area clear in both dates;
   "% of ROI" divides by the whole ROI. Percent change of an index value is not reported when the earlier value is near zero.
7. **Regions and boundaries.** The ROI's bounding grid is split into {sgrid[0]} × {sgrid[1]} regions. Change boundaries are the outlines of connected
   changed pixels (8-connected, patches under {min_patch} pixels removed for drawing; they still count in the statistics).
""")
        st.markdown("#### Limitations and uncertainty")
        st.markdown(f"""
- Index change is evidence of a surface change, not proof of a land-use transition or its cause. Season (phenology), irrigation, residual cloud or haze,
  illumination and small mis-registration can produce change. Prefer same-season dates.
- Thresholds are user settings, not calibrated against field data; there is no accuracy figure for these maps.
- {sm['not_comparable_pct_of_roi']:.1f}% of the ROI is unavailable for the selected pair; results describe only the comparable part.
- Analysis cell: {grid.resolution_m:.1f} m. Objects smaller than a few cells cannot be resolved.
- Missing periods: {', '.join(run['found'].get('gaps_quarter') or []) or 'none at quarter level'}.
""")
        with st.expander("Processing log (per observation)"):
            _wide(st.dataframe, pd.DataFrame(run["loaded"]["log"]), hide_index=True)

    # ================================================================== 7. Pair details (unchanged view from v0.3.2)
    with sec[6]:
        _pair_details(run, center, roi_geometry)


def _pair_details(run: dict, center, roi_geometry) -> None:
    grid = run["grid"]
    pairs = run["pairs"]
    prows = [{"pair": i, "before": p["before"]["date"], "after": p["after"]["date"], "changed %": p.get("changed_pct"),
              "loss ha": p.get("loss_area_ha"), "gain ha": p.get("gain_area_ha"), "season gap (days)": p.get("season_gap_days"),
              "detections": len(p.get("detections", [])), "error": p.get("error", "")} for i, p in enumerate(pairs)]
    _wide(st.dataframe, pd.DataFrame(prows), hide_index=True)
    ok_pairs = [i for i, p in enumerate(pairs) if "arrays" in p]
    if not ok_pairs:
        return
    sel = st.selectbox("Inspect comparison", ok_pairs, format_func=lambda i: f"{pairs[i]['before']['date']} → {pairs[i]['after']['date']}")
    p = pairs[sel]
    arr = p["arrays"]
    if p.get("season_gap_days", 0) > 60:
        st.warning(f"These observations are {p['season_gap_days']} days apart in the seasonal cycle; part of the signal may be phenology. "
                   "Consider a same-season month filter.")
    view = st.radio("Image rendering", ["True colour", "False colour (NIR-R-G)"], horizontal=True, key="pair_view")
    bk, ak = ("before_rgb", "after_rgb") if view == "True colour" else ("before_false", "after_false")
    i1, i2, i3 = st.columns(3)
    i1.image(arr[bk], caption=f"Before · {p['before']['date']} · {p['before']['platform']}", clamp=True)
    i2.image(arr[ak], caption=f"After · {p['after']['date']} · {p['after']['platform']}", clamp=True)
    i3.image(arr["diverging"], caption=f"Δ{p['index'].upper()} (red = decrease, teal = increase, grey = masked)")
    m = _map(center, roi_geometry)
    for label, img, show in ((f"Before {p['before']['date']}", arr[bk], False), (f"After {p['after']['date']}", arr[ak], True)):
        ov, bounds = overlay_for_folium(img, grid)
        folium.raster_layers.ImageOverlay(ov, bounds=bounds, name=label, show=show, opacity=1.0).add_to(m)
    ov, bounds = overlay_for_folium(mask_to_rgba(arr["changed_mask"], (230, 30, 30), 160), grid)
    folium.raster_layers.ImageOverlay(ov, bounds=bounds, name="Changed pixels", show=True).add_to(m)
    fg = folium.FeatureGroup(name="Detections (polygons)")
    for d in p["detections"]:
        c = CATEGORY_COLORS.get(d["change_category"], "#333")
        folium.GeoJson(d["geometry"], style_function=lambda _, c=c: {"color": c, "weight": 2, "fillOpacity": 0},
                       tooltip=f"{d['detection_id']} · {d['category_label']} · {d['area_ha']} ha · score {d['evidence_score']}").add_to(fg)
    fg.add_to(m)
    _roi_layer(m, roi_geometry)
    _fit(m, roi_geometry)
    folium.LayerControl(collapsed=False).add_to(m)
    st_folium(m, height=460, use_container_width=True, key=f"pair_map_{sel}", returned_objects=[])
    if p["detections"]:
        ddf = pd.DataFrame([{k: d[k] for k in ("detection_id", "category_label", "area_ha", "n_pixels", "mean_delta", "evidence_score")}
                            | {"flags": ", ".join(d["uncertainty_flags"])} for d in p["detections"]])
        _wide(st.dataframe, ddf, hide_index=True)
    d1, d2 = st.columns(2)
    d1.download_button("Changed-pixel mask (GeoTIFF)", geotiff_bytes(arr["changed_mask"].astype(np.uint8), grid, nodata=None),
                       file_name=f"terramind_change_{p['before']['date']}_{p['after']['date']}.tif", mime="image/tiff")
    d2.download_button("Detections (GeoJSON)", json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": d["geometry"], "properties": {k: v for k, v in d.items() if k != "geometry"}} for d in p["detections"]]}, default=str),
        file_name="terramind_detections.geojson", mime="application/geo+json")


__all__ = ["render_results", "SECTION_LABELS"]
