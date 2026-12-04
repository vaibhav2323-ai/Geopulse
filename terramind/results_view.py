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
                         observation_timeline, palette_hex, period_palette, sector_polygon, timeline_rgba)
from .comparison import key_insights
from .legends import (INDEX_COLORS, TIPS, change_legend_html, index_help, index_scale_legend_html, series_legend_html)
from .legends import ramp_legend_html as ramp_table_html
from .sensors import INDEX_DEFINITIONS
from .visualization import INDEX_DISPLAY, geotiff_bytes, index_rgba, mask_to_rgba, overlay_for_folium

ESRI_TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
ESRI_ATTR = "Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community"
CATEGORY_COLORS = {
    "vegetation_loss_signal": "#b2182b", "vegetation_gain_signal": "#1b7837",
    "water_increase_signal": "#2166ac", "water_decrease_signal": "#8c510a",
    "builtup_or_bare_increase_signal": "#e08214", "builtup_or_bare_decrease_signal": "#7b3294",
}
SECTION_LABELS = ["📊 Overview", "🗺️ Map", "🔀 Compare Dates", "📈 Statistics", "🧭 Area-wise Insights",
                  "📚 Data Sources & Methods", "📋 Image Pairs"]
CLASS_NAMES = {"decrease": "Decreased", "increase": "Increased", "moderate": "Moderate change", "unchanged": "Stable",
               "not_comparable": "No data (cloud / shadow / missing)"}
LAYER_NATURAL, LAYER_FALSE = "Natural colour", "False colour (vegetation red)"


def _open(tab) -> bool:
    """True when this tab is the selected one (lazy rendering); always True on Streamlit versions without tab state."""
    return getattr(tab, "open", None) is not False


def _overlay(arr, grid, valid=None):
    """overlay_for_folium with a per-session cache keyed by the image content, so identical layers are not re-warped
    on every rerun (switching sections, dates or views)."""
    import hashlib

    h = hashlib.blake2b(digest_size=16)
    h.update(np.ascontiguousarray(arr).tobytes())
    h.update(str(arr.shape).encode())
    if valid is not None:
        h.update(np.packbits(np.ascontiguousarray(valid)).tobytes())
    h.update(f"{grid.crs}|{tuple(grid.transform)[:6]}|{grid.width}x{grid.height}".encode())
    key = h.hexdigest()
    store = st.session_state.setdefault("_rv_overlay", {})
    if key not in store:
        if len(store) >= 40:
            store.pop(next(iter(store)))
        store[key] = overlay_for_folium(arr, grid, valid)
    return store[key]


def _map_label(m, text: str, color: str = "#0b3d62", position: str = "topright") -> None:
    """Fixed label on a Leaflet map (e.g. EARLIER / LATER) so each map says which date it shows."""
    from branca.element import MacroElement
    from jinja2 import Template

    class Label(MacroElement):
        _template = Template("""
        {% macro script(this, kwargs) %}
        (function(){
          var c = L.control({position: '{{ this.position }}'});
          c.onAdd = function(){ var d = L.DomUtil.create('div');
            d.style.cssText = 'background:{{ this.color }};color:#fff;padding:3px 8px;border-radius:4px;font:600 12px sans-serif;box-shadow:0 1px 3px #0006';
            d.innerHTML = {{ this.text|tojson }}; return d; };
          c.addTo({{ this.map_name }});
        })();
        {% endmacro %}
        """)

        def __init__(self):
            super().__init__()
            self._name = "MapLabel"
            self.map_name = m.get_name()
            self.text, self.color, self.position = text, color, position

    m.add_child(Label())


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
          var done = false, touched = false, lastW = 0, lastH = 0;
          var c0 = map.getContainer();
          ['mousedown', 'wheel', 'touchstart', 'keydown'].forEach(function(ev){
            c0.addEventListener(ev, function(){ touched = true; }, {passive: true});
          });
          function check(){
            var c = map.getContainer();
            var w = c.offsetWidth, h = c.offsetHeight;
            if (w > 0 && h > 0) {
              map.invalidateSize();
              // fit once visible, and again whenever the size settles (side-by-side halves are laid out late),
              // until the user moves the map
              if (!done || (!touched && (w !== lastW || h !== lastH))) { map.fitBounds(b); done = true; }
              lastW = w; lastH = h;
            }
          }
          if (window.ResizeObserver) { new ResizeObserver(check).observe(map.getContainer()); }
          var n = 0; var t = setInterval(function(){ check(); if (touched || ++n > 12) clearInterval(t); }, 500);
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
        return img, scene["inside"]  # NIR shown as red: vegetation appears red
    if layer.endswith("map"):
        return index_rgba(scene["indices"][index], scene["valid"], index), None
    return scene["rgb"], scene["inside"]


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
        st.warning("At least two usable images are needed for the detailed results.")
        return

    # ------------------------------------------------------------------ shared comparison settings
    with st.container(border=True):
        st.markdown("<div class='tm-sec'>Compare settings <span class='tm-dim'>· apply to every section below</span></div>", unsafe_allow_html=True)
        c1, c2, c3, c4, c5 = st.columns([1, 1, 1, 1, 1])
        b_label = c1.selectbox("Earlier date (A)", labels[:-1], index=0, key="cmp_before", help="Image capture date of the earlier image.")
        a_opts = [x for x in labels if x > b_label]
        a_label = c2.selectbox("Later date (B)", a_opts, index=len(a_opts) - 1, key="cmp_after", help="Image capture date of the later image.")
        idx_opts = [i for i in profile.supported_indices if i in seq[0][1]["indices"]]
        cmp_index = c3.selectbox("Index", idx_opts, index=idx_opts.index(run_index) if run_index in idx_opts else 0,
                                 format_func=lambda i: INDEX_DEFINITIONS[i]["label"], key="cmp_index",
                                 help=" · ".join(f"{INDEX_DEFINITIONS[i]['label']}: {index_help(i)}" for i in idx_opts))
        thr = float(c4.slider("Significant change level", 0.05, 0.6, run_thr, 0.01, key="cmp_thr", help=TIPS["threshold"]))
        mod_default = round(max(0.02, min(thr / 2, thr - 0.01)), 2)
        mod_on = c5.toggle("Show moderate change", value=True, key="cmp_mod_on", help=TIPS["moderate"])
        mod_thr = None
        if mod_on:
            mod_thr = float(c5.slider("Moderate change level", 0.01, max(0.02, round(thr - 0.01, 2)), min(mod_default, round(thr - 0.01, 2)), 0.01,
                                      key="cmp_mod", help=TIPS["moderate_threshold"]))
            if mod_thr >= thr:
                mod_thr = None
        d1, d2, d3, d4 = st.columns([1.6, 1, 1, 1])
        palette = d1.selectbox("Colour scheme", list(CHANGE_PALETTES), index=list(CHANGE_PALETTES).index(DEFAULT_PALETTE), key="cmp_palette",
                               help="Colours of the change map. Every legend follows this choice.")
        sector_choice = d2.radio("Area grid", ["3 × 3", "5 × 5"], horizontal=True, key="cmp_grid",
                                 help="Split the selected area into equal parts for the area-wise statistics.")
        show_unchanged = d3.checkbox("Colour stable areas", value=False, key="cmp_show_unchanged", help=TIPS["stable"])
        min_patch = int(d4.number_input("Smallest outline (pixels)", 1, 500, max(4, int(run["params"].get("min_pixels", 6))), key="cmp_min_px",
                                        help="Changed patches smaller than this are not outlined (they still count in the statistics)."))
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
    legend_html = change_legend_html(pal, index=cmp_index, threshold=thr, moderate_threshold=mod_thr, show_unchanged=show_unchanged,
                                     summary=sm, period=f"{b_label} → {a_label}")
    insights = key_insights(cmp, polys, tl)
    sectors_df = pd.DataFrame(cmp["sectors"]).drop(columns=["window"])
    ranked = sectors_df[sectors_df["comparable_pct"] > 0].sort_values("changed_pct", ascending=False)

    try:  # keep the open section across reruns (Prev / Next, settings changes); Streamlit >= 1.50
        sec = st.tabs(SECTION_LABELS, key="results_section", on_change="rerun")
    except TypeError:
        sec = st.tabs(SECTION_LABELS)

    # ================================================================== 1. Overview
    with sec[0]:
        if _open(sec[0]):
            from .geo import area_km2

            span = (date.fromisoformat(labels[-1]) - date.fromisoformat(labels[0])).days
            st.markdown(f"<div class='tm-sec'>{run['params'].get('roi_name', 'Selected area')} <span class='tm-dim'>· {labels[0]} → "
                        f"{labels[-1]} ({span} days) · comparing {b_label} with {a_label}</span></div>", unsafe_allow_html=True)
            o1, o2, o3, o4, o5 = st.columns(5)
            o1.metric("Total area", f"{sm['roi_area_ha']:,.1f} ha", f"outline {area_km2(roi_geometry) * 100:,.1f} ha", delta_color="off",
                      help="Area of the analysis-grid pixels inside your area (used by every statistic). The exact outline area differs "
                           "slightly because of pixel edges.")
            o2.metric("Images analysed", f"{len(usable)}", f"of {run['found'].get('catalogue_count', len(run['found']['observations']))} available",
                      delta_color="off", help="Cloud-free enough images used in this run, out of all images found for the area and dates.")
            o3.metric("Area compared", f"{sm['comparable_area_ha']:,.1f} ha", f"{sm['comparable_pct_of_roi']:.0f}% of area", delta_color="off",
                      help=TIPS["area_compared"])
            o4.metric("Area that changed", f"{sm['decrease_ha'] + sm['increase_ha']:,.1f} ha", f"{sm['changed_pct']:.1f}% of compared",
                      delta_color="off", help=TIPS["significant"])
            o5.metric(f"Typical {cl}", f"{sm['median_after']:.3f}" if sm["median_after"] is not None else "—",
                      f"{sm['median_change']:+.3f} since {b_label}" if sm["median_change"] is not None else None,
                      help=f"Median {cl} over the compared pixels on the later date. {index_help(cmp_index)}")
            p1, p2, p3, p4, p5 = st.columns(5)
            p1.metric(f"{cl} decreased", f"{sm['decrease_ha']:,.1f} ha", help=f"Area where {cl} fell by at least {thr:g}.")
            p2.metric(f"{cl} increased", f"{sm['increase_ha']:,.1f} ha", help=f"Area where {cl} rose by at least {thr:g}.")
            p3.metric("Moderate change", f"{sm['moderate_ha']:,.1f} ha" if mod_thr is not None else "off", help=TIPS["moderate"])
            p4.metric("Stable", f"{sm['unchanged_ha']:,.1f} ha", help=TIPS["stable"])
            p5.metric("No data", f"{sm['not_comparable_ha']:,.1f} ha", f"{sm['not_comparable_pct_of_roi']:.1f}% of area", delta_color="off",
                      help=TIPS["unavailable"])
            f1, f2 = st.columns([1.25, 1])
            with f1:
                st.markdown("<div class='tm-sec'>Key findings</div>", unsafe_allow_html=True)
                st.markdown("\n".join(f"- {f}" for f in insights))
                extra = [f"{tl['summary']['ever_changed_ha']:.1f} ha changed significantly in at least one period, "
                         f"{tl['summary']['changed_repeatedly_ha']:.1f} ha in two or more periods; "
                         f"{tl['summary']['never_comparable_ha']:.1f} ha never had two consecutive cloud-free images."]
                with st.expander("All findings"):
                    st.markdown("\n".join(f"- {f}" for f in cmp["findings"] + extra))
            with f2:
                st.markdown(legend_html, unsafe_allow_html=True)
            i1, i2, i3 = st.columns(3)
            i1.image(sb["rgb"], caption=f"EARLIER · {b_label} (natural colour)", clamp=True)
            i2.image(sa["rgb"], caption=f"LATER · {a_label} (natural colour)", clamp=True)
            comp = sa["rgb"][..., :3].astype(float)
            alpha = cls_img[..., 3:4] / 255.0
            i3.image((comp * (1 - alpha) + cls_img[..., :3] * alpha).astype(np.uint8), caption=f"Change {b_label} → {a_label} on the later image",
                     clamp=True)
            ts = pd.DataFrame(run["time_series"])
            if not ts.empty:
                med_cols = [c for c in ts.columns if c.endswith("_median")]
                long = ts.melt(id_vars=["date", "roi_clear_pct"], value_vars=med_cols, var_name="index", value_name="median")
                long["index"] = long["index"].str.replace("_median", "").str.upper()
                present = [k for k in INDEX_COLORS if k in set(long["index"])]
                line = alt.Chart(long).mark_line(point=True).encode(
                    x=alt.X("date:T", title="Image capture date"), y=alt.Y("median:Q", title="Typical index value (median)"),
                    color=alt.Color("index:N", scale=alt.Scale(domain=present, range=[INDEX_COLORS[k] for k in present]), legend=None),
                    tooltip=[alt.Tooltip("date:T", title="date"), "index", alt.Tooltip("median:Q", format=".3f"),
                             alt.Tooltip("roi_clear_pct:Q", title="cloud-free % of area")]).properties(height=210, title="Index over time")
                g1, g2 = st.columns([2.2, 1])
                with g1:
                    _wide(st.altair_chart, line)
                with g2:
                    st.markdown(series_legend_html(
                        [{"colour": INDEX_COLORS[k], "name": k, "meaning": index_help(k.lower()).split(":")[0],
                          "period": f"{labels[0]} – {labels[-1]}", "unit": "index (−1 to 1)"} for k in present],
                        "Lines: median over cloud-free pixels"), unsafe_allow_html=True)
            st.caption("Change means the index moved past the chosen level. It shows where and how much, not why; season, haze or "
                       "small misalignment can also cause it. See Data Sources & Methods.")

    # ================================================================== 2. Interactive map
    with sec[1]:
        if _open(sec[1]):
            def _step(delta: int) -> None:
                cur = st.session_state.get("tl_date", labels[-1])
                i = labels.index(cur) if cur in labels else len(labels) - 1
                st.session_state["tl_date"] = labels[max(0, min(len(labels) - 1, i + delta))]

            n1, n2, n3 = st.columns([0.6, 6, 0.6])
            n1.button("◀ Prev", on_click=_step, args=(-1,), key="tl_prev", use_container_width=True, help="Previous image date")
            sel = n2.select_slider("Image capture date", options=labels, value=labels[-1], key="tl_date",
                                   help="Dates of the cloud-free images used in this run (real capture dates).")
            n3.button("Next ▶", on_click=_step, args=(1,), key="tl_next", use_container_width=True, help="Next image date")
            k = labels.index(sel)
            scene_k = seq[k][1]
            m1, m2, m3, m4 = st.columns([1.2, 1.4, 1, 1])
            layer = m1.radio("Image layer", [LAYER_NATURAL, LAYER_FALSE, f"{cl} map", "Basemap only"], key="tl_layer",
                             help="Natural colour: as the eye sees it. False colour: near-infrared shown as red, so vegetation looks red. "
                                  f"{cl} map: index values coloured on a fixed scale.")
            change_ref = m2.radio("Change overlay", ["Since previous image", f"Since earlier date A ({b_label})", "No overlay"], key="tl_change",
                                  help="Colour the pixels that changed between a reference date and the date shown.")
            bounds_on = m3.checkbox("Change outlines", value=False, key="tl_bounds", help="Draw the outline of each changed patch.")
            basemap = m3.radio("Basemap", ["OpenStreetMap", "Esri imagery"], key="tl_basemap")
            names_on = m4.checkbox("Show place names", value=True, key="tl_names",
                                   help="Look up the name of a clicked place from OpenStreetMap (one request per click). Coordinates are always shown.")
            ref_label = labels[k - 1] if change_ref.startswith("Since previous") and k > 0 else (b_label if change_ref.startswith("Since earlier") else None)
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
            elif change_ref != "No overlay":
                st.caption("No change overlay for this date (the reference date must be earlier than the date shown).")
            left, right = st.columns([1.65, 1])
            with left:
                mt = _map(center, roi_geometry, "OpenStreetMap" if basemap == "OpenStreetMap" else "Esri")
                if layer != "Basemap only":
                    img, valid = _scene_image(scene_k, layer, cmp_index)
                    ov, bnds = _overlay(img, grid, valid)
                    folium.raster_layers.ImageOverlay(ov, bounds=bnds, name=f"{sel} · {layer}", opacity=1.0).add_to(mt)
                if tl_cmp:
                    ov2, b2 = _overlay(class_rgba(tl_cmp["masks"], palette=palette, show_unchanged=show_unchanged), grid)
                    folium.raster_layers.ImageOverlay(ov2, bounds=b2, name=f"Change {ref_label} → {sel}", opacity=1.0).add_to(mt)
                if tl_polys:
                    _boundary_layer(tl_polys, pal).add_to(mt)
                pt = st.session_state.get("inspect_pt")
                if pt:
                    folium.CircleMarker([pt[0], pt[1]], radius=7, color="#000", weight=2, fill=True, fill_color="#fff", fill_opacity=0.6,
                                        tooltip="Inspected point").add_to(mt)
                _roi_layer(mt, roi_geometry)
                _map_label(mt, f"SHOWING · {sel}" + (f" · change since {ref_label}" if tl_cmp else ""))
                _fit(mt, roi_geometry)
                folium.LayerControl(collapsed=True).add_to(mt)
                out = st_folium(mt, height=500, use_container_width=True, key=f"imap_{rid}", returned_objects=["last_clicked"])
                clicked = (out or {}).get("last_clicked")
                if clicked and (clicked.get("lat"), clicked.get("lng")) != st.session_state.get("_last_click_seen"):
                    st.session_state["_last_click_seen"] = (clicked.get("lat"), clicked.get("lng"))
                    st.session_state["inspect_pt"] = (float(clicked["lat"]), float(clicked["lng"]))
                    st.rerun()
                lg1, lg2 = st.columns(2)
                if layer.endswith("map"):
                    vmin_, vmax_, cmap_ = INDEX_DISPLAY.get(cmp_index, (-1.0, 1.0, "viridis"))
                    lg1.markdown(index_scale_legend_html(cmp_index, vmin_, vmax_, cmap_), unsafe_allow_html=True)
                elif layer == LAYER_FALSE:
                    lg1.caption("False colour: near-infrared as red, red as green, green as blue. Dense vegetation looks bright red; "
                                "built-up areas grey-blue; water dark.")
                if tl_cmp:
                    lg2.markdown(change_legend_html(pal, index=cmp_index, threshold=thr, moderate_threshold=mod_thr, show_unchanged=show_unchanged,
                                                    summary=tl_cmp["summary"], period=f"{ref_label} → {sel}"), unsafe_allow_html=True)
                st.caption(f"{sel} · {usable[k].platform} · cloud {usable[k].cloud_cover_pct}% of image · {100 * scene_k['clear_fraction']:.1f}% of "
                           "your area cloud-free. Click the map to see details for a spot.")
            with right:
                st.markdown("<div class='tm-sec'>Location details</div>", unsafe_allow_html=True)
                with st.expander("Type coordinates instead of clicking", expanded=False):
                    cc1, cc2 = st.columns(2)
                    lat_in = cc1.number_input("Latitude", value=float(center[0]), format="%.6f", key="insp_lat")
                    lon_in = cc2.number_input("Longitude", value=float(center[1]), format="%.6f", key="insp_lon")
                    if st.button("Inspect", key="insp_go"):
                        st.session_state["inspect_pt"] = (float(lat_in), float(lon_in))
                pt = st.session_state.get("inspect_pt")
                if not pt:
                    st.info("Click a spot on the map to see its index values on every date and how it changed.")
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
                                    + (f" · area part {info['sector']}" if info.get("sector") else ""), unsafe_allow_html=True)
                        if info.get("reason"):
                            st.caption("No data because the pixel was " + info["reason"] + ".")
                        cdf = pd.DataFrame(info["changes"]).drop(columns=["index"]).rename(columns={
                            "label": "Index", "before": f"Earlier ({info['before']})", "after": f"Later ({info['after']})", "abs_change": "Change",
                            "pct_change": "% change", "class": "Result"})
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
            with st.expander("▶ Play the images as an animation", expanded=False):
                pc1, pc2, pc3 = st.columns(3)
                speed = pc1.select_slider("Seconds per image", [0.4, 0.7, 1.0, 1.5, 2.0], value=1.0, key="play_speed")
                play_layer = pc2.radio("Images", [LAYER_NATURAL, LAYER_FALSE], key="play_layer")
                play_change = pc3.checkbox("Overlay change since previous frame", value=True, key="play_change")
                if st.button("Build animation", key="play_build"):
                    frames, overlays = [], []
                    for i, (lbl, sc) in enumerate(seq):
                        img = sc["rgb"] if play_layer == LAYER_NATURAL else (sc.get("false_color") if sc.get("false_color") is not None else sc["rgb"])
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
                    st.image(st.session_state["play_gif"], caption="Real images in date order (outside your area dimmed); change colours as in the legend above")
                    st.download_button("Download animation (GIF)", st.session_state["play_gif"], file_name=f"terramind_timeline_{rid}.gif", mime="image/gif")

    # ================================================================== 3. Temporal comparison
    with sec[2]:
        if _open(sec[2]):
            v1, v2, v3 = st.columns([2.2, 1.3, 1])
            view = v1.radio("View", ["Side by side", "Swipe", "Difference map", "Change strength", "Change classes"],
                            horizontal=True, key="cmp_view",
                            help="Side by side: earlier left, later right, moving together. Swipe: drag a divider across one map. "
                                 "Difference map: later minus earlier value. Change strength: size of the change regardless of direction. "
                                 "Change classes: decreased / increased / moderate / stable.")
            layer_c = v2.radio("Image layer", [LAYER_NATURAL, LAYER_FALSE, f"{cl} map"], horizontal=False, key="cmp_layer")
            bnd_c = v3.checkbox("Change outlines", value=False, key="cmp_bounds")
            vmax = round(max(0.3, thr * 2.5), 2)
            if view.startswith("Side"):
                from folium.plugins import DualMap

                dm = DualMap(location=list(center), zoom_start=_zoom_for(roi_geometry, 450), tiles=None)
                for mm in (dm.m1, dm.m2):
                    folium.TileLayer("OpenStreetMap", name="OpenStreetMap").add_to(mm)
                for mm, sc_, lab, tag, col in ((dm.m1, sb, b_label, "EARLIER", "#5a5a5a"), (dm.m2, sa, a_label, "LATER", "#0b3d62")):
                    img, valid = _scene_image(sc_, layer_c, cmp_index)
                    ov_, bb_ = _overlay(img, grid, valid)
                    folium.raster_layers.ImageOverlay(ov_, bounds=bb_, name=f"{lab} · {layer_c}").add_to(mm)
                    _map_label(mm, f"{tag} · {lab}", col)
                ovc, bbc = _overlay(cls_img, grid)
                folium.raster_layers.ImageOverlay(ovc, bounds=bbc, name="Change classes", show=True).add_to(dm.m2)
                folium.raster_layers.ImageOverlay(ovc, bounds=bbc, name="Change classes", show=False).add_to(dm.m1)
                if bnd_c and polys:
                    _boundary_layer(polys, pal).add_to(dm.m2)
                    _boundary_layer(polys, pal).add_to(dm.m1)
                for mm in (dm.m1, dm.m2):
                    _roi_layer(mm, roi_geometry)
                _fit(dm, roi_geometry)
                folium.LayerControl(collapsed=True).add_to(dm)
                st.caption(f"Left: earlier image ({b_label}). Right: later image ({a_label}) with the change colours. Zoom and pan move both maps.")
                components.html(dm.get_root().render(), height=500)
                lg = legend_html
            elif view.startswith("Swipe"):
                ms = _map(center, roi_geometry)
                img_b, val_b = _scene_image(sb, layer_c, cmp_index)
                img_a, val_a = _scene_image(sa, layer_c, cmp_index)
                ovb, bbb = _overlay(img_b, grid, val_b)
                ova, bba = _overlay(img_a, grid, val_a)
                lb = folium.raster_layers.ImageOverlay(ovb, bounds=bbb, name=f"Earlier · {b_label}")
                la = folium.raster_layers.ImageOverlay(ova, bounds=bba, name=f"Later · {a_label}")
                lb.add_to(ms)
                la.add_to(ms)
                if bnd_c and polys:
                    _boundary_layer(polys, pal).add_to(ms)
                _roi_layer(ms, roi_geometry)
                _fit(ms, roi_geometry)
                _swipe_html(ms, lb, la, f"EARLIER {b_label}", f"LATER {a_label}")
                st.caption(f"Drag the slider: left of the line is the earlier image ({b_label}), right is the later image ({a_label}).")
                components.html(ms.get_root().render(), height=520)
                lg = None
            else:
                md = _map(center, roi_geometry, "Esri")
                img, valid = _scene_image(sa, layer_c, cmp_index)
                ovi, bbi = _overlay(img, grid, valid)
                folium.raster_layers.ImageOverlay(ovi, bounds=bbi, name=f"Later · {a_label} · {layer_c}", show=False).add_to(md)
                _map_label(md, f"{b_label} → {a_label}")
                if view.startswith("Difference"):
                    rgba = difference_rgba(cmp["signed_delta"], cmp["masks"]["valid"], vmax=vmax, inside=cmp["masks"]["inside"])
                    lg = ramp_table_html(DIFFERENCE_STOPS, f"−{vmax:g} (fell)", f"+{vmax:g} (rose)", f"{cl} later − earlier",
                                         f"{a_label} minus {b_label}; white ≈ no change")
                elif view.startswith("Change strength"):
                    rgba = intensity_rgba(cmp["signed_delta"], cmp["masks"]["valid"], vmax=vmax, min_abs=mod_thr or 0.0)
                    lg = ramp_table_html(INTENSITY_STOPS, f"{mod_thr or 0:g} (small)", f"≥{vmax:g} (large)", f"Size of {cl} change",
                                         f"{b_label} → {a_label}, rise or fall" + (f"; below {mod_thr:g} not coloured" if mod_thr else ""))
                else:
                    rgba = cls_img
                    lg = legend_html
                ovd, bbd = _overlay(rgba, grid)
                folium.raster_layers.ImageOverlay(ovd, bounds=bbd, name=view).add_to(md)
                if bnd_c and polys:
                    _boundary_layer(polys, pal).add_to(md)
                _roi_layer(md, roi_geometry, "#ffffff")
                _fit(md, roi_geometry)
                folium.LayerControl(collapsed=True).add_to(md)
                st_folium(md, height=500, use_container_width=True, key=f"cmpmap_{rid}_{view}", returned_objects=[])
            if lg:
                st.markdown(lg, unsafe_allow_html=True)

            st.markdown("<div class='tm-sec'>Image timeline</div>", unsafe_allow_html=True)
            trows = observation_timeline(run["found"], run["chosen"], usable, run["loaded"]["log"])
            tdf = pd.DataFrame(trows)
            if not tdf.empty:
                names_map = {"processed": "Used in analysis", "excluded": "Skipped (too cloudy / failed)", "not selected": "Available, not selected",
                             "no observation in quarter": "No image that quarter"}
                tcol = {"Used in analysis": "#1f9e89", "Skipped (too cloudy / failed)": "#e08214", "Available, not selected": "#9e9e9e",
                        "No image that quarter": "#d7191c"}
                tshape = {"Used in analysis": "circle", "Skipped (too cloudy / failed)": "triangle-up", "Available, not selected": "circle",
                          "No image that quarter": "cross"}
                tdf["Status"] = tdf["status"].map(names_map)
                dom = list(tcol)
                tchart = alt.Chart(tdf).mark_point(filled=True).encode(
                    x=alt.X("date:T", title="Image capture date"), y=alt.Y("Status:N", title=None, sort=dom),
                    color=alt.Color("Status:N", scale=alt.Scale(domain=dom, range=[tcol[d] for d in dom]), legend=None),
                    shape=alt.Shape("Status:N", scale=alt.Scale(domain=dom, range=[tshape[d] for d in dom]), legend=None),
                    size=alt.condition(alt.datum.Status == "Used in analysis", alt.value(130), alt.value(45)),
                    tooltip=[alt.Tooltip("date:N", title="date"), "Status", alt.Tooltip("platform:N", title="satellite"),
                             alt.Tooltip("cloud_cover_pct:Q", title="cloud %"), "note"]).properties(height=150)
                _wide(st.altair_chart, tchart)
                gaps = run["found"].get("gaps_quarter") or []
                counts = tdf["Status"].value_counts()
                st.markdown(series_legend_html([{"colour": tcol[d], "name": d, "meaning": f"{int(counts.get(d, 0))} date(s)",
                                                 "period": f"{run['params']['start']} – {run['params']['end']}", "unit": ""} for d in dom],
                                               "Timeline markers") + (f"<div class='tm-dim' style='font-size:0.75rem'>Quarters with no image: {', '.join(gaps)}</div>"
                                                                      if gaps else ""), unsafe_allow_html=True)
            st.markdown("<div class='tm-sec'>Compare several dates</div>", unsafe_allow_html=True)
            default_multi = labels if len(labels) <= 4 else [labels[0], labels[len(labels) // 2], labels[-1]]
            multi = st.multiselect("Choose two or more dates (shown oldest first)", labels, default=default_multi, key="cmp_multi")
            multi = sorted(multi)
            if len(multi) >= 2:
                mlayer = st.radio("Show", [LAYER_NATURAL, f"{cl} map", "Change since the previous chosen date"], horizontal=True, key="cmp_multi_layer")
                cols = st.columns(min(len(multi), 4))
                rows = []
                for j, lbl in enumerate(multi):
                    scj = scenes[usable[labels.index(lbl)].item_id]
                    cj = None
                    if j > 0:
                        try:
                            cj = compare_two(scenes[usable[labels.index(multi[j - 1])].item_id], scj, grid, index=cmp_index, threshold=thr,
                                             before_label=multi[j - 1], after_label=lbl, moderate_threshold=mod_thr)
                            rows.append({"From": multi[j - 1], "To": lbl, f"{cl} decreased (ha)": cj["summary"]["decrease_ha"],
                                         f"{cl} increased (ha)": cj["summary"]["increase_ha"], "Moderate (ha)": cj["summary"]["moderate_ha"],
                                         "Changed (% of compared)": cj["summary"]["changed_pct"],
                                         "Compared (% of area)": cj["summary"]["comparable_pct_of_roi"],
                                         f"Typical {cl} change": cj["summary"]["median_change"]})
                        except RuntimeError as exc:
                            rows.append({"From": multi[j - 1], "To": lbl, "Note": str(exc)})
                    if mlayer == LAYER_NATURAL:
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
                if mlayer.endswith("map"):
                    vmin_, vmax_, cmap_ = INDEX_DISPLAY.get(cmp_index, (-1.0, 1.0, "viridis"))
                    st.markdown(index_scale_legend_html(cmp_index, vmin_, vmax_, cmap_), unsafe_allow_html=True)
                elif mlayer.startswith("Change"):
                    st.markdown(change_legend_html(pal, index=cmp_index, threshold=thr, moderate_threshold=mod_thr, show_unchanged=show_unchanged,
                                                   period="each image vs the previous chosen date"), unsafe_allow_html=True)
                if rows:
                    _wide(st.dataframe, pd.DataFrame(rows), hide_index=True)
            else:
                st.info("Select at least two dates.")

            st.markdown("<div class='tm-sec'>When did each place change?</div>", unsafe_allow_html=True)
            mode = st.radio("Colour each pixel by", ["Most recent change period", "First change period", "Number of periods with change"],
                            horizontal=True, key="tl_mode")
            rgba_t = count_rgba(tl["change_count"]) if mode.startswith("Number") else timeline_rgba(
                tl["last_change"] if mode.startswith("Most") else tl["first_change"], tl["n_periods"])
            mh = _map(center, roi_geometry, "Esri")
            ov3, b3 = _overlay(rgba_t, grid)
            folium.raster_layers.ImageOverlay(ov3, bounds=b3, name=mode).add_to(mh)
            _roi_layer(mh, roi_geometry, "#ffffff")
            _fit(mh, roi_geometry)
            folium.LayerControl(collapsed=True).add_to(mh)
            st_folium(mh, height=420, use_container_width=True, key=f"tl_hist_{rid}_{mode}", returned_objects=[])
            if mode.startswith("Number"):
                cmax = max(int(tl["change_count"].max()), 1)
                lo_, hi_ = np.array([255, 237, 160]), np.array([177, 0, 38])
                rows_ = [{"colour": "#%02x%02x%02x" % tuple(int(v) for v in (lo_ + (hi_ - lo_) * ((c - 1) / max(cmax - 1, 1)))),
                          "name": f"{c} period{'s' if c > 1 else ''}", "meaning": "significant change in this many periods",
                          "period": f"{labels[0]} – {labels[-1]}", "unit": "count"} for c in range(1, cmax + 1)]
                st.markdown(series_legend_html(rows_, f"Number of periods with {cl} change ≥ {thr:g} (no colour = never)"), unsafe_allow_html=True)
            else:
                rows_ = [{"colour": "#%02x%02x%02x" % c, "name": f"Period {i + 1}", "meaning": "changed between these images",
                          "period": f"{tl['labels'][i]} → {tl['labels'][i + 1]}", "unit": ""} for i, c in enumerate(period_palette(tl["n_periods"]))]
                st.markdown(series_legend_html(rows_, f"{mode} with {cl} change ≥ {thr:g} (no colour = no significant change)"),
                            unsafe_allow_html=True)

    # ================================================================== 4. Change statistics
    with sec[3]:
        if _open(sec[3]):
            st.markdown(f"<div class='tm-sec'>Area statistics · {b_label} → {a_label} <span class='tm-dim'>· {grid.resolution_m:.1f} m pixels, "
                        f"{grid.crs} (metric UTM projection); area = pixel count × pixel area</span></div>", unsafe_allow_html=True)
            hh = {"decrease": f"{cl} fell by ≥ {thr:g}", "increase": f"{cl} rose by ≥ {thr:g}"}
            area_rows = [
                ("Total area", sm["roi_area_ha"], "pixels inside your area"),
                ("Area compared", sm["comparable_area_ha"], "cloud-free on both dates"),
                (f"Areas with decreased {cl}", sm["decrease_ha"], hh["decrease"]),
                (f"Areas with increased {cl}", sm["increase_ha"], hh["increase"]),
                ("Areas with moderate change", sm["moderate_ha"] if mod_thr is not None else None,
                 f"changed {mod_thr:g}–{thr:g}" if mod_thr is not None else ""),
                ("Areas that remained stable", sm["unchanged_ha"], f"changed less than {mod_thr if mod_thr is not None else thr:g}"),
                ("No data", sm["not_comparable_ha"], "cloud / shadow / missing on either date (not counted as stable)"),
            ]
            roi_ha = sm["roi_area_ha"] or 1
            comp_ha = sm["comparable_area_ha"] or 1
            adf = pd.DataFrame([{"Category": n, "Meaning": m_, "Area (ha)": v, "% of total area": round(100 * v / roi_ha, 2),
                                 "% of area compared": (f"{100 * v / comp_ha:.2f}%" if not n.startswith(("Total", "No data")) else "–")}
                                for n, v, m_ in area_rows if v is not None])
            g1, g2 = st.columns([1.35, 1])
            with g1:
                _wide(st.dataframe, adf, hide_index=True, column_config={
                    "Area (ha)": st.column_config.NumberColumn(format="%.1f"),
                    "% of total area": st.column_config.NumberColumn(format="%.2f%%")})
                st.caption(f"Area that changed = (decreased + increased) ÷ area compared = {sm['changed_pct']:.2f}%. "
                           f"Net change (increased − decreased) = {sm['net_change_ha']:+,.1f} ha.")
            cdf = pd.DataFrame(cmp["classes"])
            cdf["colour"] = cdf["class"].map(pal)
            with g2:
                cdf["name"] = cdf["class"].map(CLASS_NAMES)
                donut = alt.Chart(cdf).mark_arc(innerRadius=45).encode(
                    theta="area_ha:Q", color=alt.Color("name:N", scale=alt.Scale(domain=list(cdf["name"]), range=list(cdf["colour"])), legend=None),
                    tooltip=[alt.Tooltip("name:N", title="class"), alt.Tooltip("area_ha:Q", title="ha", format=",.1f"),
                             alt.Tooltip("pct_of_roi:Q", title="% of area", format=".2f")]).properties(height=200, title="Share of the total area")
                d1_, d2_ = st.columns([1, 1.2])
                with d1_:
                    _wide(st.altair_chart, donut)
                with d2_:
                    st.markdown(series_legend_html([{"colour": r.colour, "name": r.name, "meaning": f"{r.pct_of_roi:.1f}% of area",
                                                     "period": f"{b_label} → {a_label}", "unit": "ha"} for r in cdf.itertuples()],
                                                   "Donut segments"), unsafe_allow_html=True)
            h1, h2 = st.columns(2)
            hdf = pd.DataFrame(cmp["histogram"])
            hdf = hdf[hdf["pixels"] > 0].copy()
            if not hdf.empty:
                mid = (hdf["delta_from"] + hdf["delta_to"]) / 2
                hdf["class"] = np.where(mid <= -thr, "decrease", np.where(mid >= thr, "increase",
                                        np.where((mod_thr is not None) & (mid.abs() >= (mod_thr or 9)), "moderate", "unchanged")))
                hist = alt.Chart(hdf).mark_bar().encode(
                    x=alt.X("delta_from:Q", bin=alt.Bin(binned=True, step=0.05), title=f"{cl} change (later − earlier)"), x2="delta_to:Q",
                    y=alt.Y("area_ha:Q", title="Area (ha)"),
                    color=alt.Color("class:N", scale=alt.Scale(domain=["decrease", "moderate", "unchanged", "increase"],
                                                               range=[pal["decrease"], pal["moderate"], pal["unchanged"], pal["increase"]]), legend=None),
                    tooltip=["delta_from", "delta_to", "area_ha"]).properties(height=210, title="How much the index changed (bars of 0.05)")
                with h1:
                    _wide(st.altair_chart, hist)
                    hrows = [{"colour": pal["decrease"], "name": "Decreased", "meaning": f"change ≤ −{thr:g}"},
                             {"colour": pal["increase"], "name": "Increased", "meaning": f"change ≥ +{thr:g}"}]
                    if mod_thr is not None:
                        hrows.append({"colour": pal["moderate"], "name": "Moderate", "meaning": f"{mod_thr:g} ≤ |change| < {thr:g}"})
                    hrows.append({"colour": pal["unchanged"], "name": "Stable", "meaning": f"|change| < {mod_thr if mod_thr is not None else thr:g}"})
                    st.markdown(series_legend_html([dict(r, period=f"{b_label} → {a_label}", unit="ha per bar") for r in hrows], "Bar colours"),
                                unsafe_allow_html=True)
            pdf_ = pd.DataFrame([p for p in tl["periods"] if "error" not in p])
            with h2:
                if not pdf_.empty:
                    pdf_["period"] = pdf_["from"] + " → " + pdf_["to"]
                    long_ = pdf_.melt(id_vars=["period"], value_vars=["decrease_ha", "increase_ha"], var_name="direction", value_name="ha")
                    long_["direction"] = long_["direction"].map({"decrease_ha": "Decreased", "increase_ha": "Increased"})
                    bar = alt.Chart(long_).mark_bar().encode(
                        x=alt.X("period:N", sort=list(dict.fromkeys(long_["period"])), title=None, axis=alt.Axis(labelAngle=-25, labelLimit=200)),
                        y=alt.Y("ha:Q", title="Area (ha)", stack=True),
                        color=alt.Color("direction:N", scale=alt.Scale(domain=["Decreased", "Increased"], range=[pal["decrease"], pal["increase"]]), legend=None),
                        tooltip=["period", "direction", "ha"]).properties(height=210, title="Change between consecutive images")
                    _wide(st.altair_chart, bar)
                    st.markdown(series_legend_html([
                        {"colour": pal["decrease"], "name": "Decreased", "meaning": f"{cl} fell ≥ {thr:g}", "period": "each pair of consecutive images", "unit": "ha"},
                        {"colour": pal["increase"], "name": "Increased", "meaning": f"{cl} rose ≥ {thr:g}", "period": "each pair of consecutive images", "unit": "ha"}],
                        "Bar colours"), unsafe_allow_html=True)
            if not pdf_.empty:
                st.markdown("<div class='tm-sec'>Change in each period</div>", unsafe_allow_html=True)
                _wide(st.dataframe, pdf_[["period", "decrease_ha", "increase_ha", "changed_pct", "comparable_ha"]].rename(columns={
                    "period": "Period", "decrease_ha": f"{cl} decreased (ha)", "increase_ha": f"{cl} increased (ha)",
                    "changed_pct": "Changed (% of compared)", "comparable_ha": "Area compared (ha)"}), hide_index=True)
            if any("error" in p for p in tl["periods"]):
                st.caption("Periods with no cloud-free overlap: " + ", ".join(f"{p['from']} → {p['to']}" for p in tl["periods"] if "error" in p))
            st.markdown(f"<div class='tm-sec'>Change by part of the area ({sgrid[0]} × {sgrid[1]})</div>", unsafe_allow_html=True)
            if not ranked.empty:
                rl = ranked.melt(id_vars=["sector"], value_vars=["decrease_pct", "increase_pct"] + (["moderate_pct"] if mod_thr is not None else []),
                                 var_name="kind", value_name="pct")
                rl["kind"] = rl["kind"].map({"decrease_pct": "Decreased", "increase_pct": "Increased", "moderate_pct": "Moderate"})
                kdom = ["Decreased", "Increased"] + (["Moderate"] if mod_thr is not None else [])
                krng = [pal["decrease"], pal["increase"]] + ([pal["moderate"]] if mod_thr is not None else [])
                rchart = alt.Chart(rl).mark_bar().encode(
                    y=alt.Y("sector:N", sort=list(ranked["sector"]), title=None), x=alt.X("pct:Q", stack=True, title="% of that part's compared area"),
                    color=alt.Color("kind:N", scale=alt.Scale(domain=kdom, range=krng), legend=None),
                    tooltip=["sector", "kind", "pct"]).properties(height=max(150, 17 * len(ranked)))
                q1_, q2_ = st.columns([2, 1])
                with q1_:
                    _wide(st.altair_chart, rchart)
                with q2_:
                    st.markdown(series_legend_html([{"colour": c_, "name": k_, "meaning": "share of the part's compared area",
                                                     "period": f"{b_label} → {a_label}", "unit": "%"} for k_, c_ in zip(kdom, krng)], "Bar colours"),
                                unsafe_allow_html=True)
                    hi_, lo_ = ranked.head(3), ranked.tail(3).iloc[::-1]
                    st.markdown("**Most change**\n" + "\n".join(f"- {r.sector}: {r.changed_pct:.1f}% ({r.decrease_ha:.1f} ha ↓, {r.increase_ha:.1f} ha ↑)"
                                                                 for r in hi_.itertuples()))
                    st.markdown("**Most stable**\n" + "\n".join(f"- {r.sector}: {r.changed_pct:.1f}%" for r in lo_.itertuples()))
            if cmp["per_index"]:
                st.markdown("<div class='tm-sec'>All indices for these two dates</div>", unsafe_allow_html=True)
                pdx = pd.DataFrame(cmp["per_index"])
                pdx["Meaning"] = pdx["key"].map(lambda k_: index_help(k_).split(":")[0])
                _wide(st.dataframe, pdx.drop(columns=["key"]).rename(columns={
                    "index": "Index", "median_before": f"Typical value {b_label}", "median_after": f"Typical value {a_label}", "median_change": "Change",
                    "pct_change_of_median": "% change", "pct_pixels_decrease": f"% of pixels fell ≥ {thr:g}",
                    "pct_pixels_increase": f"% of pixels rose ≥ {thr:g}"}), hide_index=True)
            if polys:
                st.markdown(f"<div class='tm-sec'>Changed patches <span class='tm-dim'>· outlines of ≥ {min_patch} pixels, largest first</span></div>",
                            unsafe_allow_html=True)
                pt_df = pd.DataFrame([{k_: p.get(k_) for k_ in ("id", "class", "area_ha", "mean_delta", "min_delta", "max_delta", "lat", "lon", "sector")}
                                      for p in polys[:200]])
                pt_df["class"] = pt_df["class"].map(CLASS_NAMES)
                _wide(st.dataframe, pt_df.rename(columns={"id": "Patch", "class": "Result", "area_ha": "Area (ha)", "mean_delta": f"Mean {cl} change",
                                                          "min_delta": "Min change", "max_delta": "Max change", "lat": "Latitude", "lon": "Longitude",
                                                          "sector": "Part of area"}), hide_index=True, height=240)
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
                               help="Pixel codes: 0 no data / outside area, 1 stable, 2 decreased, 3 increased, 4 moderate")
            e3.download_button("Outlines (GeoJSON)", json.dumps({"type": "FeatureCollection", "features": [
                {"type": "Feature", "geometry": p["geometry"], "properties": {k_: v_ for k_, v_ in p.items() if k_ != "geometry"}} for p in polys]}),
                file_name=f"terramind_boundaries_{b_label}_{a_label}_{cmp_index}.geojson", mime="application/geo+json")
            e4.download_button("Area parts (CSV)", sectors_df.to_csv(index=False), file_name=f"terramind_regions_{b_label}_{a_label}.csv", mime="text/csv")

    # ================================================================== 5. Regional analysis
    with sec[4]:
        if _open(sec[4]):
            metric_names = {"changed_pct": "Significant change %", "decrease_pct": f"{cl} decreased %", "increase_pct": f"{cl} increased %",
                            "moderate_pct": "Moderate change %"}
            metric = st.radio("Colour the parts by", ["changed_pct", "decrease_pct", "increase_pct"] + (["moderate_pct"] if mod_thr is not None else []),
                              horizontal=True, key="reg_metric", format_func=lambda x: metric_names[x],
                              help="Share of each part's compared area (cloud-free on both dates).")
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
                st.markdown(ramp_table_html([(255, 255, 255), base_col], "0%", f"{vmax_r:.1f}%", metric_names[metric],
                                            f"{b_label} → {a_label}; darker = more change"), unsafe_allow_html=True)
                st.caption("Click a part of the map (or pick it from the list) to see its details.")
            with rc2:
                if st.session_state.get("reg_sel") not in names:
                    st.session_state["reg_sel"] = ranked["sector"].iloc[0] if not ranked.empty else names[0]
                region = st.selectbox("Part of the area", names, key="reg_sel")
                r = next(s_ for s_ in cmp["sectors"] if s_["sector"] == region)
                poly = sector_polygon(grid, r["window"])
                xs = [p_[0] for p_ in poly["coordinates"][0]]
                ys = [p_[1] for p_ in poly["coordinates"][0]]
                rank = list(ranked["sector"]).index(region) + 1 if region in list(ranked["sector"]) else None
                st.markdown(f"<div class='tm-sec'>{region}" + (f" <span class='tm-dim'>· rank {rank} of {len(ranked)} by change</span>" if rank else "")
                            + "</div>", unsafe_allow_html=True)
                st.caption(f"Latitude {min(ys):.5f}–{max(ys):.5f}, longitude {min(xs):.5f}–{max(xs):.5f} · {r['roi_area_ha']:.1f} ha of your area · "
                           f"{r['comparable_pct']:.0f}% compared")
                q1, q2, q3 = st.columns(3)
                q1.metric(f"{cl} decreased", f"{r['decrease_ha']:.1f} ha", f"{r['decrease_pct']:.2f}%", delta_color="off")
                q2.metric(f"{cl} increased", f"{r['increase_ha']:.1f} ha", f"{r['increase_pct']:.2f}%", delta_color="off")
                q3.metric("Moderate", f"{r['moderate_ha']:.1f} ha" if mod_thr is not None else "off", f"{r['moderate_pct']:.2f}%" if mod_thr is not None else None,
                          delta_color="off")
                mb, ma = r.get(f"{cmp_index}_median_before"), r.get(f"{cmp_index}_median_after")
                if mb is not None and ma is not None:
                    st.markdown(f"Typical {cl}: **{mb:.3f} → {ma:.3f}** ({ma - mb:+.3f}" + (f", {100 * (ma - mb) / abs(mb):+.1f}%" if abs(mb) >= 0.05 else "") + ")")
                sp = pd.DataFrame([x for x in tl["sector_periods"] if x["sector"] == region])
                if not sp.empty:
                    sp["period"] = sp["from"] + " → " + sp["to"]
                    lsp = sp.melt(id_vars=["period"], value_vars=["decrease_ha", "increase_ha"], var_name="direction", value_name="ha")
                    lsp["direction"] = lsp["direction"].astype(str).map({"decrease_ha": "Decreased", "increase_ha": "Increased"})
                    lsp["period"] = lsp["period"].astype(str)
                    lsp["ha"] = lsp["ha"].astype(float)
                    _wide(st.altair_chart, alt.Chart(lsp).mark_bar().encode(
                        x=alt.X("period:N", sort=list(dict.fromkeys(lsp["period"])), title=None, axis=alt.Axis(labelAngle=-30)),
                        y=alt.Y("sum(ha):Q", title="ha", stack=True),
                        color=alt.Color("direction:N", scale=alt.Scale(domain=["Decreased", "Increased"], range=[pal["decrease"], pal["increase"]]),
                                        legend=None),
                        tooltip=["period", "direction", "ha"]).properties(height=190, title=f"{region}: change in each period"))
                    st.markdown(series_legend_html([
                        {"colour": pal["decrease"], "name": "Decreased", "meaning": f"{cl} fell ≥ {thr:g}", "period": "consecutive images", "unit": "ha"},
                        {"colour": pal["increase"], "name": "Increased", "meaning": f"{cl} rose ≥ {thr:g}", "period": "consecutive images", "unit": "ha"}],
                        "Bar colours"), unsafe_allow_html=True)
                    _wide(st.dataframe, sp[["period", "decrease_ha", "increase_ha", "changed_pct", "comparable_pct"]].rename(columns={
                        "period": "Period", "decrease_ha": "Decreased (ha)", "increase_ha": "Increased (ha)", "changed_pct": "Changed %",
                        "comparable_pct": "Compared %"}), hide_index=True)
                rp = [p for p in polys if p.get("sector") == region]
                if rp:
                    st.caption(f"{len(rp)} changed patches here; largest: " + ", ".join(f"{p['id']} {p['area_ha']:.2f} ha ({CLASS_NAMES[p['class']].lower()})"
                                                                                    for p in rp[:5]))
                else:
                    st.caption("No changed patches above the smallest outline size here.")
            st.markdown("<div class='tm-sec'>All parts</div>", unsafe_allow_html=True)
            _wide(st.dataframe, sectors_df.rename(columns={"sector": "Part", "roi_area_ha": "Area (ha)", "comparable_pct": "Compared %",
                                                            "decrease_ha": "Decreased (ha)", "increase_ha": "Increased (ha)", "changed_pct": "Changed %",
                                                            "decrease_pct": "Decreased %", "increase_pct": "Increased %", "moderate_ha": "Moderate (ha)",
                                                            "moderate_pct": "Moderate %", "unchanged_pct": "Stable %",
                                                            f"{cmp_index}_median_before": f"Typical {cl} {b_label}",
                                                            f"{cmp_index}_median_after": f"Typical {cl} {a_label}"}).drop(columns=["row", "col"]),
                  hide_index=True, height=260)

    # ================================================================== 6. Data & methodology
    with sec[5]:
        if _open(sec[5]):
            from .stac_service import STAC_URL

            stac_url = STAC_URL
            if profile.provider == "copernicus-dataspace":
                from .copernicus_service import STAC_URL as CDSE_STAC

                stac_url = CDSE_STAC
            st.markdown("<div class='tm-sec'>Data sources</div>", unsafe_allow_html=True)
            _wide(st.dataframe, pd.DataFrame([
                {"Item": "Satellite images", "Value": f"{profile.display_name} ({profile.collection})"},
                {"Item": "Provider / catalogue", "Value": f"{profile.provider} · {stac_url}"},
                {"Item": "Access / licence", "Value": f"{profile.access} · {profile.license or 'see provider terms'}"},
                {"Item": "Image resolution", "Value": f"{profile.native_resolution_m:g} m per pixel"},
                {"Item": "Cloud / quality mask", "Value": profile.mask_method},
                {"Item": "Basemaps", "Value": "OpenStreetMap tiles; Esri World Imagery (display only, not analysed)"},
                {"Item": "Place names", "Value": "OpenStreetMap Nominatim reverse geocoding (on click only, cached)"},
            ]), hide_index=True)
            st.markdown("<div class='tm-sec'>Images used</div>", unsafe_allow_html=True)
            obs_df = pd.DataFrame([{"Image date": o.date, "Satellite": o.platform, "Cloud coverage %": o.cloud_cover_pct, "Image tile": o.tile_id,
                                    "Processing version": o.processing_baseline, "Image identifier": o.item_id,
                                    "Status": "used" if o in usable else o.processing_status} for o in run["chosen"]])
            _wide(st.dataframe, obs_df, hide_index=True)
            st.markdown("<div class='tm-sec'>Analysis settings</div>", unsafe_allow_html=True)
            params = {k_: v_ for k_, v_ in run["params"].items() if k_ != "geometry"}
            _wide(st.dataframe, pd.DataFrame([{"Parameter": k_, "Value": str(v_)} for k_, v_ in params.items()]
                                             + [{"Parameter": "analysis grid", "Value": f"{grid.width} × {grid.height} cells, {grid.resolution_m:.2f} m, {grid.crs}"},
                                                {"Parameter": "comparison shown", "Value": f"{b_label} → {a_label}, {cl}, significant |Δ| ≥ {thr:g}"
                                                 + (f", moderate |Δ| ≥ {mod_thr:g}" if mod_thr is not None else "")}]), hide_index=True)
            st.markdown("<div class='tm-sec'>Method</div>", unsafe_allow_html=True)
            idx_lines = "\n".join(f"   - **{d['label']}** ({d['description']}): {index_help(k_)}" for k_, d in INDEX_DEFINITIONS.items() if k_ in idx_opts)
            st.markdown(f"""
1. **Search.** STAC catalogue search for the selected area (ROI) and dates with a cloud-coverage limit; duplicates removed; images picked with the chosen strategy.
2. **Load.** For each date the needed bands are read from cloud-optimised files and warped to one common grid ({grid.crs}, {grid.resolution_m:.1f} m), so every
   date is pixel-aligned (same CRS and resolution). Reflectance uses the provider's scale and offset (Sentinel-2 baseline ≥ 04.00: −1000 DN offset).
3. **Mask.** Cloud, cloud shadow, snow and nodata pixels are removed with the {profile.mask_method} quality layer. Images with too few cloud-free pixels in the area are skipped.
4. **Indices.**
{idx_lines}
5. **Change.** Δ = index(later) − index(earlier) per pixel, only where both dates are cloud-free. Decreased: Δ ≤ −{thr:g}; increased: Δ ≥ +{thr:g}"""
                    + (f"; moderate: {mod_thr:g} ≤ |Δ| < {thr:g}" if mod_thr is not None else "") + f""";
   otherwise stable. Pixels hidden by cloud on either date are **no data**, never counted as stable.
6. **Areas and percentages.** Area = pixel count × {grid.pixel_area_m2:.1f} m² on the UTM grid. "% of area compared" divides by the area cloud-free on both dates;
   "% of total area" divides by the whole selected area. Percent change of an index value is not reported when the earlier value is near zero.
7. **Area parts and outlines.** The area's bounding box is split into {sgrid[0]} × {sgrid[1]} parts. Change outlines are the edges of connected
   changed pixels (8-connected, patches under {min_patch} pixels removed for drawing; they still count in the statistics).
""")
            st.markdown("<div class='tm-sec'>Limitations and uncertainty</div>", unsafe_allow_html=True)
            st.markdown(f"""
- Index change is evidence of a surface change, not proof of a land-use transition or its cause. Season (phenology), irrigation, residual cloud or haze,
  illumination and small mis-registration can produce change. Prefer same-season dates.
- Thresholds are user settings, not calibrated against field data; there is no accuracy figure for these maps.
- {sm['not_comparable_pct_of_roi']:.1f}% of the area had no data for the selected pair; results describe only the compared part.
- Analysis cell: {grid.resolution_m:.1f} m. Objects smaller than a few cells cannot be resolved.
- Missing periods: {', '.join(run['found'].get('gaps_quarter') or []) or 'none at quarter level'}.
""")
            with st.expander("Processing log (per image)"):
                _wide(st.dataframe, pd.DataFrame(run["loaded"]["log"]), hide_index=True)

    # ================================================================== 7. Pair details (unchanged view from v0.3.2)
    with sec[6]:
        if _open(sec[6]):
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
        st.warning(f"These images are {p['season_gap_days']} days apart in the seasonal cycle; part of the signal may be phenology. "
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
