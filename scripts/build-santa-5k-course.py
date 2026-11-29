"""Build src/data/santa-5k-course.json (the interactive course map data).

Street shapes come from OpenStreetMap via the Overpass API. Download two files
into a scratch folder first:

  ways.json  - named roads around Manheim (course, cut-off streets, detours):
    [out:json][timeout:90];way["highway"]["name"](40.12,-76.46,40.21,-76.35);out geom;

  local.json - every road and alley near the course (for barricade points):
    [out:json][timeout:90];
    way["highway"~"^(primary|secondary|tertiary|trunk|residential|unclassified|service|living_street)$"]
      (40.152,-76.413,40.170,-76.387);out geom;

  e.g. curl -s --data-urlencode 'data=<query>' https://overpass-api.de/api/interpreter -o ways.json

Then run:  python3 -I scripts/build-santa-5k-course.py <scratch_dir> src/data/santa-5k-course.json

To change the course, edit the `legs`, `cutoff`, detour and PARKING sections below.
"""
import heapq
import json
import math
import sys
from collections import defaultdict

osm_dir, out_path = sys.argv[1], sys.argv[2]

ways = {}
for f in ("ways.json", "local.json"):
    for w in json.load(open(f"{osm_dir}/{f}"))["elements"]:
        ways[w["id"]] = w

coord = {}
for w in ways.values():
    for nid, g in zip(w["nodes"], w["geometry"]):
        coord[nid] = (g["lon"], g["lat"])


def name(w):
    return w["tags"].get("name", "")


def dist(a, b):
    (x1, y1), (x2, y2) = coord[a], coord[b]
    kx = 111320 * math.cos(math.radians(40.16))
    return math.hypot((x1 - x2) * kx, (y1 - y2) * 110540)


def ways_named(*names):
    return [w for w in ways.values() if name(w) in names]


def nodes_of(*names):
    s = set()
    for w in ways_named(*names):
        s.update(w["nodes"])
    return s


def junction(a, b):
    """A node shared by streets a and b (a/b may be tuples of names)."""
    a = (a,) if isinstance(a, str) else a
    b = (b,) if isinstance(b, str) else b
    s = nodes_of(*a) & nodes_of(*b)
    if not s:
        raise SystemExit(f"no junction {a} x {b}")
    return sorted(s)[0]


def path(names, start, end):
    names = (names,) if isinstance(names, str) else names
    adj = defaultdict(list)
    for w in ways_named(*names):
        ns = w["nodes"]
        for u, v in zip(ns, ns[1:]):
            adj[u].append(v)
            adj[v].append(u)
    best = {start: 0}
    prev = {}
    q = [(0, start)]
    while q:
        d, u = heapq.heappop(q)
        if u == end:
            break
        if d > best[u]:
            continue
        for v in adj[u]:
            nd = d + dist(u, v)
            if nd < best.get(v, 1e18):
                best[v] = nd
                prev[v] = u
                heapq.heappush(q, (nd, v))
    if end not in best:
        raise SystemExit(f"no path on {names} {start}->{end}")
    out = [end]
    while out[-1] != start:
        out.append(prev[out[-1]])
    return out[::-1]


def whole(*names):
    """Every edge of the named streets, as a list of node chains."""
    return [list(w["nodes"]) for w in ways_named(*names)]


def crescent_loop():
    ws = ways_named("Crescent Drive")
    loop = next(w for w in ws if w["nodes"][0] == w["nodes"][-1])
    conn = next(w for w in ws if w is not loop)
    j = (set(conn["nodes"]) & set(loop["nodes"])).pop()
    hi = (set(conn["nodes"]) & nodes_of("West High Street")).pop()
    ring = loop["nodes"][:-1]
    i = ring.index(j)
    ring = ring[i:] + ring[:i]
    # Clockwise on the map: leaving the junction heading east along the top.
    if coord[ring[1]][0] < coord[ring[-1]][0]:
        ring = [ring[0]] + ring[1:][::-1]
    spur = path("Crescent Drive", hi, j)
    return hi, spur + ring[1:] + [j] + spur[::-1][1:]


def lonlat(ns):
    return [[round(coord[n][0], 6), round(coord[n][1], 6)] for n in ns]


def join(*segs):
    out = []
    for s in segs:
        out += s if not out else s[1:]
    return out


HIGH = "West High Street"
sq_w = junction("Market Square", "North Charlotte Street")
sq_e = junction("Market Square", "North Main Street")
sq = path("Market Square", sq_e, sq_w)
start = sq[len(sq) // 2]

ferd_charlotte = junction("South Charlotte Street", "West Ferdinand Street")
ferd_heintz = junction("West Ferdinand Street", "South Heintzelman Street")
heintz_high = junction("South Heintzelman Street", HIGH)
cres_high, cres = crescent_loop()
miller_high = junction("Miller Drive", HIGH)
miller_lor = junction("Miller Drive", "Lorraine Avenue")
lor_meadow = junction("Lorraine Avenue", "Meadow Lane")
meadow_high = junction("Meadow Lane", HIGH)
fulton_high = junction("North Fulton Street", HIGH)
fulton_gramby = junction("North Fulton Street", "West Gramby Street")
gramby_charlotte = junction("West Gramby Street", "North Charlotte Street")

legs = [
    ("Market Square", path("Market Square", start, sq_w)),
    ("S Charlotte St", path(("South Charlotte Street", "North Charlotte Street", "Market Square", HIGH), sq_w, ferd_charlotte)),
    ("W Ferdinand St", path("West Ferdinand Street", ferd_charlotte, ferd_heintz)),
    ("S Heintzelman St", path("South Heintzelman Street", ferd_heintz, heintz_high)),
    ("W High St", path(HIGH, heintz_high, cres_high)),
    ("Crescent Dr", cres),
    ("W High St", path(HIGH, cres_high, miller_high)),
    ("Miller Dr", path("Miller Drive", miller_high, miller_lor)),
    ("Lorraine Ave", path("Lorraine Avenue", miller_lor, lor_meadow)),
    ("Meadow Ln", path("Meadow Lane", lor_meadow, meadow_high)),
    ("W High St", path(HIGH, meadow_high, fulton_high)),
    ("N Fulton St", path("North Fulton Street", fulton_high, fulton_gramby)),
    ("W Gramby St", path("West Gramby Street", fulton_gramby, gramby_charlotte)),
    ("N Charlotte St", path(("North Charlotte Street", "Market Square", HIGH), gramby_charlotte, sq_w)),
    ("Market Square", path("Market Square", sq_w, start)),
]
route = join(*[seg for _, seg in legs])

# Closed roads: the course legs plus the whole square up to Main St.
closed_chains = [seg for _, seg in legs] + [sq]
closed_edges = set()
for c in closed_chains:
    for u, v in zip(c, c[1:]):
        closed_edges.add(frozenset((u, v)))
# The square is a divided road: close both carriageways.
for w in ways_named("Market Square"):
    ns = w["nodes"]
    closed_chains.append(ns)
    for u, v in zip(ns, ns[1:]):
        closed_edges.add(frozenset((u, v)))

closed_by_street = defaultdict(list)
for label, seg in legs:
    closed_by_street[label].append(seg)

# Barricades: wherever a public road or alley meets the closed course.
SKIP_SERVICE = {"driveway", "parking_aisle", "drive-through"}


def is_public(w):
    t = w["tags"]
    if t.get("highway") == "service":
        return t.get("service") == "alley" or bool(t.get("name"))
    return True


closed_nodes = {n for e in closed_edges for n in e}
barricades = []
for w in ways.values():
    if not is_public(w) or w["tags"].get("service") in SKIP_SERVICE:
        continue
    ns = w["nodes"]
    for i, n in enumerate(ns):
        if n not in closed_nodes:
            continue
        nbrs = ns[max(i - 1, 0):i] + ns[i + 1:i + 2]
        if any(frozenset((n, m)) not in closed_edges for m in nbrs):
            if n not in (sq_e,):
                barricades.append(n)
# Merge points closer than 20 m (divided roads, offset corners).
merged = []
for n in barricades:
    if all(dist(n, m) > 20 for m in merged):
        merged.append(n)

# Streets cut off at both ends.
gramby = "West Gramby Street"
ferd = "West Ferdinand Street"
cutoff = {
    "N Grant St": path("North Grant Street", junction("North Grant Street", gramby), junction("North Grant Street", HIGH)),
    "S Grant St": path("South Grant Street", junction("South Grant Street", HIGH), junction("South Grant Street", ferd)),
    "N Penn St": path("North Penn Street", junction("North Penn Street", gramby), junction("North Penn Street", HIGH)),
    "S Penn St": path("South Penn Street", junction("South Penn Street", HIGH), junction("South Penn Street", ferd)),
    "S Fulton St": path("South Fulton Street", junction("South Fulton Street", HIGH), junction("South Fulton Street", ferd)),
}
cutoff_multi = {k: [v] for k, v in cutoff.items()}
cutoff_multi["Snyder St"] = whole("Snyder Street")
cutoff_multi["Frederick Cir"] = whole("Frederick Circle")

# Open through-roads on the east side of the square.
open_roads = {
    "Rt 72 (N Main St)": whole("North Main Street"),
    "Rt 72 (S Main St)": whole("South Main Street"),
    "E High St": whole("East High Street"),
}

# Detours.
NC, SC = "North Colebrook Road", "South Colebrook Road"
COLE = (NC, SC)
cole_mill = junction(SC, "Mill Road")
cole_earhart = junction(NC, "Earhart Road")
earhart_orchard = junction("Earhart Road", "Orchard Road")
orchard_oldline = junction("Orchard Road", "Old Line Road")
oldline_end = junction("Old Line Road", "West Colebrook Street")
north = join(
    path(COLE, cole_mill, cole_earhart),
    path("Earhart Road", cole_earhart, earhart_orchard),
    path("Orchard Road", earhart_orchard, orchard_oldline),
    path("Old Line Road", orchard_oldline, oldline_end),
)
mill_junction = junction("Mill Road", "Junction Road")
junction_auction = junction("Junction Road", "Auction Road")
auction_ways = ways_named("Auction Road")
auction_end = max((n for w in auction_ways for n in w["nodes"]), key=lambda n: coord[n][0])
south = join(
    path(COLE, cole_earhart, cole_mill),
    path("Mill Road", cole_mill, mill_junction),
    path("Junction Road", mill_junction, junction_auction),
    path("Auction Road", junction_auction, auction_end),
)

features = []


def feat(kind, geom_type, coords, **props):
    features.append({"type": "Feature", "properties": {"kind": kind, **props}, "geometry": {"type": geom_type, "coordinates": coords}})


feat("route", "LineString", lonlat(route), name="Race route")
for label, segs in closed_by_street.items():
    feat("closed", "MultiLineString", [lonlat(s) for s in segs], name=label)
feat("closed", "MultiLineString", [lonlat(w["nodes"]) for w in ways_named("Market Square")], name="Market Square")
for label, segs in cutoff_multi.items():
    feat("cutoff", "MultiLineString", [lonlat(s) for s in segs], name=label)
for label, segs in open_roads.items():
    feat("open", "MultiLineString", [lonlat(s) for s in segs], name=label)
feat("detour", "LineString", lonlat(north), name="Northbound detour", direction="north",
     description="Colebrook Rd → Earhart Rd → Orchard Rd → Old Line Rd")
feat("detour", "LineString", lonlat(south), name="Southbound detour", direction="south",
     description="Colebrook Rd → Mill Rd → Junction Rd → Auction Rd → Rt 72")
for n in merged:
    feat("barricade", "Point", lonlat([n])[0])

feat("start", "Point", lonlat([start])[0], name="Start / Finish", description="Market Square")
feat("pickup", "Point", [-76.396929, 40.163051], name="Packet pickup & race-day registration",
     description="Trinity Evangelical Congregational Church, 48 Market Square")
# Water station: the point on W High St closest to the middle of Logan Park.
park = (-76.4035315, 40.15644)
coord["_park"] = park
high_nodes = [n for _, seg in legs if True for n in seg]
water = min(high_nodes, key=lambda n: dist(n, "_park"))
feat("water", "Point", lonlat([water])[0], name="Water station", description="W High St at Logan Park")

PARKING = [
    ("A", "FL Schmidt", "236 South Cherry St.", "200", -76.3922415, 40.1571159),
    ("B", "Zion Evangelical Lutheran Church", "2 South Hazel St.", "100", -76.3934493, 40.1644989),
    ("C", "Salem United Methodist Church", "140 North Penn St.", "100+", -76.4026596, 40.1629538),
    ("D", "Manheim Central High School", "400 Adele Ave.", "200+", -76.392814, 40.170189),
    ("E", "Masonic Lodge 587", "30 South Linden St.", "50+", -76.391449, 40.165053),
    ("F", "Jubilee Ministries", "27 East Ferdinand St.", "40", -76.392045, 40.162378),
    ("G", "New Life Assemblies of God", "8 West Colebrook St.", "50", -76.3996527, 40.167847),
    ("H", "Baron Elementary School", "123 Gramby St.", "50", -76.3951649, 40.1669053),
    ("I", "St Paul's UCC Church", "50 North Main St.", "100", -76.3966625, 40.1647842),
    ("J", "Borough Municipal Lot (behind Subway)", "North Wolf St.", "40", -76.3964408, 40.1662748),
]
for letter, nm, addr, spaces, lon, lat in PARKING:
    feat("parking", "Point", [lon, lat], letter=letter, name=nm, description=addr, spaces=spaces)

json.dump({"type": "FeatureCollection", "features": features}, open(out_path, "w"), separators=(",", ":"))
print("route pts", len(route), "barricades", len(merged), "features", len(features))
print("start", coord[start])
