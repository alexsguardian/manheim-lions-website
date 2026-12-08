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

# Roads cars can use. Footpaths, tracks, cycleways etc. are left out.
ROAD_TYPES = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential",
              "living_street", "service", "trunk_link", "primary_link", "secondary_link", "tertiary_link"}

ways = {}
for f in ("ways.json", "local.json"):
    for w in json.load(open(f"{osm_dir}/{f}"))["elements"]:
        if w["tags"].get("highway") in ROAD_TYPES:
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
# The square is a divided road. Start/finish is on the westbound carriageway.
sq_ways = ways_named("Market Square")
sq_wb = list(next(w for w in sq_ways if w["nodes"][0] == sq_e)["nodes"])  # runs east -> west

# Start/finish line: on the westbound side, level with the point between
# Special Effects Hair Studio and State Farm Insurance.
SPECIAL_EFFECTS_HAIR = (-76.396046, 40.163668)
STATE_FARM = (-76.395805, 40.163715)
target = ((SPECIAL_EFFECTS_HAIR[0] + STATE_FARM[0]) / 2, (SPECIAL_EFFECTS_HAIR[1] + STATE_FARM[1]) / 2)


def project(p, a, b):
    """Closest point to p on segment a-b (lon/lat, flat-earth is fine at this scale)."""
    kx = math.cos(math.radians(40.16))
    ax, ay, bx, by, px, py = a[0] * kx, a[1], b[0] * kx, b[1], p[0] * kx, p[1]
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t), t


best = None
for i, (a, b) in enumerate(zip(sq_wb, sq_wb[1:])):
    pt, t = project(target, coord[a], coord[b])
    d = math.hypot((pt[0] - target[0]) * math.cos(math.radians(40.16)), pt[1] - target[1])
    if best is None or d < best[0]:
        best = (d, i, pt)
coord["_start"] = best[2]
sq_wb.insert(best[1] + 1, "_start")
start = "_start"

# Information point: the middle of the square, between its two center parking areas.
CENTER_PARKING = [(-76.396399, 40.163019), (-76.395615, 40.163507)]
sq_center = (sum(p[0] for p in CENTER_PARKING) / 2, sum(p[1] for p in CENTER_PARKING) / 2)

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
    ("Market Square", sq_wb[sq_wb.index(start):]),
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
    ("Market Square", sq_wb[sq_wb.index(start):][::-1]),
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
    if label != "Market Square":  # the whole square is added as its own feature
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
    if t.get("highway") == "service" and t.get("service") != "alley" and not t.get("name"):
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

NC, SC = "North Colebrook Road", "South Colebrook Road"
COLE = (NC, SC)


def past(chain, node, meters=300):
    """Cut a chain about `meters` beyond `node`."""
    acc, j = 0, chain.index(node)
    while j + 1 < len(chain) and acc < meters:
        acc += dist(chain[j], chain[j + 1])
        j += 1
    return chain[: j + 1]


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
auction_72 = junction("Auction Road", "Lancaster Road")
south = join(
    path(COLE, cole_mtjoy, cole_mill),
    path("Mill Road", cole_mill, mill_junction),
    path("Junction Road", mill_junction, junction_auction),
    path("Auction Road", junction_auction, auction_72),
)

# Open roads, each running a little past where the detours join them.
# Mt Joy Rd: from where Hossler Rd meets W High St (traffic is routed onto Mt Joy Rd
# there; the barricade itself is at Miller Dr), out past Colebrook Rd.
mtjoy_high = junction("Mount Joy Road", "Hossler Road")
mtjoy_far = min(nodes_of("Mount Joy Road"), key=lambda n: coord[n][1])
mtjoy_open = past(path("Mount Joy Road", mtjoy_high, mtjoy_far), cole_mtjoy)
RT72_SOUTH = ("South Main Street", "Lancaster Road")
rt72_far = min(nodes_of(*RT72_SOUTH), key=lambda n: coord[n][1])
rt72_south = past(path(RT72_SOUTH, sq_e, rt72_far), auction_72)

open_roads = {
    "Rt 72 (N Main St)": whole("North Main Street"),
    "Rt 72 (S Main St)": [rt72_south],
    "E High St": whole("East High Street"),
    "Mt Joy Rd": [mtjoy_open],
}


def bearing(a, b):
    (x1, y1), (x2, y2) = coord[a], coord[b]
    return round(math.degrees(math.atan2((x2 - x1) * math.cos(math.radians(y1)), y2 - y1)), 1)


def along(chain, meters):
    """Point about `meters` along a chain, plus the bearing there."""
    acc = 0
    for a, b in zip(chain, chain[1:]):
        d = dist(a, b)
        if acc + d >= meters:
            t = (meters - acc) / d if d else 0
            (x1, y1), (x2, y2) = coord[a], coord[b]
            return [round(x1 + (x2 - x1) * t, 6), round(y1 + (y2 - y1) * t, 6)], bearing(a, b)
        acc += d
    return lonlat([chain[-1]])[0], bearing(chain[-2], chain[-1])


def end_arrow(chain):
    """Arrow at the far end of a chain, pointing onward."""
    return lonlat([chain[-1]])[0], bearing(chain[-2], chain[-1])


def outer_end(chains, pick):
    """The chain end chosen by `pick`, as a chain running out to that end."""
    best = None
    for c in chains:
        for ordered in (c, c[::-1]):
            if best is None or pick(ordered[-1]) > pick(best[-1]):
                best = ordered
    return best


arrows = [
    ("open", *end_arrow(outer_end(whole("East High Street"), lambda n: coord[n][0]))),   # E High St, east
    ("open", *end_arrow(outer_end(whole("North Main Street"), lambda n: coord[n][1]))),  # Rt 72, north
    ("open", *end_arrow(rt72_south)),                                                     # Rt 72, south
    ("open", *end_arrow(mtjoy_open)),                                                     # Mt Joy Rd, southwest
    ("detour", *along(north, 80)),                                                        # Colebrook Rd, north
    ("detour", *along(south, 80)),                                                        # Colebrook Rd, south
]

features = []


def feat(kind, geom_type, coords, **props):
    features.append({"type": "Feature", "properties": {"kind": kind, **props}, "geometry": {"type": geom_type, "coordinates": coords}})


feat("route", "LineString", lonlat(route), name="Race route")
# Closure times.
ROUTE_HOURS = "8:00 AM until the race finishes"
SQUARE_HOURS = "6:00 AM to 11:00 AM"
square_nodes = {n for w in ways_named("Market Square") for n in w["nodes"]}

# Course streets: drawn under the route only for their names and popups (being on
# the route already means closed).
for label, segs in closed_by_street.items():
    feat("course", "MultiLineString", [lonlat(seg) for seg in segs], name=label, hours=ROUTE_HOURS)
# Label sits off-center so it doesn't cover the information marker.
feat("course", "LineString", lonlat([n for n in sq_wb if n != "_start"]), name="Market Square", labelAt=0.2,
     hours=SQUARE_HOURS)
# The eastbound side of the square isn't on the route but is closed too.
sq_eb = next(w for w in ways_named("Market Square") if w["nodes"][0] == sq_w)["nodes"]
feat("closed", "LineString", lonlat(sq_eb), name="Market Square (eastbound side)", hours=SQUARE_HOURS)
for label, segs in sorted(cutoff_multi.items()):
    feat("cutoff", "MultiLineString", [lonlat(seg) for seg in segs], name=label)
for label, segs in open_roads.items():
    feat("open", "MultiLineString", [lonlat(seg) for seg in segs], name=label)
feat("detour", "LineString", lonlat(north), name="Northbound detour", direction="north",
     description="From Mt Joy Rd: Colebrook Rd → Earhart Rd → Orchard Rd → Old Line Rd → W Colebrook St → Rt 72")
feat("detour", "LineString", lonlat(south), name="Southbound detour", direction="south",
     description="From Mt Joy Rd: Colebrook Rd → Mill Rd → Junction Rd → Auction Rd → Rt 72")
for kind, at, deg in arrows:
    feat("arrow", "Point", at, line=kind, bearing=deg)
for n in merged:
    feat("barricade", "Point", lonlat([n])[0], hours=SQUARE_HOURS if n in square_nodes else ROUTE_HOURS)

feat("start", "Point", lonlat([start])[0], name="Start / Finish", description="Market Square, westbound side")
feat("info", "Point", [round(sq_center[0], 6), round(sq_center[1], 6)], name="Information",
     description="Center of Market Square: announcements, awards, vendors and sponsor tables")
# Bank drive-throughs that empty onto the square are closed during the race.
for bank, lon, lat in (("Truist", -76.395595, 40.164007), ("Fulton Bank", -76.395015, 40.163392)):
    feat("closedspot", "Point", [lon, lat], name=f"{bank} drive-through",
         hours=SQUARE_HOURS)
feat("pickup", "Point", [-76.396929, 40.163051], name="Packet pickup & race-day registration",
     description="Trinity Evangelical Congregational Church, 48 Market Square")
# Water station: where the Crescent Dr entrance meets W High St on the course.
route_nodes = {n for _, seg in legs for n in seg}
crescent = {n for w in ways.values() if w["tags"].get("name") == "Crescent Drive" for n in w["nodes"]}
water = next(n for n in crescent if n in route_nodes)
feat("water", "Point", lonlat([water])[0], name="Water station", description="W High St at Crescent Dr")

PARKING = [
    ("A", "FL Schmidt", "236 South Cherry St.", "200", -76.3922415, 40.1571159),
    ("B", "Zion Evangelical Lutheran Church", "2 South Hazel St.", "100", -76.393073, 40.163957),
    ("C", "Salem United Methodist Church", "140 North Penn St.", "100+", -76.403845, 40.163551),
    ("D", "Manheim Central High School", "400 Adele Ave.", "200+", -76.3942, 40.171844),
    ("E", "Masonic Lodge 587", "30 South Linden St.", "50+", -76.392068, 40.165278),
    ("F", "Jubilee Ministries", "27 East Ferdinand St.", "40", -76.391394, 40.162495),
    ("G", "New Life Assemblies of God", "8 West Colebrook St.", "50", -76.399859, 40.167814),
    ("H", "Baron Elementary School", "123 Gramby St.", "50", -76.393966, 40.167103),
    ("I", "Borough Municipal Lot (Hart St.)", "Hart St. & West Danner Alley", "20", -76.396631, 40.163856),
    ("J", "Borough Municipal Lot (behind Subway)", "North Wolf St.", "40", -76.394428, 40.164767),
]
for letter, nm, addr, spaces, lon, lat in PARKING:
    feat("parking", "Point", [lon, lat], letter=letter, name=nm, description=addr, spaces=spaces)

json.dump({"type": "FeatureCollection", "features": features}, open(out_path, "w"), separators=(",", ":"))
print("route pts", len(route), "barricades", len(merged), "features", len(features))
print("cut off:", ", ".join(sorted(cutoff_multi)))
print("start", coord[start])
