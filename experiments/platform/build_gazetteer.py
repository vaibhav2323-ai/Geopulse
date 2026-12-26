"""Builds terramind/data/places.sqlite and land_50m.geojson from geonamescache 3.0.2 (GeoNames, CC BY 4.0) and world-atlas 2.0.2 (Natural Earth, public domain).\nRun in a folder that holds the unpacked packages (x/geonamescache, package/)."""

import json, sqlite3, sys
from shapely.geometry import mapping, Polygon
from shapely.ops import unary_union

D = sys.argv[1] + "/"


def topo(path):
    t = json.load(open(path))
    sx, sy = t["transform"]["scale"]
    tx, ty = t["transform"]["translate"]
    arcs = []
    for a in t["arcs"]:
        x = y = 0
        o = []
        for dx, dy in a:
            x += dx
            y += dy
            o.append((x * sx + tx, y * sy + ty))
        arcs.append(o)

    def ring(r):
        o = []
        for i in r:
            p = arcs[i] if i >= 0 else arcs[~i][::-1]
            o += p if not o else p[1:]
        return o

    def geom(g):
        P = [g["arcs"]] if g["type"] == "Polygon" else g["arcs"] if g["type"] == "MultiPolygon" else []
        ps = [Polygon(ring(p[0]), [ring(h) for h in p[1:]]).buffer(0) for p in P if len(ring(p[0])) > 3]
        return unary_union(ps) if ps else None

    return t, geom


t, g = topo("package/land-50m.json")
L = unary_union([x for x in (g(q) for q in t["objects"]["land"]["geometries"]) if x])
json.dump(
    {
        "type": "Feature",
        "properties": {"source": "Natural Earth 1:50m land, public domain"},
        "geometry": mapping(L.simplify(0.005)),
    },
    open(D + "land_50m.geojson", "w"),
)
C = json.load(open("x/geonamescache/data/countries.json"))
byid = {str(v["isonumeric"]).zfill(3): v for v in C.values()}
feats = []
t, g = topo("package/countries-50m.json")
for q in t["objects"]["countries"]["geometries"]:
    x = g(q)
    if x is None:
        continue
    c = byid.get(str(q.get("id", "")).zfill(3))
    feats.append((q["properties"]["name"], c["iso"] if c else None, c["population"] if c else 0, x))
import os

p = D + "places.sqlite"
if os.path.exists(p):
    os.remove(p)
db = sqlite3.connect(p)
db.executescript("""CREATE TABLE places(id INTEGER PRIMARY KEY,name TEXT,ascii TEXT,kind TEXT,country TEXT,country_name TEXT,admin TEXT,lon REAL,lat REAL,population INTEGER,w REAL,s REAL,e REAL,n REAL,geometry TEXT);
CREATE VIRTUAL TABLE places_fts USING fts5(name,alt,content='',tokenize="unicode61 remove_diacritics 2",prefix='2 3');CREATE TABLE info(k TEXT,v TEXT);""")
i = 0


def add(name, asc, kind, cc, cn, adm, lon, lat, pop, b, geom, alt):
    global i
    i += 1
    db.execute(
        "INSERT INTO places VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (i, name, asc, kind, cc, cn, adm, lon, lat, pop, *b, geom),
    )
    db.execute("INSERT INTO places_fts(rowid,name,alt) VALUES(?,?,?)", (i, name, alt))


for name, iso, pop, x in feats:
    r = x.representative_point()
    add(
        name,
        name,
        "country",
        iso,
        name,
        None,
        r.x,
        r.y,
        pop,
        x.bounds,
        json.dumps(mapping(x.simplify(0.02)), separators=(",", ":")),
        (C[iso]["name"] if iso else ""),
    )
T = json.load(open("x/geonamescache/data/cities500.json"))
st = json.load(open("x/geonamescache/data/us_states.json"))
for c in T.values():
    pop = c["population"]
    km = 1.5 + (pop / 3000) ** 0.5 * 0.6
    km = min(km, 30)
    import math

    dy = km / 110.57
    dx = dy / max(0.1, math.cos(math.radians(c["latitude"])))
    alt = " ".join(a for a in c.get("alternatenames", []) if a)[:400]
    adm = st.get(c["admin1code"], {}).get("name") if c["countrycode"] == "US" else None
    add(
        c["name"],
        None,
        "city" if pop >= 15000 else "town",
        c["countrycode"],
        C.get(c["countrycode"], {}).get("name"),
        adm,
        c["longitude"],
        c["latitude"],
        pop,
        (c["longitude"] - dx, c["latitude"] - dy, c["longitude"] + dx, c["latitude"] + dy),
        None,
        alt,
    )
db.execute(
    "INSERT INTO info VALUES('source','GeoNames cities500 (CC BY 4.0) and Natural Earth 1:50m countries (public domain)')"
)
db.execute("CREATE INDEX i1 ON places(lat,lon)")
db.commit()
db.execute("VACUUM")
print(i, len(feats))
