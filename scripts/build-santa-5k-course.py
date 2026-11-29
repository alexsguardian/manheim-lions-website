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

# Streets cut off at both ends: every road or alley whose only ways out run
# through the closed course. Found by removing the course from the road graph
# and keeping the pieces that can no longer reach the edge of the map area.
# Service roads (business lots, alleys) count as ways out, so e.g. Snyder St
# isn't cut off: it can leave through the lot behind 102 S Heintzelman St.
CONNECT_SKIP = {"driveway", "parking_aisle", "drive-through"}
BBOX = (40.152, -76.413, 40.170, -76.387)


def in_bbox(n):
    lon, lat = coord[n]
    return BBOX[0] < lat < BBOX[2] and BBOX[1] < lon < BBOX[3]


adj = defaultdict(set)
for w in ways.values():
    if w["tags"].get("service") in CONNECT_SKIP:
        continue
    ns = w["nodes"]
    for u, v in zip(ns, ns[1:]):
        if u in closed_nodes or v in closed_nodes:
            continue
        adj[u].add(v)
        adj[v].add(u)
seen = set()
inner = set()
for s0 in list(adj):
    if s0 in seen:
        continue
    comp = {s0}
    stack = [s0]
    seen.add(s0)
    while stack:
        u = stack.pop()
        for v in adj[u]:
            if v not in seen:
                seen.add(v)
                comp.add(v)
                stack.append(v)
    if all(in_bbox(n) for n in comp):
        inner |= comp

ABBR = [("North ", "N "), ("South ", "S "), ("West ", "W "), ("East ", "E "), (" Street", " St"),
        (" Avenue", " Ave"), (" Drive", " Dr"), (" Lane", " Ln"), (" Road", " Rd"), (" Circle", " Cir")]


def short(n):
    for a, b in ABBR:
        n = n.replace(a, b)
    return n


cutoff_multi = defaultdict(list)
reachable = inner | closed_nodes
for w in ways.values():
    t = w["tags"]
    # Draw public streets and alleys only, not parking lots or park drives.
    if t.get("highway") == "service" and t.get("service") != "alley":
        continue
    label = short(t.get("name", "Alley"))
    # Keep the runs of this way that lie inside, ending where they meet the course.
    runs, chain = [], []
    for u, v in zip(w["nodes"], w["nodes"][1:]):
        if (u in inner or v in inner) and u in reachable and v in reachable:
            chain = chain + [v] if chain and chain[-1] == u else [u, v]
        else:
            runs.append(chain)
            chain = []
    runs.append(chain)
    cutoff_multi[label] += [r for r in runs if len(r) > 1]
cutoff_multi = {k: v for k, v in cutoff_multi.items() if v}

# Open roads.
mtjoy_high = junction("Mount Joy Road", "Hossler Road")
NC, SC = "North Colebrook Road", "South Colebrook Road"
COLE = (NC, SC)
# Hossler Rd from Mt Joy Rd west, about 300 m past the Colebrook Rd intersection.
hossler_cole = min(nodes_of("Hossler Road") & nodes_of(NC), key=lambda n: dist(n, mtjoy_high))
far = max(nodes_of("Hossler Road") & nodes_of(NC), key=lambda n: dist(n, mtjoy_high))
full = path("Hossler Road", mtjoy_high, far)
i = full.index(hossler_cole)
acc = 0
j = i
while j + 1 < len(full) and acc < 300:
    acc += dist(full[j], full[j + 1])
    j += 1
hossler_open = full[: j + 1]

open_roads = {
    "Rt 72 (N Main St)": whole("North Main Street"),
    "Rt 72 (S Main St)": whole("South Main Street"),
    "E High St": whole("East High Street"),
    "Hossler Rd": [hossler_open],
}

# Detours: both start where Mt Joy Rd meets Colebrook Rd.
cole_mtjoy = junction(COLE, "Mount Joy Road")
cole_mill = junction(SC, "Mill Road")
cole_earhart = junction(NC, "Earhart Road")
earhart_orchard = junction("Earhart Road", "Orchard Road")
orchard_oldline = junction("Orchard Road", "Old Line Road")
oldline_colebrook = junction("Old Line Road", "West Colebrook Street")
colebrook_main = junction("West Colebrook Street", "North Main Street")
north = join(
    path(COLE, cole_mtjoy, cole_earhart),
    path("Earhart Road", cole_earhart, earhart_orchard),
    path("Orchard Road", earhart_orchard, orchard_oldline),
    path("Old Line Road", orchard_oldline, oldline_colebrook),
    path("West Colebrook Street", oldline_colebrook, colebrook_main),
)
mill_junction = junction("Mill Road", "Junction Road")
junction_auction = junction("Junction Road", "Auction Road")
auction_ways = ways_named("Auction Road")
auction_end = max((n for w in auction_ways for n in w["nodes"]), key=lambda n: coord[n][0])
south = join(
    path(COLE, cole_mtjoy, cole_mill),
    path("Mill Road", cole_mill, mill_junction),
    path("Junction Road", mill_junction, junction_auction),
    path("Auction Road", junction_auction, auction_end),
)


def bearing(a, b):
    (x1, y1), (x2, y2) = coord[a], coord[b]
    return round(math.degrees(math.atan2((x2 - x1) * math.cos(math.radians(y1)), y2 - y1)), 1)


def along(chain, meters):
    """Node about `meters` along a chain, plus the bearing there."""
    acc = 0
    for a, b in zip(chain, chain[1:]):
        acc += dist(a, b)
        if acc >= meters:
            return b, bearing(a, b)
    return chain[-1], bearing(chain[-2], chain[-1])


def end_arrow(chains, pick):
    """Arrow at the extreme end (chosen by `pick`) of a set of chains, pointing outward."""
    best = None
    for c in chains:
        for end, prev in ((c[0], c[1]), (c[-1], c[-2])):
            if best is None or pick(end) > pick(best[0]):
                best = (end, prev)
    return best[0], bearing(best[1], best[0])


arrows = [
    ("open", *end_arrow(whole("East High Street"), lambda n: coord[n][0])),            # E High St, east
    ("open", *end_arrow(whole("North Main Street"), lambda n: coord[n][1])),           # Rt 72, north
    ("open", *end_arrow(whole("South Main Street"), lambda n: -coord[n][1])),          # Rt 72, south
    ("open", hossler_open[-1], bearing(hossler_open[-2], hossler_open[-1])),           # Hossler Rd, west
    ("detour", *along(north, 120)),                                                     # Colebrook Rd, north
    ("detour", *along(south, 120)),                                                     # Colebrook Rd, south
]

features = []


def feat(kind, geom_type, coords, **props):
    features.append({"type": "Feature", "properties": {"kind": kind, **props}, "geometry": {"type": geom_type, "coordinates": coords}})


feat("route", "LineString", lonlat(route), name="Race route")
for label, segs in closed_by_street.items():
    feat("closed", "MultiLineString", [lonlat(seg) for seg in segs], name=label)
feat("closed", "MultiLineString", [lonlat(w["nodes"]) for w in ways_named("Market Square")], name="Market Square")
for label, segs in sorted(cutoff_multi.items()):
    feat("cutoff", "MultiLineString", [lonlat(seg) for seg in segs], name=label)
for label, segs in open_roads.items():
    feat("open", "MultiLineString", [lonlat(seg) for seg in segs], name=label)
feat("detour", "LineString", lonlat(north), name="Northbound detour", direction="north",
     description="From Mt Joy Rd: Colebrook Rd → Earhart Rd → Orchard Rd → Old Line Rd → W Colebrook St → Rt 72")
feat("detour", "LineString", lonlat(south), name="Southbound detour", direction="south",
     description="From Mt Joy Rd: Colebrook Rd → Mill Rd → Junction Rd → Auction Rd → Rt 72")
for kind, n, deg in arrows:
    feat("arrow", "Point", lonlat([n])[0], line=kind, bearing=deg)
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
print("cut off:", ", ".join(sorted(cutoff_multi)))
print("start", coord[start])
