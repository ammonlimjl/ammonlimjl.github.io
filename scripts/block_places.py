"""What is around each HDB block: schools, amenities, and what the land nearby is zoned for.

Sources: URA Master Plan 2025 (with amendments), HDB, NEA, ECDA and MOE data from data.gov.sg; school grounds, shops, parks
and other buildings from OpenStreetMap (ODbL, credited on the page). Trimmed copies are kept in the cache folder.
All geometry is in metres from a fixed point in Punggol, which is accurate to well under 0.1% across the two towns.
"""
import csv, io, json, math, pathlib, re, time, urllib.parse, urllib.request

ORIGIN, KX, KY = (103.9, 1.4), 111320 * math.cos(math.radians(1.4)), 110574
BOX = (1.350, 103.850, 1.440, 103.955)  # south, west, north, east: both towns plus 2 km around them
LAND_USE, URA_BUILDINGS = 'd_7a03324bed531cdff76a16239b0e84e1', 'd_15dd877587e74558f4ca31e7b3fdcc09'
HAWKERS, CENTRES, CARPARKS, SCHOOLS = ('d_4a086da0a5553be1d89383cd90d07ecd', 'd_696c994c50745b079b3684f0e90ffc53',
                                       'd_23f946fa557947f93a8043bbef41dd09', 'd_688b934f82c1059ed0a6993d2a829089')
OVERPASS = ['https://maps.mail.ru/osm/tools/overpass/api/interpreter', 'https://overpass.private.coffee/api/interpreter',
            'https://overpass-api.de/api/interpreter']
OSM = {'schools': 'way["amenity"="school"]{b};relation["amenity"="school"]{b};',
       'buildings': 'way["building"]{b};relation["building"]{b};way["landuse"="construction"]{b};',
       'shops': 'nwr["shop"~"^(supermarket|mall)$"]{b};',
       'parks': 'way["leisure"="park"]["name"]{b};relation["leisure"="park"]["name"]{b};'}
# Schools OpenStreetMap has no grounds for: a point inside, used to find the school's plot on the Master Plan
EXTRA_SCHOOLS = {'XINMIN': ('Xinmin Primary', 1.3714, 103.88318)}
# Zones where a building can go up on an empty plot, and how each one reads on the page
BUILDABLE = {'RESIDENTIAL': 'Homes', 'RESIDENTIAL WITH COMMERCIAL AT 1ST STOREY': 'Homes with shops below',
             'COMMERCIAL & RESIDENTIAL': 'Shops and homes', 'COMMERCIAL': 'Shops or offices', 'WHITE': 'Mixed use (white site)',
             'HOTEL': 'Hotel', 'RESERVE SITE': 'Reserve site (use not decided yet)', 'BUSINESS 1': 'Light industry', 'BUSINESS 2': 'Industry',
             'BUSINESS PARK': 'Business park', 'CIVIC & COMMUNITY INSTITUTION': 'Community use', 'EDUCATIONAL INSTITUTION': 'School',
             'PLACE OF WORSHIP': 'Place of worship', 'HEALTH & MEDICAL CARE': 'Healthcare', 'UTILITY': 'Utilities', 'TRANSPORT FACILITIES': 'Transport use'}
GREEN = ('PARK', 'OPEN SPACE', 'SPORTS & RECREATION', 'BEACH AREA', 'AGRICULTURE')
COMPASS = ['north', 'north-east', 'east', 'south-east', 'south', 'south-west', 'west', 'north-west']


def xy(lon, lat):
    return ((lon - ORIGIN[0]) * KX, (lat - ORIGIN[1]) * KY)


def outer_rings(geom):
    polys = [geom['coordinates']] if geom['type'] == 'Polygon' else geom['coordinates']
    return [[xy(p[0], p[1]) for p in poly[0]] for poly in polys]


def area(r):
    return abs(sum(r[i - 1][0] * r[i][1] - r[i][0] * r[i - 1][1] for i in range(len(r)))) / 2


def perimeter(r):
    return sum(math.dist(r[i - 1], r[i]) for i in range(len(r)))


def centre(r):
    return sum(p[0] for p in r) / len(r), sum(p[1] for p in r) / len(r)


def box(r):
    return min(p[0] for p in r), min(p[1] for p in r), max(p[0] for p in r), max(p[1] for p in r)


def inside(p, r):
    c = False
    for i in range(len(r)):
        a, b = r[i], r[i - 1]
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]:
            c = not c
    return c


def to_segment(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def gap(A, B):
    """Shortest distance between two outlines (0 if they overlap)."""
    if inside(A[0], B) or inside(B[0], A):
        return 0
    return min(min(to_segment(p, B[i - 1], B[i]) for p in A for i in range(len(B))),
               min(to_segment(p, A[i - 1], A[i]) for p in B for i in range(len(A))))


def bearing(a, b):
    return math.atan2(b[0] - a[0], b[1] - a[1])


def compass(a, b):
    return COMPASS[round(math.degrees(bearing(a, b)) / 45) % 8]


# ─── Downloads ────────────────────────────────────────────────────────────────
def _get(url, data=None, timeout=200):
    return urllib.request.urlopen(urllib.request.Request(url, data=data, headers={'User-Agent': 'python-open-data/1.0'}), timeout=timeout).read()


def dataset(dataset_id, tries=6):
    for i in range(tries):
        try:
            return _get(json.loads(_get(f'https://api-open.data.gov.sg/v1/public/api/datasets/{dataset_id}/poll-download', timeout=30))['data']['url'])
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(7 * (i + 1))


def _in_box(geom):
    c = geom['coordinates']
    while not isinstance(c[0], (int, float)):
        c = c[0]
    return BOX[0] <= c[1] <= BOX[2] and BOX[1] <= c[0] <= BOX[3]


def cached(path, make):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(make()))
    return json.loads(path.read_text())


def geo_features(dataset_id):
    return [{'p': f['properties'], 'g': f['geometry']} for f in json.loads(dataset(dataset_id))['features'] if f['geometry'] and _in_box(f['geometry'])]


def rows(dataset_id):
    return list(csv.DictReader(io.StringIO(dataset(dataset_id).decode('utf-8-sig'))))


def overpass(name):
    """One layer from OpenStreetMap. Buildings are fetched in tiles, because the whole area is too much for one request."""
    rows, cols = (3, 3) if name == 'buildings' else (1, 1)
    south, west, north, east = BOX
    found = {}
    for i in range(rows):
        for j in range(cols):
            tile = (south + (north - south) * i / rows, west + (east - west) * j / cols, south + (north - south) * (i + 1) / rows, west + (east - west) * (j + 1) / cols)
            for el in _overpass_tile(name, tile, allow_empty=rows > 1):
                found[(el['type'], el['id'])] = el
    return list(found.values())


def _overpass_tile(name, tile, allow_empty):
    q = f'[out:json][timeout:120];({OSM[name].replace("{b}", "(" + ",".join(f"{v:.5f}" for v in tile) + ")")});out geom tags;'
    for i in range(9):
        try:
            d = json.loads(_get(OVERPASS[i % len(OVERPASS)], urllib.parse.urlencode({'data': q}).encode(), timeout=130))
            if (d['elements'] or allow_empty) and 'remark' not in d:
                return d['elements']
        except Exception:
            pass
        time.sleep(4)
    raise RuntimeError(f'OpenStreetMap did not answer for {name}')


def osm_rings(el):
    if el.get('geometry'):
        return [[xy(p['lon'], p['lat']) for p in el['geometry']]]
    at = el if 'lat' in el else el.get('center')
    if at:
        return [[xy(at['lon'], at['lat'])]]
    return [[xy(p['lon'], p['lat']) for p in m['geometry']] for m in el.get('members', []) if m.get('geometry') and m.get('role') != 'inner']


class Grid:
    """Outlines by 250 m square, so each page only looks at what is close to it."""
    def __init__(self, items, box_of):
        self.cells = {}
        for it in items:
            b = box_of(it)
            for i in range(int(b[0] // 250), int(b[2] // 250) + 1):
                for j in range(int(b[1] // 250), int(b[3] // 250) + 1):
                    self.cells.setdefault((i, j), []).append((it, b))

    def within(self, view):
        seen, out = set(), []
        for i in range(int(view[0] // 250), int(view[2] // 250) + 1):
            for j in range(int(view[1] // 250), int(view[3] // 250) + 1):
                for it, b in self.cells.get((i, j), ()):
                    if id(it) not in seen and b[0] < view[2] and b[2] > view[0] and b[1] < view[3] and b[3] > view[1]:
                        seen.add(id(it))
                        out.append(it)
        return out


# ─── Around a block ───────────────────────────────────────────────────────────
norm = lambda s: re.sub(r'[^A-Z]', '', re.sub(r'\b(PRIMARY|SCHOOL|THE)\b', '', s.upper()))


class Places:
    def __init__(self, cache, hdb):
        """hdb: {(block, postal code): outline ring}"""
        d = cache / 'places'
        self.zones = [(f['p'], r, box(r)) for f in cached(d / 'land-use.json', lambda: geo_features(LAND_USE)) for r in outer_rings(f['g'])]
        self.hdb = [(r, box(r)) for r in hdb.values()]
        ura = [r for f in cached(d / 'ura-buildings.json', lambda: geo_features(URA_BUILDINGS)) for r in outer_rings(f['g'])]
        osm = cached(d / 'osm-buildings.json', lambda: overpass('buildings'))
        self.building_sources = {'hdb': self.hdb, 'ura': [(r, box(r)) for r in ura],
                                 'osm': [(r, box(r)) for el in osm if el['tags'].get('building') for r in osm_rings(el) if len(r) > 3]}
        self.works = [(r, box(r)) for el in osm if el['tags'].get('landuse') == 'construction' for r in osm_rings(el) if len(r) > 3]

        # Plots I have looked at on aerial and satellite images, with what is there now
        checked = json.loads((pathlib.Path(__file__).parent / 'block_plots.json').read_text())
        self.seen = [{**s, 'xy': xy(s['at'][1], s['at'][0])} for s in checked['plots']]
        # Building sites I have confirmed on satellite images; the outlines are OpenStreetMap's
        sites = {w['osm']: w for w in checked['works']}
        self.sites = [(r, box(r), sites[el['id']]) for el in osm if el['id'] in sites for r in osm_rings(el) if len(r) > 3]
        # OpenStreetMap has no buildings inside some schools, so any named school counts as built
        del osm, ura
        campuses = [r for el in cached(d / 'osm-schools.json', lambda: overpass('schools')) if el['tags'].get('name') for r in osm_rings(el) if len(r) > 3]

        self.zone_grid = Grid(self.zones, lambda z: z[2])
        self.source_grids = {n: Grid(src, lambda s: s[1]) for n, src in self.building_sources.items()}
        # Buildings to draw: OpenStreetMap's outlines, plus any HDB block it does not have
        drawn = [s for s in self.building_sources['osm'] if area(s[0]) >= 25]
        osm_grid = self.source_grids['osm']
        drawn += [(r, b) for r, b in self.hdb if not any(inside(centre(r), o[0]) or inside(centre(o[0]), r) for o in osm_grid.within(b))]
        self.drawn = Grid(drawn, lambda s: s[1])
        # Plots zoned for building with next to nothing on them
        self.open_plots = []
        for z in self.zones:
            p, ring, b = z
            a = area(ring) if p['LU_DESC'] in BUILDABLE else 0
            if a >= 2000 and 4 * math.pi * a / perimeter(ring) ** 2 > .12 and self._covered(ring, b) < .03:
                seen = next((s for s in self.seen if inside(s['xy'], ring)), None)
                school = p['LU_DESC'] == 'EDUCATIONAL INSTITUTION' and any(inside(centre(r), ring) or inside(centre(ring), r) for r in campuses)
                if not school and (not seen or seen['state'] != 'built'):
                    self.open_plots.append({'zone_item': z, 'zone': p['LU_DESC'], 'use': BUILDABLE[p['LU_DESC']], 'ratio': p['GPR'], 'area': a, 'ring': ring, 'seen': seen,
                                            'works': sum(area(r) for r, w in self.works if inside(centre(r), ring)) > .2 * a})

        self.schools = {}
        official = {norm(r['school_name']): r for r in cached(d / 'schools.json', lambda: rows(SCHOOLS))
                    if r['mainlevel_code'] == 'PRIMARY' or 'P1' in r['mainlevel_code']}
        for el in cached(d / 'osm-schools.json', lambda: overpass('schools')):
            n = el['tags'].get('name', '')
            if norm(n) in official and 'Secondary' not in n:
                self.schools.setdefault(norm(n), [re.sub(r' School$', '', n) if n.endswith('Primary School') else n, []])[1].extend(osm_rings(el))
        for key, (n, lat, lon) in EXTRA_SCHOOLS.items():
            plot = next((r for p, r, _ in self.zones if p['LU_DESC'] == 'EDUCATIONAL INSTITUTION' and inside(xy(lon, lat), r)), None)
            if key in official and key not in self.schools and plot:
                self.schools[key] = [n, [plot]]
        self.missing_schools = [r['school_name'] for k, r in official.items() if k not in self.schools and r['dgp_code'] in ('PUNGGOL', 'SENG KANG', 'SENGKANG', 'HOUGANG', 'SERANGOON', 'ANG MO KIO', 'PASIR RIS')]

        at_postal = {pc: centre(r) for (_, pc), r in hdb.items()}
        self.preschools = [(r['postal_code'], at_postal[r['postal_code']]) for r in cached(d / 'preschools.json', lambda: rows(CENTRES))
                           if r['postal_code'] in at_postal and r.get('estimated_commencement_quarter', 'na') in ('', 'na')]
        self.hawkers = [(f['p']['NAME'], xy(*f['g']['coordinates'][:2])) for f in cached(d / 'hawkers.json', lambda: geo_features(HAWKERS))
                        if f['p']['STATUS'].startswith('Existing')]
        self.carparks = [(r, ((float(r['x_coord']) - 28001.642) + (103.833333 - ORIGIN[0]) * KX, (float(r['y_coord']) - 38744.572) + (1.366666 - ORIGIN[1]) * KY))
                         for r in cached(d / 'carparks.json', lambda: rows(CARPARKS))]
        shops = cached(d / 'osm-shops.json', lambda: overpass('shops'))
        brand = lambda n: re.sub(r'^(Sheng Siong|Giant) Supermarket$', r'\1', re.sub(r'^Fair[Pp]rice', 'FairPrice', re.sub(r'\s*[\u4e00-\u9fff]+', '', n)))
        self.supermarkets = [(brand(el['tags']['name']), osm_rings(el)) for el in shops
                             if el['tags'].get('name') and el['tags']['shop'] == 'supermarket' and not re.search('Wholefoods|^Norman$', el['tags']['name'])]
        self.malls = [(el['tags']['name'], osm_rings(el)) for el in shops if el['tags'].get('name') and el['tags']['shop'] == 'mall']
        skip = re.compile(r'playground|exercise|heritage tree|marquee|campus|common green|guardhouse|^neighbourhood park$|connector|butterfly|my waterway@|punggol point park', re.I)  # Punggol Point Park is closed for works until late 2027
        self.parks = [(el['tags']['name'], osm_rings(el)) for el in cached(d / 'osm-parks.json', lambda: overpass('parks')) if not skip.search(el['tags']['name'])]

    def primary_schools(self, home):
        here, out = centre(home), []
        for name, rs in self.schools.values():
            rs = [r for r in rs if len(r) > 2]
            if not rs or min(math.dist(here, p) for r in rs for p in r) > 2400:
                continue
            best = min(rs, key=lambda r: gap(home, r))
            d = gap(home, best)
            if d <= 2000:
                out.append((name, round(d / 10) * 10, bearing(here, centre(best))))
        return sorted(out, key=lambda s: s[1])

    @staticmethod
    def _nearest(home, items, n, within):
        here = centre(home)
        best = {}
        for name, rs in items:
            rs = [r for r in rs if r] if isinstance(rs, list) else [[rs]]
            if not rs:
                continue
            near = min(math.dist(here, p) for r in rs for p in r)
            if near > within + 250:
                continue
            d = min(gap(home, r) if len(r) > 2 else min(to_segment(r[0], home[i - 1], home[i]) for i in range(len(home))) for r in rs)
            if d <= within and d < best.get(name, 1e9):
                best[name] = d
        return sorted(((round(d / 10) * 10, name) for name, d in best.items()))[:n]

    def nearby(self, home):
        return {'supermarkets': self._nearest(home, self.supermarkets, 2, 1000), 'malls': self._nearest(home, self.malls, 1, 1500),
                'hawkers': self._nearest(home, self.hawkers, 1, 2500), 'parks': self._nearest(home, self.parks, 2, 1500),
                'preschools': self._nearest(home, [(f'{n}|{i}', at) for i, (n, at) in enumerate(self.preschools)], 99, 500)}

    def carpark(self, home):
        here = centre(home)
        r, at = min(self.carparks, key=lambda c: math.dist(c[1], here))
        d = min(to_segment(at, home[i - 1], home[i]) for i in range(len(home)))
        return r, round(d / 10) * 10

    def _covered(self, ring, bx):
        """Share of a plot covered by buildings, from whichever source shows the most."""
        best = 0
        for src in self.source_grids.values():
            got = sum(area(r) for r, b in src.within(bx) if sum(inside(p, ring) for p in r) * 2 > len(r))
            best = max(best, got)
        return best / area(ring)

    def land(self, home, reach=300, view_reach=400):
        """Plots around a block for the map, and the ones within reach that could be built on."""
        here = centre(home)
        view = (here[0] - view_reach, here[1] - view_reach, here[0] + view_reach, here[1] + view_reach)
        rel = lambda r: [(p[0] - here[0], p[1] - here[1]) for p in r]
        found = []
        for x in self.open_plots:
            b = x['zone_item'][2]
            if b[0] < here[0] + reach + 250 and b[2] > here[0] - reach - 250 and b[1] < here[1] + reach + 250 and b[3] > here[1] - reach - 250:
                d = gap(home, x['ring'])
                if 0 < d <= reach:
                    found.append((round(d / 10) * 10, {**x, 'dir': compass(here, centre(x['ring']))}))
        found = sorted(found, key=lambda f: f[0])
        number = {id(x['zone_item']): i for i, (_, x) in enumerate(found, 1)}
        plots = []
        for z in self.zone_grid.within(view):
            use = z[0]['LU_DESC']
            if use == 'ROAD':
                continue
            kind = ('water' if use == 'WATERBODY' else 'green' if use in GREEN else 'school' if use == 'EDUCATIONAL INSTITUTION'
                    else 'homes' if 'RESIDENTIAL' in use else 'other')
            plots.append((rel(z[1]), kind, number.get(id(z)), use))
        works = []
        for r, b, w in self.sites:
            d = gap(home, r)
            if d <= reach:
                works.append((round(d / 10) * 10, {**w, 'ring': rel(r), 'dir': compass(here, centre(r))}))
        works.sort(key=lambda w: w[0])
        shapes = [rel(r) for r, _ in self.drawn.within(view) if not inside(centre(r), home) and not inside(here, r)]
        return {'plots': plots, 'empty': found, 'works': works, 'buildings': shapes, 'home': rel(home), 'here': here}
