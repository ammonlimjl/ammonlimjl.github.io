"""What is around each HDB block: schools, amenities, and what the land nearby is zoned for.

Sources: URA Master Plan 2025 (with amendments), HDB, NEA, ECDA and MOE data from data.gov.sg; school grounds, shops, parks
and other buildings from OpenStreetMap (ODbL, credited on the page). Trimmed copies are kept in the cache folder.
All geometry is in metres from a fixed point in Punggol. Every town uses the same scale, so distances are good to well under 0.1%.
Each region is loaded on its own, which keeps the memory needed small.
"""
import csv, io, json, math, pathlib, re, time, urllib.parse, urllib.request

ORIGIN, KX, KY = (103.9, 1.4), 111320 * math.cos(math.radians(1.4)), 110574
# The area to load for each region: south, west, north, east, with at least 2 km around its towns
REGIONS = {'north-east': (1.350, 103.850, 1.440, 103.955), 'hougang': (1.325, 103.855, 1.408, 103.927),
           'north': (1.390, 103.750, 1.475, 103.875), 'west': (1.297, 103.664, 1.427, 103.797)}
# Planning areas whose primary schools should all turn up in a region
SCHOOL_AREAS = {'north-east': ('PUNGGOL', 'SENG KANG', 'SENGKANG', 'HOUGANG'), 'hougang': ('HOUGANG', 'SENG KANG', 'SENGKANG', 'SERANGOON'),
                'north': ('WOODLANDS', 'SEMBAWANG', 'YISHUN'),
                'west': ('BUKIT BATOK', 'BUKIT PANJANG', 'CHOA CHU KANG', 'JURONG EAST', 'JURONG WEST', 'TENGAH', 'CLEMENTI')}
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
EXTRA_SCHOOLS = {'XINMIN': ('Xinmin Primary', 1.3714, 103.88318), 'CANBERRA': ('Canberra Primary', 1.45096, 103.81522),
                 'NORTHOAKS': ('Northoaks Primary', 1.45709, 103.81351)}
# Supermarkets on the map go by many spellings, and some small shops are down as supermarkets. Only these chains are listed, under one name each.
CHAINS = [(r'fair ?price finest', 'FairPrice Finest'), (r'fair ?price xtra', 'FairPrice Xtra'), (r'fair ?price xpress', None), (r'fair ?price|^ntuc$', 'FairPrice'),
          (r'^sheng siong', 'Sheng Siong'), (r'^giant.*express', 'Giant Express'), (r'^giant', 'Giant'), (r'^cold storage', 'Cold Storage'), (r'^cs fresh', 'CS Fresh'),
          (r'^prime', 'Prime Supermarket'), (r'^u stars', 'U Stars Supermarket'), (r'^ang mo super', 'Ang Mo Supermarket'), (r'hao mart', 'Hao Mart'), (r'^scarlett', 'Scarlett'),
          (r'^fortune super', 'Fortune Supermarket'), (r'^li cheng', 'Li Cheng Supermarket'), (r'^don don donki', 'Don Don Donki'), (r'^little farms', 'Little Farms')]
NOT_PARKS = re.compile(r'playground|exercise|fitness corner|heritage tree|marquee|campus|common green|guardhouse|^neighbou?rhood park$|connector|butterfly|walkway|my waterway@'
                       r'|schr|tennis court|courtyard|^town green$|ite college|^sky park$|tropical crops|the arena|frontier plaza|^jurong lake gardens$| node$|park extension$'
                       r'|punggol point park', re.I)  # Punggol Point Park is closed for works until late 2027


def chain(name):
    return next((label for like, label in CHAINS if re.search(like, name.strip(), re.I)), None)


def park_name(name):
    return re.sub(r'\bSurin Ave\b', 'Surin Avenue', name.replace('Neighborhood', 'Neighbourhood').replace(' (neighbourhood)', '')).replace('Hilltop park', 'Hilltop Park')


def hawker_name(name):
    """“Hougang Street 21 Blk 209 (Kovan Hougang Market and Food Centre)” to the name in the brackets, or the block and street if there isn’t one."""
    m = re.match(r'(.+) Blk (\S+?)(?: \((.+)\))?$', name)
    return name if not m else m[3].replace('/', ' and ') if m[3] else f'Blk {m[2]} {m[1]}'


# Schools about to move, measured from their new site: the OpenStreetMap building site, and what to say about it
MOVING_SCHOOLS = {'BUKITVIEW': (426826451, 'Bukit View Primary is moving from Bukit Batok East to Bukit Batok West in 2027'),
                  'KRANJI': (1422589383, 'Kranji Primary is moving from Choa Chu Kang to Tengah in 2028')}
# Schools the map names differently from MOE
SCHOOL_NAMES = {'Lian Hua Primary School': 'Lianhua Primary School', 'ParkView Primary School': 'Park View Primary School', 'Chongfu Primary School': 'Chongfu School',
                'Paya Lebar Methodist Girls\' Primary School': 'Paya Lebar Methodist Girls\' School (Primary)', 'Methodist Girls\' School': 'Methodist Girls\' School (Primary)',
                'Fairfield Methodist Primary School': 'Fairfield Methodist School (Primary)', 'Saint Anthony\'s Primary School': 'St Anthony\'s Primary School'}


def school_name(name):
    name = SCHOOL_NAMES.get(name, name).replace('St. ', 'St ')
    m = re.match(r'CHIJ \((Our Lady .+)\) Primary School$', name)
    return f'CHIJ {m[1]}' if m else re.sub(r' School$', '', name) if name.endswith('Primary School') else name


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
    # The same as trying to_segment on every corner and side, but skipping sides that are clearly further than the best so far
    best = min(math.dist(A[0], q) for q in B)
    for corners, sides in ((A, B), (B, A)):
        edges = []
        for i in range(len(sides)):
            (x0, y0), (x1, y1) = sides[i - 1], sides[i]
            dx, dy = x1 - x0, y1 - y0
            edges.append((min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1), x0, y0, dx, dy, dx * dx + dy * dy))
        for px, py in corners:
            for left, right, low, high, x0, y0, dx, dy, n in edges:
                if left - px > best or px - right > best or low - py > best or py - high > best:
                    continue
                t = max(0, min(1, ((px - x0) * dx + (py - y0) * dy) / n)) if n else 0
                d = math.hypot(px - x0 - t * dx, py - y0 - t * dy)
                if d < best:
                    best = d
    return best


def bearing(a, b):
    return math.atan2(b[0] - a[0], b[1] - a[1])


def in_johor(p):
    """Woodlands and Sembawang are close enough to Johor Bahru for its malls and parks to be on the map too."""
    lon, lat = p[0] / KX + ORIGIN[0], p[1] / KY + ORIGIN[1]
    return lat > (1.456 if lon < 103.8 else 1.466)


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


def _in_box(geom, region):
    c = geom['coordinates']
    while not isinstance(c[0], (int, float)):
        c = c[0]
    south, west, north, east = region
    return south <= c[1] <= north and west <= c[0] <= east


def cached(path, make):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(make()))
    return json.loads(path.read_text())


def geo_features(dataset_id, region, raw):
    """The part of a national map file inside a region. The full file is kept in raw/, since every region needs a piece of it."""
    if not (raw / dataset_id).exists():
        raw.mkdir(parents=True, exist_ok=True)
        (raw / dataset_id).write_bytes(dataset(dataset_id))
    text, out = (raw / dataset_id).read_text(), []
    at, one = text.index('[', text.index('"features"')) + 1, json.JSONDecoder()
    while True:  # one feature at a time: the whole country at once would need over a gigabyte of memory
        at = re.compile(r'[\s,]*').match(text, at).end()
        if text[at] == ']':
            return out
        f, at = one.raw_decode(text, at)
        if f['geometry'] and _in_box(f['geometry'], region):
            out.append({'p': f['properties'], 'g': f['geometry']})


def rows(dataset_id):
    return list(csv.DictReader(io.StringIO(dataset(dataset_id).decode('utf-8-sig'))))


def overpass(name, region):
    """One layer from OpenStreetMap."""
    return _overpass_tile(name, region, allow_empty=False)


def buildings_near(homes, tiles, size=.02, margin=.006):
    """Buildings from OpenStreetMap around a list of (lat, lon) points. Fetched in small tiles that are kept, so a busy server only delays things."""
    wanted = {(math.floor((lat + dy) / size), math.floor((lon + dx) / size)) for lat, lon in homes for dy in (-margin, 0, margin) for dx in (-margin, 0, margin)}
    found = {}
    for i, j in sorted(wanted):
        area = (i * size, j * size, (i + 1) * size, (j + 1) * size)
        for el in cached(tiles / f'{i}_{j}.json', lambda: _overpass_tile('buildings', area, allow_empty=True)):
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


def _join(lines):
    """Closed outlines from the separate lines a relation is drawn with."""
    rings, lines = [], [list(map(tuple, g)) for g in lines if len(g) > 1]
    while lines:
        ring = lines.pop()
        while ring[0] != ring[-1]:
            i = next((i for i, g in enumerate(lines) if ring[-1] in (g[0], g[-1])), None)
            if i is None:
                break
            g = lines.pop(i)
            ring += g[1:] if g[0] == ring[-1] else g[-2::-1]
        if ring[0] == ring[-1] and len(ring) > 3:
            rings.append(ring)
    return rings


def whole(els, path):
    """The layers above come without an outline for anything drawn in several pieces (Jurong Point is one), so fetch those by number and keep them in path."""
    known = json.loads(path.read_text()) if path.exists() else {}
    need = sorted({el['id'] for el in els if el['type'] == 'relation' and not osm_rings(el) and str(el['id']) not in known})
    for at in range(0, len(need), 40):
        some = need[at:at + 40]
        q = f'[out:json][timeout:120];relation(id:{",".join(map(str, some))});out geom;'
        for i in range(9):
            try:
                got = json.loads(_get(OVERPASS[i % len(OVERPASS)], urllib.parse.urlencode({'data': q}).encode(), timeout=130))
                if got['elements'] and 'remark' not in got:
                    break
            except Exception:
                pass
            time.sleep(4 + 3 * i)
        else:
            raise RuntimeError('OpenStreetMap did not answer for the outlines of relations')
        shapes = {el['id']: _join([[(p['lat'], p['lon']) for p in m['geometry']] for m in el.get('members', [])
                                   if m['type'] == 'way' and m.get('geometry') and m['role'] in ('outer', 'outline', '')]) for el in got['elements']}
        known.update({str(i): shapes.get(i, []) for i in some})
        path.write_text(json.dumps(known))
    for el in els:
        if el['type'] == 'relation' and known.get(str(el['id'])):
            el['rings'] = known[str(el['id'])]
    return els


def osm_rings(el):
    if el.get('rings'):
        return [[xy(lon, lat) for lat, lon in r] for r in el['rings']]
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
norm = lambda s: re.sub(r'[^A-Z]', '', re.sub(r'\b(PRIMARY|SCHOOL|THE)\b', '', re.sub(r'\bSAINT\b', 'ST', s.upper())))


class Places:
    def __init__(self, cache, hdb, region, homes):
        """hdb: {(block, postal code): outline ring}; homes: where the blocks that get a page are, as (lat, lon)"""
        d, raw, bounds = cache / 'places' / region, cache / 'raw', REGIONS[region]
        self.zones = [(f['p'], r, box(r)) for f in cached(d / 'land-use.json', lambda: geo_features(LAND_USE, bounds, raw)) for r in outer_rings(f['g'])]
        self.hdb = [(r, box(r)) for r in hdb.values()]
        ura = [r for f in cached(d / 'ura-buildings.json', lambda: geo_features(URA_BUILDINGS, bounds, raw)) for r in outer_rings(f['g'])]
        layer = lambda name: whole(cached(d / f'osm-{name}.json', lambda: overpass(name, bounds)), cache / 'places/osm-relations.json')
        osm = whole(cached(d / 'osm-buildings.json', lambda: buildings_near(homes, cache / 'tiles')), cache / 'places/osm-relations.json')
        self.building_sources = {'hdb': self.hdb, 'ura': [(r, box(r)) for r in ura],
                                 'osm': [(r, box(r)) for el in osm if el['tags'].get('building') for r in osm_rings(el) if len(r) > 3]}
        self.works = [(r, box(r)) for el in osm if el['tags'].get('landuse') == 'construction' for r in osm_rings(el) if len(r) > 3]

        # Plots I have looked at on aerial and satellite images, with what is there now
        checked = json.loads((pathlib.Path(__file__).parent / 'block_plots.json').read_text())
        self.seen = [{**s, 'xy': xy(s['at'][1], s['at'][0])} for s in checked['plots']]
        # Building sites I have confirmed on satellite images; the outlines are OpenStreetMap's
        sites = {w['osm']: w for w in checked['works']}
        self.sites = [(r, box(r), sites[el['id']]) for el in osm if el['id'] in sites for r in osm_rings(el) if len(r) > 3]
        new_grounds = {el['id']: osm_rings(el) for el in osm if el['id'] in {i for i, _ in MOVING_SCHOOLS.values()}}
        # OpenStreetMap has no buildings inside some schools, so any named school counts as built
        del osm, ura
        campuses = [r for el in layer('schools') if el['tags'].get('name') for r in osm_rings(el) if len(r) > 3]

        self.zone_grid = Grid(self.zones, lambda z: z[2])
        self.source_grids = {n: Grid(src, lambda s: s[1]) for n, src in self.building_sources.items()}
        # Buildings to draw: OpenStreetMap's outlines, plus any HDB block it does not have
        drawn = [s for s in self.building_sources['osm'] if area(s[0]) >= 25]
        osm_grid = self.source_grids['osm']
        drawn += [(r, b) for r, b in self.hdb if not any(inside(centre(r), o[0]) or inside(centre(o[0]), r) for o in osm_grid.within(b))]
        self.drawn = Grid(drawn, lambda s: s[1])
        # Which plot each of my notes is about: the smallest one around the point, since some plots sit inside a bigger one
        about = {}
        for s in self.seen:
            around = [z for z in self.zone_grid.within((*s['xy'], *s['xy'])) if inside(s['xy'], z[1])]
            if around:
                about[id(min(around, key=lambda z: area(z[1])))] = s
        # Plots zoned for building with next to nothing on them
        self.open_plots = []
        for z in self.zones:
            p, ring, b = z
            a = area(ring) if p['LU_DESC'] in BUILDABLE else 0
            if a >= 2000 and 4 * math.pi * a / perimeter(ring) ** 2 > .12:
                seen = about.get(id(z))
                if not seen and self._covered(ring, b) >= .03:  # a plot I have looked at stays, even with an old building on it
                    continue
                school = p['LU_DESC'] == 'EDUCATIONAL INSTITUTION' and any(inside(centre(r), ring) or inside(centre(ring), r) for r in campuses)
                if not school and (not seen or seen['state'] != 'built') and not self._taken(ring, b):
                    self.open_plots.append({'zone_item': z, 'zone': p['LU_DESC'], 'use': BUILDABLE[p['LU_DESC']], 'ratio': p['GPR'], 'area': a, 'ring': ring, 'seen': seen,
                                            'works': sum(area(r) for r, w in self.works if inside(centre(r), ring)) > .2 * a})

        self.schools = {}
        official = {norm(r['school_name']): r for r in cached(cache / 'places/schools.json', lambda: rows(SCHOOLS))
                    if r['mainlevel_code'] == 'PRIMARY' or 'P1' in r['mainlevel_code']}
        for el in layer('schools'):
            n = el['tags'].get('name', '')
            if norm(n) in official and 'Secondary' not in n:
                self.schools.setdefault(norm(n), [school_name(n), []])[1].extend(osm_rings(el))
        for key, (n, lat, lon) in EXTRA_SCHOOLS.items():
            plot = next((r for p, r, _ in self.zones if p['LU_DESC'] == 'EDUCATIONAL INSTITUTION' and inside(xy(lon, lat), r)), None)
            if key in official and key not in self.schools and plot:
                self.schools[key] = [n, [plot]]
        self.moving = []
        for key, (site, text) in MOVING_SCHOOLS.items():
            if key in self.schools and site in new_grounds:
                self.moving.append((text, self.schools[key][1] + new_grounds[site]))
                self.schools[key][1] = new_grounds[site]
        self.missing_schools = [r['school_name'] for k, r in official.items() if k not in self.schools and r['dgp_code'] in SCHOOL_AREAS[region]]

        at_postal = {pc: centre(r) for (_, pc), r in hdb.items()}
        self.preschools = [(r['postal_code'], at_postal[r['postal_code']]) for r in cached(cache / 'places/preschools.json', lambda: rows(CENTRES))
                           if r['postal_code'] in at_postal and r.get('estimated_commencement_quarter', 'na') in ('', 'na')]
        self.hawkers = [(hawker_name(f['p']['NAME']), xy(*f['g']['coordinates'][:2])) for f in cached(d / 'hawkers.json', lambda: geo_features(HAWKERS, bounds, raw))
                        if f['p']['STATUS'].startswith('Existing')]
        self.carparks = [(r, ((float(r['x_coord']) - 28001.642) + (103.833333 - ORIGIN[0]) * KX, (float(r['y_coord']) - 38744.572) + (1.366666 - ORIGIN[1]) * KY))
                         for r in cached(cache / 'places/carparks.json', lambda: rows(CARPARKS))]
        shops = layer('shops')
        self.supermarkets = [(chain(el['tags']['name']), osm_rings(el)) for el in shops if el['tags']['shop'] == 'supermarket' and chain(el['tags'].get('name', ''))]
        self.malls = [(re.sub('^HillV2 Mall$', 'HillV2', re.sub('^JEM$', 'Jem', el['tags']['name'])), osm_rings(el)) for el in shops if el['tags'].get('name') and el['tags']['shop'] == 'mall']
        self.parks = [(park_name(el['tags']['name']), osm_rings(el)) for el in layer('parks') if not NOT_PARKS.search(el['tags']['name'])]
        self.malls, self.parks = [[p for p in found if not any(in_johor(centre(r)) for r in p[1] if r)] for found in (self.malls, self.parks)]

    def schools_moving(self, home):
        """What to say about schools within 2 km, by their old or new site, that are about to move."""
        return [text for text, rs in self.moving if min(gap(home, r) for r in rs if len(r) > 2) <= 2000]

    def primary_schools(self, home):
        here, out = centre(home), []
        for name, rs in self.schools.values():
            rs = [r for r in rs if len(r) > 2]
            if not rs or min(math.dist(here, p) for r in rs for p in r) > 2400:
                continue
            best = min(rs, key=lambda r: gap(home, r))
            d = gap(home, best)
            if d <= 2000:
                out.append((name, round(d / 10) * 10, best))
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

    def _taken(self, ring, b):
        """Whether a named building site covers most of a plot. The page lists the site instead."""
        near = [r for r, sb, _ in self.sites if sb[0] < b[2] and sb[2] > b[0] and sb[1] < b[3] and sb[3] > b[1]]
        if not near:
            return False
        step = max(b[2] - b[0], b[3] - b[1]) / 24
        spots = [p for i in range(25) for j in range(25) for p in [(b[0] + i * step, b[1] + j * step)] if inside(p, ring)]
        return sum(any(inside(p, r) for r in near) for p in spots) > .6 * len(spots)

    def empty_near(self, home, reach=300):
        """Empty plots zoned for building within reach of a block, nearest first."""
        here, h, found = centre(home), box(home), []
        for x in self.open_plots:
            b = x['zone_item'][2]
            if b[0] < h[2] + reach and b[2] > h[0] - reach and b[1] < h[3] + reach and b[3] > h[1] - reach:
                d = gap(home, x['ring'])
                if 0 < d <= reach:
                    found.append((round(d / 10) * 10, {**x, 'dir': compass(here, centre(x['ring']))}))
        return sorted(found, key=lambda f: f[0])

    def land(self, home, reach=300, view_reach=400):
        """Plots around a block for the map, and the ones within reach that could be built on."""
        here = centre(home)
        found = self.empty_near(home, reach)
        view = (here[0] - view_reach, here[1] - view_reach, here[0] + view_reach, here[1] + view_reach)
        rel = lambda r: [(p[0] - here[0], p[1] - here[1]) for p in r]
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
