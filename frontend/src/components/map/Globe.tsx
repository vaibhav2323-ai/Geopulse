import { useEffect, useRef } from "react";
import {
  Cartesian2, Cartesian3, Cartographic, Color, ColorMaterialProperty, ConstantProperty, Credit, CustomDataSource, Entity, GeoJsonDataSource,
  ImageryLayer, Ion, Math as CMath, OpenStreetMapImageryProvider, PolygonHierarchy, Rectangle, ScreenSpaceEventHandler,
  ScreenSpaceEventType, SingleTileImageryProvider, SplitDirection, Terrain, UrlTemplateImageryProvider, Viewer, defined,
} from "cesium";
import "cesium/Build/Cesium/Widgets/widgets.css";
import type { Bbox, Geometry } from "@/api/types";
import type { DrawMode } from "@/state/store";

export interface OverlaySpec { key: string; url: string; bounds: Bbox; opacity: number; split?: "left" | "right" | "none"; label: string }
export interface VectorSpec { key: string; geojson: object; stroke: string; fill: string; fillAlpha: number; width?: number; pickId?: (props: Record<string, unknown>) => string | null }
export interface CameraLink { listeners: Set<(v: Viewer) => void>; leader: Viewer | null }

interface Props {
  overlays: OverlaySpec[];
  area: Geometry | null;
  vectors?: VectorSpec[];
  drawing?: [number, number][];
  drawMode?: DrawMode;
  onDrawPoint?: (lonLat: [number, number]) => void;
  onDrawFinish?: () => void;
  onPick?: (lat: number, lon: number) => void;
  onPickFeature?: (layerKey: string, id: string) => void;
  flyTo?: { bbox: Bbox; seq: number } | null;
  swipe?: number | null;       // 0..1 split position for the swipe comparison
  cameraLink?: CameraLink;
  inspect?: { lat: number; lon: number } | null;
  className?: string;
  basemap?: Basemap;
}

export type Basemap = "default" | "osm" | "esri";

// Same display-only reference imagery and attribution as the Streamlit app (app.py ESRI_TILES / ESRI_ATTR).
const ESRI_TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";
const ESRI_ATTR = "Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community";

function osmLayer() {
  return new ImageryLayer(new OpenStreetMapImageryProvider({ url: "https://tile.openstreetmap.org/", credit: new Credit("© OpenStreetMap contributors (ODbL)", true) }));
}

const ION_TOKEN = (import.meta.env.VITE_CESIUM_ION_TOKEN as string | undefined)?.trim();

function hierarchyFromRing(ring: number[][]): PolygonHierarchy {
  return new PolygonHierarchy(ring.map(([lon, lat]) => Cartesian3.fromDegrees(lon, lat)));
}

function areaEntities(g: Geometry): Entity[] {
  const polys: number[][][][] = g.type === "Polygon" ? [g.coordinates as number[][][]] : (g.coordinates as number[][][][]);
  return polys.map((p) => new Entity({
    polyline: { positions: p[0].map(([lon, lat]) => Cartesian3.fromDegrees(lon, lat)), width: 2.2, clampToGround: true,
      material: Color.fromCssColorString("#e8eef2").withAlpha(0.95) },
  }));
}

export function Globe(props: Props) {
  const host = useRef<HTMLDivElement>(null);
  const credits = useRef<HTMLDivElement>(null);
  const viewer = useRef<Viewer | null>(null);
  const layers = useRef(new Map<string, ImageryLayer>());
  const vectorSources = useRef(new Map<string, GeoJsonDataSource>());
  const areaSource = useRef<CustomDataSource | null>(null);
  const drawSource = useRef<CustomDataSource | null>(null);
  const handlerRef = useRef<ScreenSpaceEventHandler | null>(null);
  const cb = useRef(props);
  cb.current = props;

  // ---------------------------------------------------------------- viewer lifecycle
  useEffect(() => {
    if (!host.current) return;
    if (ION_TOKEN) Ion.defaultAccessToken = ION_TOKEN;
    const v = new Viewer(host.current, {
      animation: false, timeline: false, baseLayerPicker: false, geocoder: false, homeButton: false, sceneModePicker: false,
      navigationHelpButton: false, fullscreenButton: false, infoBox: false, selectionIndicator: false, vrButton: false,
      creditContainer: credits.current ?? undefined, requestRenderMode: true, maximumRenderTimeChange: Infinity,
      baseLayer: ION_TOKEN ? undefined : osmLayer(),
      terrain: ION_TOKEN ? Terrain.fromWorldTerrain() : undefined,
    });
    v.scene.globe.baseColor = Color.fromCssColorString("#15181b");
    v.scene.backgroundColor = Color.fromCssColorString("#0b0c0e");
    v.scene.globe.enableLighting = false;
    v.scene.fog.enabled = true;
    v.scene.screenSpaceCameraController.inertiaSpin = 0.85;
    v.scene.screenSpaceCameraController.inertiaZoom = 0.6;
    if (v.scene.skyAtmosphere) v.scene.skyAtmosphere.show = true;
    areaSource.current = new CustomDataSource("area");
    drawSource.current = new CustomDataSource("draw");
    v.dataSources.add(areaSource.current);
    v.dataSources.add(drawSource.current);
    viewer.current = v;

    const h = new ScreenSpaceEventHandler(v.scene.canvas);
    const toLonLat = (pos: Cartesian2): [number, number] | null => {
      const ray = v.camera.getPickRay(pos);
      const cart = ray ? v.scene.globe.pick(ray, v.scene) : undefined;
      if (!cart) return null;
      const c = Cartographic.fromCartesian(cart);
      return [CMath.toDegrees(c.longitude), CMath.toDegrees(c.latitude)];
    };
    h.setInputAction((e: { position: Cartesian2 }) => {
      const p = cb.current;
      const ll = toLonLat(e.position);
      if (p.drawMode === "polygon" || p.drawMode === "rectangle") { if (ll) p.onDrawPoint?.(ll); return; }
      if (p.drawMode === "inspect") { if (ll) p.onPick?.(ll[1], ll[0]); return; }
      const picked = v.scene.pick(e.position);
      if (defined(picked) && picked.id instanceof Entity) {
        const ent = picked.id as Entity;
        const layerKey = ent.properties?.getValue()?.__layer as string | undefined;
        const id = ent.properties?.getValue()?.__id as string | undefined;
        if (layerKey && id) p.onPickFeature?.(layerKey, id);
      }
    }, ScreenSpaceEventType.LEFT_CLICK);
    h.setInputAction(() => { const p = cb.current; if (p.drawMode === "polygon") p.onDrawFinish?.(); }, ScreenSpaceEventType.LEFT_DOUBLE_CLICK);
    h.setInputAction(() => { const p = cb.current; if (p.drawMode === "polygon") p.onDrawFinish?.(); }, ScreenSpaceEventType.RIGHT_CLICK);
    handlerRef.current = h;

    // camera link for side-by-side comparison
    const link = cb.current.cameraLink;
    let onMove: (() => void) | undefined;
    const follow = (leader: Viewer) => {
      if (leader === v) return;
      v.camera.setView({ destination: leader.camera.positionWC.clone(), orientation: { heading: leader.camera.heading, pitch: leader.camera.pitch, roll: leader.camera.roll } });
      v.scene.requestRender();
    };
    if (link) {
      link.listeners.add(follow);
      onMove = () => { if (link.leader === v || link.leader === null) { link.leader = v; link.listeners.forEach((f) => f(v)); } };
      v.camera.changed.addEventListener(onMove);
      v.camera.percentageChanged = 0.001;
      v.camera.moveStart.addEventListener(() => { link.leader = v; });
      v.camera.moveEnd.addEventListener(() => { if (link.leader === v) link.leader = null; });
    }
    return () => {
      if (link) link.listeners.delete(follow);
      h.destroy();
      layers.current.clear();
      vectorSources.current.clear();
      v.destroy();
      viewer.current = null;
    };
  }, []);

  // ---------------------------------------------------------------- analysis overlays (backend PNGs)
  useEffect(() => {
    const v = viewer.current;
    if (!v) return;
    const want = new Map(props.overlays.map((o) => [o.key, o]));
    for (const [key, layer] of layers.current) {
      if (!want.has(key)) { v.imageryLayers.remove(layer, true); layers.current.delete(key); }
    }
    let cancelled = false;
    props.overlays.forEach((o, i) => {
      const existing = layers.current.get(o.key);
      if (existing) {
        existing.alpha = o.opacity;
        existing.splitDirection = o.split === "left" ? SplitDirection.LEFT : o.split === "right" ? SplitDirection.RIGHT : SplitDirection.NONE;
        return;
      }
      const [w, s, e, n] = o.bounds;
      SingleTileImageryProvider.fromUrl(o.url, { rectangle: Rectangle.fromDegrees(w, s, e, n) }).then((prov) => {
        if (cancelled || !viewer.current || layers.current.has(o.key)) return;
        const layer = new ImageryLayer(prov, { alpha: o.opacity });
        layer.splitDirection = o.split === "left" ? SplitDirection.LEFT : o.split === "right" ? SplitDirection.RIGHT : SplitDirection.NONE;
        // keep the requested stacking order (base imagery below change overlays)
        v.imageryLayers.add(layer, Math.min(1 + i, v.imageryLayers.length));
        layers.current.set(o.key, layer);
        v.scene.requestRender();
      }).catch(() => { /* layer errors are reported by the metadata query in the UI */ });
    });
    v.scene.requestRender();
    return () => { cancelled = true; };
  }, [props.overlays]);

  useEffect(() => {
    const v = viewer.current;
    if (!v) return;
    v.scene.splitPosition = props.swipe ?? 0.5;
    v.scene.requestRender();
  }, [props.swipe]);

  // ---------------------------------------------------------------- selected area outline
  useEffect(() => {
    const src = areaSource.current;
    if (!src) return;
    src.entities.removeAll();
    if (props.area) areaEntities(props.area).forEach((e) => src.entities.add(e));
    viewer.current?.scene.requestRender();
  }, [props.area]);

  // ---------------------------------------------------------------- drawing preview + inspect marker
  useEffect(() => {
    const src = drawSource.current;
    if (!src) return;
    src.entities.removeAll();
    const pts = props.drawing ?? [];
    if (pts.length) {
      const ring = props.drawMode === "rectangle" && pts.length === 2
        ? [[pts[0][0], pts[0][1]], [pts[1][0], pts[0][1]], [pts[1][0], pts[1][1]], [pts[0][0], pts[1][1]]]
        : pts.map(([a, b]) => [a, b]);
      src.entities.add(new Entity({ polyline: { positions: [...ring, ring[0]].map(([lon, lat]) => Cartesian3.fromDegrees(lon, lat)),
        width: 2, clampToGround: true, material: Color.fromCssColorString("#7fb5c2") } }));
      if (ring.length >= 3) src.entities.add(new Entity({ polygon: { hierarchy: hierarchyFromRing(ring), material: Color.fromCssColorString("#7fb5c2").withAlpha(0.15) } }));
      pts.forEach(([lon, lat]) => src.entities.add(new Entity({ position: Cartesian3.fromDegrees(lon, lat),
        point: { pixelSize: 6, color: Color.fromCssColorString("#a6d0da"), outlineColor: Color.BLACK, outlineWidth: 1 } })));
    }
    if (props.inspect) {
      src.entities.add(new Entity({ position: Cartesian3.fromDegrees(props.inspect.lon, props.inspect.lat),
        point: { pixelSize: 9, color: Color.fromCssColorString("#ffffff"), outlineColor: Color.fromCssColorString("#0b0c0e"), outlineWidth: 2 } }));
    }
    viewer.current?.scene.requestRender();
  }, [props.drawing, props.drawMode, props.inspect]);

  // ---------------------------------------------------------------- vector layers (regions, boundaries, changes)
  useEffect(() => {
    const v = viewer.current;
    if (!v) return;
    const want = new Map((props.vectors ?? []).map((x) => [x.key, x]));
    for (const [k, src] of vectorSources.current) {
      if (!want.has(k)) { v.dataSources.remove(src, true); vectorSources.current.delete(k); }
    }
    let cancelled = false;
    for (const spec of props.vectors ?? []) {
      if (vectorSources.current.has(spec.key)) continue;
      GeoJsonDataSource.load(spec.geojson, { clampToGround: true }).then((src) => {
        if (cancelled || !viewer.current) return;
        const outlines: Entity[] = [];
        for (const ent of [...src.entities.values]) {
          const raw = (ent.properties?.getValue() ?? {}) as Record<string, unknown>;
          const fill = (raw.__fill as string) ?? spec.fill;
          const stroke = (raw.__stroke as string) ?? spec.stroke;
          if (ent.polygon) {
            ent.polygon.material = new ColorMaterialProperty(Color.fromCssColorString(fill).withAlpha((raw.__alpha as number) ?? spec.fillAlpha));
            ent.polygon.outline = new ConstantProperty(false);
            const hier = ent.polygon.hierarchy?.getValue(v.clock.currentTime) as PolygonHierarchy | undefined;
            if (hier) outlines.push(new Entity({ polyline: { positions: [...hier.positions, hier.positions[0]], width: spec.width ?? 1.5,
              clampToGround: true, material: Color.fromCssColorString(stroke) } }));
          }
          const id = spec.pickId?.(raw) ?? null;
          if (id && ent.properties) { ent.properties.addProperty("__layer", spec.key); ent.properties.addProperty("__id", id); }
        }
        outlines.forEach((o) => src.entities.add(o));
        v.dataSources.add(src);
        vectorSources.current.set(spec.key, src);
        v.scene.requestRender();
      });
    }
    return () => { cancelled = true; };
  }, [props.vectors]);

  // ---------------------------------------------------------------- basemap (default = Cesium ion imagery with a token, else OSM)
  const basemapRef = useRef<Basemap>("default");
  useEffect(() => {
    const v = viewer.current;
    const want = props.basemap ?? "default";
    if (!v || want === basemapRef.current) return;
    const old = v.imageryLayers.get(0);
    let next: ImageryLayer | null = null;
    if (want === "esri") next = new ImageryLayer(new UrlTemplateImageryProvider({ url: ESRI_TILES, maximumLevel: 19, credit: new Credit(ESRI_ATTR, true) }));
    else if (want === "osm" || !ION_TOKEN) next = osmLayer();
    else next = ImageryLayer.fromWorldImagery({});
    v.imageryLayers.add(next, 0);
    if (old) v.imageryLayers.remove(old, true);
    basemapRef.current = want;
    v.scene.requestRender();
  }, [props.basemap]);

  // ---------------------------------------------------------------- camera
  useEffect(() => {
    const v = viewer.current;
    if (!v || !props.flyTo) return;
    const [w, s, e, n] = props.flyTo.bbox;
    const padX = (e - w) * 0.35, padY = (n - s) * 0.35;
    v.camera.flyTo({ destination: Rectangle.fromDegrees(w - padX, s - padY, e + padX, n + padY), duration: 1.6 });
  }, [props.flyTo?.seq]);

  useEffect(() => {
    const v = viewer.current;
    if (!v) return;
    v.scene.canvas.style.cursor = props.drawMode && props.drawMode !== "none" ? "crosshair" : "";
    v.scene.screenSpaceCameraController.enableTranslate = true;
  }, [props.drawMode]);

  return (
    <div className={props.className ?? "relative h-full w-full"}>
      <div ref={host} className="absolute inset-0" data-testid="globe" />
      <div ref={credits} className="tm-credits pointer-events-auto absolute bottom-1 left-2 z-10 max-w-[60%] truncate" />
    </div>
  );
}
