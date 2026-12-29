"""Build HDB block pages (resale prices per block) from public data.

Data (all open, from data.gov.sg):
  - HDB resale flat prices          d_8b84c4ee58e3cfc0ece0d773c8ca6abc
  - HDB property information        d_17f5382f26140b1fdae0ba2ef6239d2f  (year built, storeys, flat types)
  - HDB existing building (GeoJSON) d_16b157c52ed637edd6ba1232e026258d  (location, postal code)
  - LTA MRT/LRT station exits       d_b39d3a0871985372d7e1637193335da5
  - HDB whole-flat rental approvals d_c9f57187485a850908655db0e8cfe651
  - Schools, amenities and zoning: see scripts/block_places.py. Charts: see scripts/block_charts.py.

Usage:
  python3 scripts/build-blocks.py --cache DIR [--only "308A PUNGGOL WALK" ...] [--months 6]

The cache folder keeps downloaded data between runs. For a monthly refresh, delete its history/ and rent/ folders
(places/ and geo/ change rarely, so clear those every few months). Keep it outside the site folder.
Pages are written to blocks/<town>/<block-street>/index.html. Nothing here is personal data.
"""
import argparse, collections, gc, html, json, math, multiprocessing, os, pathlib, re, statistics, time, urllib.parse, urllib.request
from datetime import date

import block_charts as charts
from block_places import KX, KY, ORIGIN, REGIONS, Places, box, centre, gap, outer_rings, xy

ROOT = pathlib.Path(__file__).resolve().parents[1]
# HDB's town code: name in HDB's data, name on the page, postal code prefixes, region (see block_places.py)
TOWNS = {'PG': ('PUNGGOL', 'Punggol', ('82',), 'north-east'), 'SK': ('SENGKANG', 'Sengkang', ('54', '79'), 'north-east'),
         'HG': ('HOUGANG', 'Hougang', ('53',), 'hougang'),
         'WL': ('WOODLANDS', 'Woodlands', ('73',), 'north'), 'SB': ('SEMBAWANG', 'Sembawang', ('75', '76'), 'north'), 'YS': ('YISHUN', 'Yishun', ('76',), 'north'),
         'BB': ('BUKIT BATOK', 'Bukit Batok', ('65',), 'west'), 'BP': ('BUKIT PANJANG', 'Bukit Panjang', ('67',), 'west'),
         'CCK': ('CHOA CHU KANG', 'Choa Chu Kang', ('68',), 'west'), 'JE': ('JURONG EAST', 'Jurong East', ('60',), 'west'),
         'JW': ('JURONG WEST', 'Jurong West', ('64', '61', '63'), 'west'), 'TG': ('TENGAH', 'Tengah', ('69',), 'west')}
RENT = 'd_c9f57187485a850908655db0e8cfe651'
RESALE, INFO, BUILDINGS, EXITS = ('d_8b84c4ee58e3cfc0ece0d773c8ca6abc', 'd_17f5382f26140b1fdae0ba2ef6239d2f',
                                  'd_16b157c52ed637edd6ba1232e026258d', 'd_b39d3a0871985372d7e1637193335da5')
STREET_WORDS = {'CTRL': 'Central', 'DR': 'Drive', 'PL': 'Place', 'RD': 'Road', 'ST': 'Street', 'AVE': 'Avenue',
                'CRES': 'Crescent', 'JLN': 'Jalan', 'CL': 'Close', 'LOR': 'Lorong', 'NTH': 'North', 'STH': 'South',
                'BT': 'Bukit', 'TG': 'Tanjong', 'UPP': 'Upper', 'GDN': 'Garden', 'GDNS': 'Gardens', 'PK': 'Park', 'TER': 'Terrace'}
STATION_NAMES = {'NE18': 'PUNGGOL COAST MRT STATION'}  # LTA's file still has the station code for the newest one
LETTERS = 'ABCDEFGHIJKLMNOP'
# Blocks being acquired for the Woodlands Checkpoint extension, so their flats can't be resold
LEFT_OUT = {(str(n), 'MARSILING CRES') for n in (212, 213, 217, 218)} | {(str(n), 'MARSILING LANE') for n in (214, 215, 216)}
SOLD_TYPES = [('1room_sold', '1-room'), ('2room_sold', '2-room'), ('3room_sold', '3-room'), ('4room_sold', '4-room'),
              ('5room_sold', '5-room'), ('exec_sold', 'Executive'), ('multigen_sold', 'Multi-generation'),
              ('studio_apartment_sold', 'Studio apartment')]
FLAT_TYPE = {'1room_sold': '1 ROOM', '2room_sold': '2 ROOM', '3room_sold': '3 ROOM', '4room_sold': '4 ROOM',
             '5room_sold': '5 ROOM', 'exec_sold': 'EXECUTIVE', 'multigen_sold': 'MULTI-GENERATION'}
TYPE_ORDER = ['1 ROOM', '2 ROOM', '3 ROOM', '4 ROOM', '5 ROOM', 'EXECUTIVE', 'MULTI-GENERATION']


# ─── Data ──────────────────────────────────────────────────────────────────────
def fetch_json(url, tries=5):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'python-open-data/1.0'}), timeout=60) as r:
                data = json.load(r)
            if data.get('success') is False or (data.get('code') not in (None, 0) and 'result' not in data):
                raise ValueError(str(data)[:200])
            return data
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(6 * (i + 1))


def datastore(resource, filters, cache):
    if cache.exists():
        return json.loads(cache.read_text())['result']['records']
    q = urllib.parse.urlencode({'resource_id': resource, 'filters': json.dumps(filters), 'limit': 10000})
    data = fetch_json(f'https://data.gov.sg/api/action/datastore_search?{q}')
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data))
    time.sleep(2.5)
    return data['result']['records']


def town_records(resource, town, cache):
    """Every record for a town, in pages (the resale file goes back to January 2017)."""
    if not cache.exists():
        out, total = [], 1
        while len(out) < total:
            q = urllib.parse.urlencode({'resource_id': resource, 'filters': json.dumps({'town': town}), 'limit': 5000, 'offset': len(out), 'sort': '_id'})
            res = fetch_json(f'https://data.gov.sg/api/action/datastore_search?{q}')['result']
            if not res['records']:
                break
            total = res['total']
            out += res['records']
            time.sleep(3)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(out))
    return json.loads(cache.read_text())


def geojson(dataset, cache):
    if not cache.exists():
        url = fetch_json(f'https://api-open.data.gov.sg/v1/public/api/datasets/{dataset}/poll-download')['data']['url']
        cache.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(url, cache)
    return json.loads(cache.read_text())['features']


def months_back(latest, n):
    y, m = map(int, latest.split('-'))
    out = []
    for _ in range(n):
        out.append(f'{y}-{m:02d}')
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out


def centroid(geom):
    ring = geom['coordinates'][0] if geom['type'] == 'Polygon' else geom['coordinates'][0][0]
    return sum(p[1] for p in ring) / len(ring), sum(p[0] for p in ring) / len(ring)


def metres(a, b):
    dy = (a[0] - b[0]) * 110574
    dx = (a[1] - b[1]) * 111320 * math.cos(math.radians(1.4))
    return math.hypot(dx, dy)


# ─── Formatting ────────────────────────────────────────────────────────────────
def street_name(s):
    return ' '.join(STREET_WORDS.get(w, w.title()) for w in s.split())


def slug(blk, street):
    return re.sub(r'[^a-z0-9]+', '-', f'{blk} {street_name(street)}'.lower()).strip('-')


def town_slug(label):
    return label.lower().replace(' ', '-')


def href(j, b, loc):
    """Link from one of b's pages to block j, which may be in another town."""
    return ('../' if loc[j]['town'] == b['town'] else f'../../{town_slug(loc[j]["town_label"])}/') + slug(*j) + '/'


def crumbs_for(label):
    """The way in to a town's list of blocks: its town guide where there is one, otherwise the list of towns."""
    if (ROOT / 'towns' / town_slug(label)).is_dir():
        return label, f'/towns/{town_slug(label)}/', 'All blocks', f'{label} blocks'
    return 'Block prices', '/blocks/', label, label


def money(v):
    return f'${round(v):,}'


def month_label(m):
    y, mo = m.split('-')
    return date(int(y), int(mo), 1).strftime('%b %Y')


def flat_label(t):
    return {'EXECUTIVE': 'Executive', 'MULTI-GENERATION': 'Multi-generation'}.get(t, t.title().replace(' Room', '-room'))


def storey(s):
    return s.replace(' TO ', ' to ')


def lease_left(s):
    m = re.match(r'(\d+) years?(?: (\d+) months?)?', s or '')
    if not m:
        return s or ''
    yrs, mos = int(m.group(1)), int(m.group(2) or 0)
    return f'{yrs} years' + (f' {mos} month' + ('s' if mos != 1 else '') if mos else '')


def station_label(name):
    return name.title().replace(' Station', '').replace('Mrt', 'MRT').replace('Lrt', 'LRT')


e = lambda s: html.escape(str(s), quote=True)


# ─── Page ──────────────────────────────────────────────────────────────────────
def sales_table(rows, with_block=False, here=None, loc=None):
    head = ('<th>Block</th><th>Distance</th><th>Built</th>' if with_block else '') + \
           '<th>Month</th><th>Flat type</th><th>Storey</th><th>Size</th><th>Model</th><th>Lease left</th><th class="num">Price</th>'
    body = []
    for r in rows:
        extra = ''
        if with_block:
            k = (r['block'], r['street_name'])
            extra = (f'<td><a href="{href(k, here, loc)}">Blk {e(r["block"])}</a></td><td>{round(metres(loc[k]["at"], here["at"]) / 10) * 10} m</td>'
                     f'<td>{loc[k]["built"]}</td>')
        body.append(f'<tr>{extra}<td>{month_label(r["month"])}</td><td>{flat_label(r["flat_type"])}</td><td>{storey(r["storey_range"])}</td>'
                    f'<td>{float(r["floor_area_sqm"]):g} sqm</td><td>{e(r["flat_model"])}</td><td>{lease_left(r.get("remaining_lease"))}</td>'
                    f'<td class="num">{money(float(r["resale_price"]))}</td></tr>')
    return f'<div class="blk-table-wrap"><table class="blk-table"><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def by_type(rows):
    groups = collections.defaultdict(list)
    for r in rows:
        groups[r['flat_type']].append(r)
    return sorted(groups.items(), key=lambda kv: TYPE_ORDER.index(kv[0]) if kv[0] in TYPE_ORDER else 99)


def type_cards(rows):
    cards = []
    for t, rs in by_type(rows):
        prices = [float(r['resale_price']) for r in rs]
        latest = max(rs, key=lambda r: (r['month'], float(r['resale_price'])))
        summary = f'Median of {len(rs)} sales · {money(min(prices))} to {money(max(prices))}' if len(rs) > 1 else 'One sale'
        cards.append(f'<article class="blk-card"><h3>{flat_label(t)}</h3><p class="blk-big">{money(statistics.median(prices))}</p>'
                     f'<p class="blk-sub">{summary}</p>'
                     f'<p class="blk-latest">Latest: {money(float(latest["resale_price"]))}, storey {storey(latest["storey_range"])}, '
                     f'{float(latest["floor_area_sqm"]):g} sqm, {month_label(latest["month"])}</p></article>')
    return f'<div class="blk-cards">{"".join(cards)}</div>'


def storey_table(rows):
    types = [t for t, _ in by_type(rows)]
    bands = sorted({r['storey_range'] for r in rows})
    cell = collections.defaultdict(list)
    for r in rows:
        cell[(r['storey_range'], r['flat_type'])].append(float(r['resale_price']))
    head = ''.join(f'<th class="num">{flat_label(t)}</th>' for t in types)
    body = ''.join('<tr><td>' + storey(b) + '</td>' + ''.join(
        f'<td class="num">{money(statistics.median(cell[(b, t)]))} <small>({len(cell[(b, t)])})</small></td>' if cell[(b, t)] else '<td class="num blk-none">·</td>'
        for t in types) + '</tr>' for b in reversed(bands))
    return (f'<div class="blk-table-wrap"><table class="blk-table blk-storeys"><thead><tr><th>Storey</th>{head}</tr></thead>'
            f'<tbody>{body}</tbody></table></div><p class="blk-note">Median price, with the number of sales in brackets. Higher floors usually sell for more, '
            f'but facing, view and condition matter too.</p>')


plural = lambda n, w: f'{n:,} {w}' + ('' if n == 1 else 's')
rent_type = lambda t: t.replace('-ROOM', ' ROOM')


def details(summary, inner):
    return f'<details class="blk-details"><summary>{summary}</summary>{inner}</details>'


def sold_homes(info):
    return sum(int(info.get(key) or 0) for key, _ in SOLD_TYPES)


def studios(info):
    """Studio apartments: sold to seniors on 30-year leases, and handed back to HDB instead of being resold."""
    return int(info.get('studio_apartment_sold') or 0)


def glance(k, b, ctx, lease_months, lease_start):
    """Three circle charts: the mix of flats, the lease left, and how much of the block has changed hands."""
    parts = [(lbl, int(b['info'].get(key) or 0), charts.TYPE_COLOUR.get(FLAT_TYPE.get(key), '#7d8a80')) for key, lbl in SOLD_TYPES if int(b['info'].get(key) or 0)]
    homes = sum(v for _, v, _ in parts)
    mix = ''.join(f'<li><i style="--c:{c}"></i>{e(n)}<b>{v:,}</b></li>' for n, v, c in parts)
    cards = [f'<article class="blk-card"><h3>Flats in this block</h3>{charts.donut(parts, f"{homes:,}", "homes")}<ul class="blk-key">{mix}</ul></article>']
    if lease_months:
        y, m = divmod(lease_months, 12)
        left = f'{y} years' + (f' {m} month{"s" if m != 1 else ""}' if m else '')
        cards.append(f'<article class="blk-card"><h3>Lease left</h3>{charts.meter(lease_months / 1188, "#26372d", str(y), "of 99 years", f"{left} left of 99 years")}'
                     f'<p class="blk-ring-note">{left} left. The lease started in {lease_start}.</p></article>')
    elif not ctx['history'][k] and not studios(b['info']):
        y = 99 - (ctx['year'] - b['built'])
        cards.append(f'<article class="blk-card"><h3>Lease left</h3>{charts.meter(y / 99, "#26372d", str(y), "of 99 years", f"About {y} years left of 99 years")}'
                     f'<p class="blk-ring-note">About {y} years left, estimated from when the block was completed in {b["built"]}.</p></article>')
    if not ctx['history'][k] and b['built'] + 5 >= ctx['year']:
        done, mop = ctx['year'] - b['built'], b['built'] + 5
        cards.append(f'<article class="blk-card"><h3>Five-year MOP</h3>{charts.meter(done / 5, "#b54c2b", str(mop), "MOP year", f"About {done} of 5 years done")}'
                     f'<p class="blk-ring-note">{f"Flats here should start reaching their MOP around {mop}" if mop > ctx["year"] else f"Flats here are only now reaching their MOP"}, five years after the block was completed. '
                     f'The exact date depends on when each owner collected the keys.</p></article>')
    n, homes = len(ctx['sales24'][k]), homes - studios(b['info'])
    rate, town = n / homes / 2 * 100, ctx['turnover'][b['town']]
    if b['built'] <= ctx['year'] - 7 and ctx['history'][k]:
        gap = rate - town
        verdict = 'about as often as' if abs(gap) < .3 else 'more often than' if gap > 0 else 'less often than'
        note = (f'{plural(n, "resale")} in two years, or about {rate:.1f}% of the block a year. Across {b["town_label"]} it’s {town:.1f}%, '
                f'so flats here change hands {verdict} in the rest of the town.' if n else f'No resales here in two years. Across {b["town_label"]}, about {town:.1f}% of homes sell each year.')
        cards.append(f'<article class="blk-card"><h3>Sold in the last two years</h3>{charts.meter(n / homes, "#b54c2b", f"{charts.f1(n / homes * 100)}%", "of homes", f"{plural(n, 'resale') if n else 'No resales'}, {homes} homes")}'
                     f'<p class="blk-ring-note">{note}{" Studio apartments aren’t counted, because they can’t be resold." if studios(b["info"]) else ""}</p></article>')
    return f'<section class="blk-section" id="glance"><h2>The block at a glance</h2><div class="blk-cards blk-rings">{"".join(cards)}</div></section>'


def trend_section(k, b, ctx, name):
    q_of = lambda m: f'{m[:4]}-Q{(int(m[5:]) - 1) // 3 + 1}'
    quarters = ctx['quarters']
    own = [r for r in ctx['history'][k] if q_of(r['month']) in quarters]
    types = [t for t, rs in by_type(own) if len(rs) >= 3]
    if not types:
        types = [t for t, _ in by_type(own)][:1]
    panels = []
    for t in types[:3]:
        line = {q: ctx['town_quarter'][(b['town'], t, q)] for q in quarters if (b['town'], t, q) in ctx['town_quarter']}
        if len(line) < 8:
            continue
        rs = [r for r in own if r['flat_type'] == t]
        dots = []
        for r in rs:
            y, m = map(int, r['month'].split('-'))
            pos = quarters.index(q_of(r['month'])) + ((m - 1) % 3 + .5) / 3
            dots.append((pos, float(r['resale_price']), f'{money(float(r["resale_price"]))}, storey {storey(r["storey_range"])}, {month_label(r["month"])}'))
        first, last = line[min(line)], line[max(line)]
        change = (last / first - 1) * 100
        note = f'{b["town_label"]} median: {money(first)} in early {min(line)[:4]}, {money(last)} now ({"up" if change >= 0 else "down"} {abs(round(change))}%).'
        colour = charts.TYPE_COLOUR.get(t, '#26372d')
        svg = charts.trend(quarters, line, dots, colour, f'{flat_label(t)} resale prices since {quarters[0][:4]}: {plural(len(rs), "sale")} at {name} against the {b["town_label"]} median. {note}', b['town_label'])
        panels.append(f'<article class="blk-card"><h3>{flat_label(t)}</h3>{svg}'
                      f'{charts.legend([("Sales at this block", colour, "dot"), (b["town_label"] + " median", "#7d8a80", "line")])}<p class="blk-ring-note">{note}</p></article>')
    if not panels:
        return ''
    return (f'<section class="blk-section" id="trend"><h2>Prices over five years</h2><p class="blk-period">Each dot is one sale at this block. The line is the median for all of {b["town_label"]}, quarter by quarter.</p>'
            f'<div class="blk-cards blk-trends">{"".join(panels)}</div></section>')


def floors_section(title, rows, ctx, nearby=False):
    rows = [r for r in rows if r['storey_range']]
    types = [t for t, _ in by_type(rows)]
    lo, hi = min(int(r['storey_range'][:2]) for r in rows), max(int(r['storey_range'][:2]) for r in rows)
    bands = [f'{n:02d} TO {n + 2:02d}' for n in range(lo, hi + 1, 3)]
    recent = lambda r: r['month'] in ctx['months']
    tip = lambda r: ((f'Blk {r["block"]}: ' if nearby else '') + f'{flat_label(r["flat_type"])}, {money(float(r["resale_price"]))}, storey {storey(r["storey_range"])}, '
                     f'{float(r["floor_area_sqm"]):g} sqm, {month_label(r["month"])}')
    chart = ''
    if len(rows) >= 4:
        dots = charts.floor_dots([(r['storey_range'], r['flat_type'], float(r['resale_price']), recent(r), tip(r)) for r in rows], bands, types,
                                 f'{len(rows)} sales plotted by storey and price. The figures are in the tables on this page.')
        old = any(not recent(r) for r in rows)
        items = [(flat_label(t), charts.TYPE_COLOUR.get(t, '#26372d'), 'dot') for t in types]
        if old:
            items.append(('Fainter: sold 7 to 24 months ago', '#7d8a80', 'dot old'))
        chart = (f'<p class="blk-period">Each dot is one sale. The higher the row, the higher the floor.</p>'
                 f'<div class="blk-card">{charts.legend(items)}{dots}</div>')
    table = storey_table([r for r in rows if recent(r)] or rows)
    return f'<section class="blk-section" id="floors"><h2>{title}</h2>{chart}{details("See the median by floor", table) if chart else table}</section>'


def compare_section(rows, town_rows, same_age_rows, town_label):
    groups = []
    med = lambda rs, t: [float(r['resale_price']) for r in rs if r['flat_type'] == t]
    top = max([statistics.median(med(src, t)) for t, _ in by_type(rows) for src in (rows, town_rows, same_age_rows) if med(src, t)])
    for t, _ in by_type(rows):
        bars = []
        for label, src, cls in (('This block', rows, 'here'), ('Same-age blocks nearby', same_age_rows, 'near'), (f'All of {town_label}', town_rows, 'town')):
            v = med(src, t)
            if v:
                bars.append((label, statistics.median(v), money(statistics.median(v)), cls, plural(len(v), 'sale')))
        groups.append(f'<article class="blk-card"><h3>{flat_label(t)}</h3>{charts.bars(bars, top)}</article>')
    return (f'<section class="blk-section" id="compare"><h2>How this block compares</h2><p class="blk-period">Median prices over the same six months. Same-age blocks are within 400 m and built within two years of this one.</p>'
            f'<div class="blk-cards blk-trends">{"".join(groups)}</div></section>')


def rent_section(k, b, ctx, name):
    here = ctx['rents'][k]
    has = [FLAT_TYPE[key] for key, _ in SOLD_TYPES if int(b['info'].get(key) or 0) and key in FLAT_TYPE]
    near = [r for d, j in ctx['nearest'](k, 60) if d <= 400 for r in ctx['rents'][j]]
    town = ctx['town_rents'][b['town']]
    cards = []
    pick = lambda rs, t: [int(r['monthly_rent']) for r in rs if rent_type(r['flat_type']) == t]
    top = max([statistics.median(pick(src, t)) for t in has for src in (here, near, town) if pick(src, t)] or [1])
    for t in has:
        bars = []
        mine = pick(here, t)
        for label, vals, cls in (('This block', mine, 'here'), ('Blocks within 400 m', pick(near, t), 'near'), (f'All of {b["town_label"]}', pick(town, t) if ctx['town_sales'][b['town']] else [], 'town')):
            if vals:
                bars.append((label, statistics.median(vals), money(statistics.median(vals)), cls, plural(len(vals), 'rental')))
        if not bars:
            continue
        span = (f'Rents here ran from {money(min(mine))} to {money(max(mine))} a month.' if len(mine) > 1 and min(mine) != max(mine)
                else 'Only one flat of this type was rented out here in the last 12 months.' if len(mine) == 1
                else f'All {len(mine)} were rented at the same price.' if mine else 'Whole flats here can’t be rented out before the MOP.' if b['built'] + 5 > ctx['year'] else 'None of this type was rented out here in the last 12 months.')
        cards.append(f'<article class="blk-card"><h3>{flat_label(t)}</h3>{charts.bars(bars, top)}<p class="blk-ring-note">{span}</p></article>')
    if not cards:
        return ''
    return (f'<section class="blk-section" id="rent"><h2>What flats here rent for</h2><p class="blk-period">Median monthly rent for a whole flat, {month_label(ctx["rent_months"][-1])} to {month_label(ctx["rent_months"][0])}.</p>'
            f'<div class="blk-cards blk-trends">{"".join(cards)}</div>'
            f'<p class="blk-note">These are the rents owners declared to HDB. Only Singapore Citizens can rent out a whole HDB flat, and only after the MOP and with HDB’s approval.</p></section>')


# Tengah's own stations aren't in LTA's list until they open (LTA, March 2026: Stage 1 of the Jurong Region Line in mid-2028)
RAIL_NEWS = {'Tengah': 'Tengah has no MRT station yet. The first ones are due in mid-2028, with the Jurong Region Line.'}
# New schools MOE has announced, which a buyer with young children would want to know about
SCHOOL_NEWS = {'Sembawang': 'Townsville Primary is due to move to East Canberra in 2029.', 'Yishun': 'MOE is planning a new primary school in Chencharu by 2031.',
               'Woodlands': 'MOE is planning a new primary school in Woodlands North Coast by 2031.', 'Tengah': 'ACS (Primary) is due to open in Tengah in 2030.'}


def schools_section(b, places, name):
    found = places.primary_schools(b['ring'])
    if not found:
        return ''
    close = lambda d: '<em>Close to the line, so check it</em>' if abs(d - 1000) <= 70 or d >= 1930 else ''
    num = {s[0]: i for i, s in enumerate(found, 1)}
    item = lambda s: f'<li><i class="{"in" if s[1] <= 1000 else ""}">{num[s[0]]}</i><span>{e(s[0])}{close(s[1])}</span><b>{s[1]:,} m</b></li>'
    one, two = [s for s in found if s[1] <= 1000], [s for s in found if s[1] > 1000]
    lists = (f'<h3>Within 1 km ({len(one)})</h3><ol class="blk-schools">{"".join(map(item, one))}</ol>' if one else '<h3>Within 1 km</h3><p>None that I found.</p>')
    if two:
        shown = f'<ol class="blk-schools">{"".join(map(item, two))}</ol>'
        lists += f'<h3>1 to 2 km ({len(two)})</h3>{shown}'
    mid = centre(b['ring'])
    drawn = charts.school_map([(num[n], d, n, 1 if d <= 1000 else 2, ring, centre(ring)) for n, d, ring in found], b['ring'], mid,
                              (mid[1] / KY + ORIGIN[1], mid[0] / KX + ORIGIN[0]),
                              f'Map of the primary schools around {name}: {len(one)} within 1 km and {len(two)} between 1 and 2 km. They are listed beside the map.')
    moving = places.schools_moving(b['ring'])
    news = f'<p class="blk-note"><strong>What’s changing:</strong> {" and ".join(moving)}{", so I’ve measured from the new site" + ("s" if len(moving) > 1 else "") + ". " if moving else ""}{SCHOOL_NEWS.get(b["town_label"], "")}</p>'
    news = news if moving or b['town_label'] in SCHOOL_NEWS else ''
    return (f'<section class="blk-section" id="schools"><h2>Primary schools within 1 km and 2 km</h2>'
            f'<p class="blk-period">When a school has more applicants than places, MOE gives Singapore Citizens within 1 km priority, then those 1 to 2 km away.</p>'
            f'<div class="blk-split"><div>{drawn}</div><div>{lists}</div></div>'
            f'{news}<p class="blk-note">My distances are estimates, measured from the edge of the school’s grounds to this block. MOE goes by the '
            f'<a href="https://www.onemap.gov.sg/school" target="_blank" rel="noopener">OneMap School Query</a>, so check there before you count on a school. '
            f'Your child also has to live at the address for at least 30 months. From the 2027 exercise, most schools will set aside 60 places in Phase 2C, up from 40.</p></section>')


def carpark_name(address):
    """A car park's address as HDB lists it, tidied up: "BLK 121A TO B, 122A TO B TENGAH GARDEN WALK" to "Blk 121A to B, 122A to B Tengah Garden Walk"."""
    out = street_name(re.sub(r'\s*,\s*', ', ', re.sub(r'\s*([-/])\s*', r'\1', address.strip(' -,').replace('BLKS', 'BLK'))).replace('BLK', 'Blk'))
    out = 'Blk ' + out if out[0].isdigit() else out
    out = re.sub(r'\bBlk (\S+)', lambda m: 'Blk ' + m[1].upper(), out)
    out = re.sub(r'\b(To|And|Between)\b', lambda m: m[1].lower(), out, flags=re.I)
    out = re.sub(r'\b(\w+ \w+(?: \w+)?) \1\b', r'\1', re.sub(r'\s+Mscp\b', '', out, flags=re.I))
    return re.sub(r'\b(\d+\w*) \1\b', r'\1', re.sub(r'(\d[\w/]*),(?= [A-Z][a-z])', r'\1', out))


def nearby_section(b, places):
    n = places.nearby(b['ring'])
    items = []
    add = lambda label, rows, none=None: items.append(f'<li><h3>{label}</h3>' + (''.join(f'<p>{e(x)}<b>{d:,} m</b></p>' for d, x in rows) if rows else f'<p>{none}</p>') + '</li>') if rows or none else None
    add('Supermarkets', n['supermarkets'], 'None within 1 km on the map')
    add('Hawker centre', n['hawkers'], 'None within 2.5 km')
    add('Mall', n['malls'])
    add('Parks', [(d, x) if d >= 10 else (10, x) for d, x in n['parks']])
    pre = n['preschools']
    own = any(x.startswith(b['postal'] + '|') for _, x in pre)
    items.append('<li><h3>Preschools</h3>' + ((f'<p>Within 500 m<b>{len(pre)}</b></p><small>' + ('One of them is in this block.' if own else f'The nearest is about {max(pre[0][0], 10)} m away.')
                                               + ' Counts the ones in HDB blocks.</small>') if pre else '<p>None in HDB blocks within 500 m</p>') + '</li>')
    cp, _ = places.carpark(b['ring'])
    kind = cp['car_park_type'].capitalize().replace('car park', '').strip().rstrip('-')
    where = carpark_name(cp['address'])
    hours = re.search(r'([\d.]+[AP]M)-([\d.]+[AP]M)', cp['free_parking'])
    free = f'Free on Sundays and public holidays, {hours.group(1).lower()} to {hours.group(2).lower()}' if hours else 'No free parking hours'
    items.append(f'<li><h3>Nearest HDB car park</h3><p>{e(where)}</p><small>{e(kind)}. {free}. {"Night parking allowed" if cp["night_parking"] == "YES" else "No night parking"} for visitors.</small></li>')
    return f'<section class="blk-section" id="nearby"><h2>What’s nearby</h2><p class="blk-period">Straight-line distances, so the walk will be a little longer.</p><ul class="blk-places">{"".join(items)}</ul></section>'


def beside_plot(x, ctx):
    """The blocks within 60 m of a plot, nearest first. Worked out once per plot."""
    key = id(x['zone_item'])
    if key not in ctx['beside']:
        l, t, r, u = box(x['ring'])
        close = [(j, o) for j, o in ctx['loc'].items() if o['box'][0] < r + 60 and o['box'][2] > l - 60 and o['box'][1] < u + 60 and o['box'][3] > t - 60]
        ctx['beside'][key] = sorted((d, j) for d, j in ((gap(o['ring'], x['ring']), j) for j, o in close) if d <= 60)
    return ctx['beside'][key]


def future_section(k, b, ctx, name):
    """What could change: blocks nearby reaching MOP, and empty land zoned for building."""
    due = collections.Counter()
    blocks = collections.Counter()
    for j, o in ctx['loc'].items():
        if j != k and o['built'] + 5 >= ctx['year'] and metres(o['at'], b['at']) <= 1000 and sold_homes(o['info']):
            due[o['built'] + 5] += sold_homes(o['info'])
            blocks[o['built'] + 5] += 1
    if due:
        years = range(min(due), max(due) + 1)
        rows = [(str(y), due[y], f'{due[y]:,} homes' if due[y] else 'None', 'near', plural(blocks[y], 'block') if blocks[y] else '') for y in years]
        when = f'in {min(due)}' if len(due) == 1 else f'in {min(due)} and {max(due)}' if max(due) - min(due) == 1 else f'from {min(due)} to {max(due)}'
        mop = f'<p>About {sum(due.values()):,} homes within 1 km reach their five-year MOP {when}. '
        mop += 'More of them on the market means more choice if you’re buying, and more competition if you’re selling.</p>' + charts.bars(rows)
        mop += '<p class="blk-note">Estimated as five years after HDB completed each block. The real date depends on when the keys were collected.</p>'
    else:
        mop = '<p>No newer blocks within 1 km are due to reach their MOP in the next few years, so I don’t expect a wave of newer flats competing here.</p>'
    land = ctx['places'].land(b['ring'])
    rel = lambda at: (xy(at[1], at[0])[0] - land['here'][0], xy(at[1], at[0])[1] - land['here'][1])
    labels = {}
    for n, pts in ctx['station_pts'].items():
        c = rel((sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)))
        labels[station_label(n)] = c
    for n in [n for n in labels if n.endswith(' LRT') and n[:-3] + 'MRT' in labels]:
        del labels[n]  # one label where the MRT and LRT share a station
    named, beside = [], {}
    for i, (d, x) in enumerate(land['empty']):
        j = next((j for d, j in beside_plot(x, ctx) if j != k), None)
        if j:
            beside[i] = f' near Blk {j[0]} {street_name(j[1])}'
            named.append(((x['seen'] or {}).get('next_to') or j[0], rel(ctx['loc'][j]['at'])))
    names = {'water': 'Water', 'green': 'Park or open space', 'school': 'School', 'homes': 'Homes', 'other': 'Other uses'}
    ctx['maps'][k] = charts.zone_map(land['plots'], land['buildings'], land['home'], list(labels.items()), 400, named,
                                       [(w['ring'], LETTERS[i]) for i, (_, w) in enumerate(land['works'])])
    alt = f'Map of the land around {name}, showing what each plot is zoned for.' + (' Building sites and plots that could be built on are marked and listed beside it.' if land['empty'] or land['works'] else '')
    zone = f'<img class="blk-map" src="map.svg" alt="{e(alt)}" width="460" height="460" loading="lazy">'
    used = [kd for kd in ('homes', 'green', 'water', 'school', 'other') if any(p[1] == kd and not p[2] for p in land['plots'])]
    key = charts.legend([('This block', '#b54c2b', 'box')] + ([('Being built now', charts.SITE_FILL, 'box')] if land['works'] else []) + ([('Could be built on', '#b54c2b', 'box hatch')] if land['empty'] else []) + [(names[kd], charts.ZONE_FILL[kd], 'box') for kd in used])
    building = ''
    if land['works']:
        li = ''.join(f'<li><i>{LETTERS[i]}</i><span><strong>{e(w["title"])}</strong>{"Right beside the block" if d < 10 else f"About {d} m to the {w['dir']}"}. {e(w["note"])}</span></li>' for i, (d, w) in enumerate(land['works']))
        building = f'<h3>Being built now</h3><ol class="blk-plots">{li}</ol>'
    if land['empty']:
        li = ''
        for i, (d, x) in enumerate(land['empty'], 1):
            ratio = f' Plot ratio {x["ratio"]}.' if re.match(r'[\d.]+$', x['ratio'] or '') else ''
            now = x['seen']['note'] if x['seen'] else 'Building work is shown on the map.' if x['works'] else ''
            li += (f'<li><i>{i}</i><span><strong>{x["use"]}</strong>{"Right beside the block" if d < 10 else f"About {d} m to the {x['dir']}"}{"," + beside[i - 1] if i - 1 in beside else ""}. {x["area"] / 10000:.1f} hectares.{ratio} {e(now)}</span></li>')
        n = len(land['empty'])
        text = (f'<p>There {"is 1 plot" if n == 1 else f"are {n} plots"} within 300 m with little or nothing built on {"it" if n == 1 else "them"}, which could be built on one day. '
                f'If a unit’s view matters to you, check which way it faces first.</p><ol class="blk-plots">{li}</ol>')
        if any(x['zone'] == 'RESERVE SITE' for _, x in land['empty']):
            text += '<p class="blk-reserve"><strong>What’s a reserve site?</strong> It’s land URA hasn’t decided a use for yet. It usually takes a while before anything is built on one, because the use has to be decided first.</p>'
        checked = ('I checked these plots on aerial photos from 2025 and satellite images up to September 2026. ' if all(x['seen'] for _, x in land['empty'])
                   else 'I picked these plots because none of the building maps I used show a building there, so check what’s on site. ')
    else:
        checked = ''
        text = (f'<p>{"Apart from what’s being built now, " if land["works"] else ""}I found no empty plots zoned for building within 300 m, so {"another" if land["works"] else "a"} new block going up right in front looks unlikely. '
                'Existing sites can still be redeveloped.</p>')
    return (f'<section class="blk-section" id="future"><h2>What could change around here</h2>'
            f'<div class="blk-split"><div>{zone}{key}</div><div>{building}<h3>Land that could be built on</h3>{text}<h3>Newer flats reaching MOP</h3>{mop}</div></div>'
            f'<p class="blk-note">Zoning is from URA’s Master Plan 2025. It shows what land is planned for, not when anything will be built, and URA can change it. '
            f'{checked}Check the latest on <a href="https://eservice.ura.gov.sg/maps/" target="_blank" rel="noopener">URA SPACE</a>.</p></section>')


def page(k, b, ctx):
    blk, street = k
    name = f'Blk {blk} {street_name(street)}'
    town_label, town_path = b['town_label'], town_slug(b['town_label'])
    up_name, up_url, list_name, _ = crumbs_for(town_label)
    rows = sorted(ctx['window_sales'][k], key=lambda r: (r['month'], r['resale_price']), reverse=True)
    lease_start = b['lease_start']
    own = ctx['window_sales'][k] + ctx['older_sales'][k]
    lease_txt, lease_months = '', 0
    if own:
        last = max(own, key=lambda r: r['month'])
        m = re.match(r'(\d+) years?(?: (\d+) months?)?', last.get('remaining_lease') or '')
        if m:
            left = int(m.group(1)) * 12 + int(m.group(2) or 0) - ctx['months_since'](last['month'])
            lease_months = left
            lease_txt = f'{left // 12} years' + (f' {left % 12} month{"s" if left % 12 != 1 else ""}' if left % 12 else '') + f' left (lease from {lease_start})'
    if not lease_txt and lease_start:
        lease_months = (99 - (ctx["year"] - lease_start)) * 12
        lease_txt = f'about {99 - (ctx["year"] - lease_start)} years left (lease from {lease_start})'
    types_txt = ', '.join(lbl for key, lbl in SOLD_TYPES if int(b['info'].get(key) or 0) > 0)
    facts = [f'Postal code {b["postal"]}', f'Built {b["built"]}', lease_txt, f'{b["info"]["max_floor_lvl"]} storeys',
             f'{b["info"]["total_dwelling_units"]} homes', types_txt]
    st = ctx['stations'](b['at'])
    station_txt = ' · '.join(f'{station_label(n)}, about {d:,} m' for n, d in st)
    period = f'{month_label(ctx["months"][-1])} to {month_label(ctx["months"][0])}'

    same_age = ctx['same_age'](k, 400)
    same_age_rows = [r for j in same_age for r in ctx['window_sales'][j]]
    sections = []
    look = glance(k, b, ctx, lease_months, lease_start)
    trend = trend_section(k, b, ctx, name)
    around = [rent_section(k, b, ctx, name), schools_section(b, ctx['places'], name), nearby_section(b, ctx['places']), future_section(k, b, ctx, name)]
    if rows:
        title_note = f'{len(rows)} resale{"s" if len(rows) != 1 else ""} from {period}'
        sections.append(f'<section class="blk-section" id="prices"><h2>Prices at {e(name)}</h2><p class="blk-period">{title_note} · updated {ctx["updated"]}</p>{type_cards(rows)}</section>')
        sections += [look, trend, floors_section('Prices by floor', ctx['sales24'][k], ctx)]
        sections.append(f'<section class="blk-section" id="sales"><h2>All recent sales</h2>{sales_table(rows)}</section>')
        sections.append(compare_section(rows, ctx['town_sales'][b['town']], same_age_rows, town_label))
    else:
        has = {FLAT_TYPE[key] for key, _ in SOLD_TYPES if int(b['info'].get(key) or 0) > 0 and key in FLAT_TYPE}
        for years, radius in ((2, 400), (2, 800), (5, 800), (5, 1500), (10, 1500), (10, 3000)):
            comps = [r for j in ctx['same_age'](k, radius, years) for r in ctx['window_sales'][j] if r['flat_type'] in has]
            if len(comps) >= 5:
                break
        next_door = not ctx['town_sales'][b['town']]  # nothing in a new town like Tengah can be resold yet
        for years, radius in ((5, 2000), (10, 2000), (10, 4000)) if next_door else ():
            comps = [r for j in ctx['same_age'](k, radius, years, any_town=True) for r in ctx['window_sales'][j] if r['flat_type'] in has]
            if len(comps) >= 5:
                break
        ages = [ctx['loc'][(r['block'], r['street_name'])]['built'] for r in comps]
        built = f'built {min(ages)} to {max(ages)}' if comps and min(ages) != max(ages) else f'built {min(ages)}' if comps else ''
        kin = 'of a similar age ' if years == 2 else 'that are the closest in age '
        comps = sorted(comps, key=lambda r: (metres(ctx['loc'][(r['block'], r['street_name'])]['at'], b['at']), r['month']))
        earlier = sorted(ctx['older_sales'][k], key=lambda r: r['month'], reverse=True)[:3]
        if ctx['history'][k]:
            why = f'<strong>No resale at {e(name)} in the last six months.</strong> '
        elif b['built'] + 5 < ctx['year']:
            why = f'<strong>No resale at {e(name)} since at least January 2017.</strong> ' + ('Many of the homes here are studio apartments, which go back to HDB instead of being resold. ' if studios(b['info'])
                                                                                             else f'It only has {sold_homes(b["info"])} homes, so sales are rare. ' if sold_homes(b['info']) <= 30 else '')
        elif b['built'] + 5 > ctx['year']:
            why = f'<strong>{e(name)} hasn’t reached its MOP.</strong> It was completed in {b["built"]}, so flats here should start coming up for resale around {b["built"] + 5}. '
        else:
            why = f'<strong>No resale at {e(name)} yet.</strong> It was completed in {b["built"]}, so flats here are only now reaching their five-year MOP. '
        far = max((metres(ctx['loc'][(r['block'], r['street_name'])]['at'], b['at']) for r in comps), default=0)
        guide = 'the closest guide to prices here' if far <= 1500 else 'the closest I could find, so treat them as a rough guide'
        if comps and earlier and far > 800:
            guide += '. This block’s own last sales are listed further down'
        within = f'{radius} m' if radius < 1000 else f'{radius / 1000:g} km'
        notice = (f'<div class="blk-notice">{why}Below {"is 1 recent sale" if len(comps) == 1 else f"are {len(comps)} recent sales"} of the same flat types at {"blocks in the towns next door " if next_door else "nearby blocks "}{kin}({built}, within {within}), '
                  f'{"because nothing in " + town_label + " can be resold yet. Prices here could turn out quite different" if next_door else guide}.</div>' if comps else f'<div class="blk-notice">{why}I found no recent sales of the same flat types nearby, so message me for a valuation.</div>')
        sections.append(f'<section class="blk-section" id="prices"><h2>Prices near {e(name)}</h2><p class="blk-period">Sales from {period} · updated {ctx["updated"]}</p>{notice}{type_cards(comps) if comps else ""}</section>')
        if earlier:
            sections.append(f'<section class="blk-section" id="last"><h2>Last sales at this block</h2>{sales_table(earlier)}</section>')
        sections += [look, trend]
        if comps:
            sections.append(floors_section('Prices by floor nearby', comps, ctx, nearby=True))
        shown = comps[:20]
        more = f'<p class="blk-note">Showing the {len(shown)} closest of {len(comps)} sales. The prices above use all of them.</p>' if len(comps) > len(shown) else ''
        if comps:
            sections.append(f'<section class="blk-section" id="sales"><h2>Recent sales at {"same-age" if years == 2 else "nearby"} blocks{" nearby" if years == 2 else ""}</h2>{sales_table(shown, True, b, ctx["loc"])}{more}</section>')
    sections += around
    ids = set(re.findall(r'<section class="blk-section" id="([a-z]+)"', ''.join(sections)))
    jump = ''.join(f'<a href="#{i}">{t}</a>' for i, t in (('prices', 'Prices'), ('trend', 'Five-year trend'), ('floors', 'By floor'), ('sales', 'Recent sales'), ('rent', 'Rent'),
                                                          ('schools', 'Schools'), ('nearby', 'Nearby'), ('future', 'What could change')) if i in ids)

    near = ctx['nearest'](k, 8)
    near_html = ''.join(f'<li><a href="{href(j, b, ctx["loc"])}"><strong>Blk {e(j[0])}</strong> {e(street_name(j[1]))}</a>'
                        f'<span>Built {ctx["loc"][j]["built"]} · {round(d / 10) * 10} m · {plural(len(ctx["window_sales"][j]), "sale") if ctx["window_sales"][j] else "no sales"} in 6 months</span></li>'
                        for d, j in near)
    sell_text = urllib.parse.quote(f'Hi Ammon, I own a flat at {name}. Could I get a valuation?')
    buy_text = urllib.parse.quote(f'Hi Ammon, I\'m looking to buy around {name}. Can we chat?')
    quota_text = urllib.parse.quote(f'Hi Ammon, could you check the EIP quota for {name}?')
    if not lease_start and not ctx['history'][k] and not studios(b['info']) and b['built'] + 5 < ctx['year']:
        lease_months = (99 - (ctx['year'] - b['built'])) * 12
        lease_txt = f'about {lease_months // 12} years left on its lease'
    old_enough = 95 - lease_months // 12 if lease_months else 0  # the age at which the lease lasts until 95
    cover = (f'Here, that means a youngest buyer aged about {old_enough} or older. If you’re younger, the amounts are pro-rated, so work out your numbers before you make an offer.' if old_enough >= 25
             else 'If it doesn’t, the amounts are pro-rated, so it’s worth checking your own case.')
    lease_note = (f'<section class="blk-section blk-lease"><h2>Lease and financing</h2><p>This block has {lease_txt}. You can use CPF and take an HDB loan in full '
                  f'when the remaining lease covers the youngest buyer to age 95. {cover}</p></section>') if lease_txt else ''
    main = f'''<main id="main-content" class="blk-page">
<header class="blk-hero"><div class="blk-wrap">
  <div class="breadcrumbs"><a href="/">Home</a><span class="crumb-sep">›</span><a href="{up_url}">{up_name}</a><span class="crumb-sep">›</span><a href="/blocks/{town_path}/">{list_name}</a><span class="crumb-sep">›</span>{e(name)}</div>
  <h1>{e(name)} <em>resale prices</em></h1>
  <ul class="blk-facts">{"".join(f"<li>{e(f)}</li>" for f in facts if f)}</ul>
  {f'<p class="blk-transport">Nearest stations: {e(station_txt)} (straight-line distance)</p>' if station_txt else ''}
  {f'<p class="blk-transport">{RAIL_NEWS[b["town_label"]]}</p>' if b['town_label'] in RAIL_NEWS else ''}
  <div class="blk-jump" role="navigation" aria-label="On this page">{jump}</div>
</div></header>
<div class="blk-wrap">
{"".join(sections)}
<section class="blk-section blk-cta" aria-label="Talk to Ammon">
  <article><h2>Own a flat here?</h2><p>Send me your floor and flat type, and I’ll give you a free valuation based on {"this block’s recent sales and its nearby comparables" if ctx["window_sales"][k] else "recent sales at the closest blocks"}.</p>
  <a class="blk-button" href="https://wa.me/6580989441?text={sell_text}" target="_blank" rel="noopener">Get a free valuation ↗</a></article>
  <article><h2>Looking to buy around here?</h2><p>Tell me your budget and what matters most, and I’ll plan viewings around it. I’ll also tell you what I think each flat is worth.</p>
  <a class="blk-button blk-button-light" href="https://wa.me/6580989441?text={buy_text}" target="_blank" rel="noopener">Chat with me on WhatsApp ↗</a></article>
</section>
<div class="blk-two">{lease_note}
<section class="blk-section blk-lease"><h2>Ethnic quota (EIP)</h2><p>Every block has limits by ethnic group, and for Singapore PRs who aren’t Malaysian. They’re updated each month, and they affect who can buy here and who you can sell to. Message me and I’ll check the latest for this block.</p>
<a class="blk-link" href="https://wa.me/6580989441?text={quota_text}" target="_blank" rel="noopener">Ask me to check this block’s quota ↗</a></section></div>
<section class="blk-section"><h2>Nearby blocks</h2><ul class="blk-near">{near_html}</ul><a class="blk-link" href="/blocks/{town_path}/">See every block in {town_label}</a></section>
<p class="blk-source">Sources: HDB resale prices, rental approvals, property, building and car park data, URA Master Plan 2025, LTA station exits, NEA hawker centres, MOE schools and ECDA preschools, all from data.gov.sg under the
<a href="https://data.gov.sg/open-data-licence" target="_blank" rel="noopener">Open Data Licence</a>. School grounds, shops, parks and some buildings are © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a>. Updated {ctx["updated"]}.
Prices are indicative: each flat’s value depends on its floor, facing, condition and layout.</p>
</div>
</main>'''
    description = (f'HDB resale prices at {name}, {town_label}: recent sales by floor, the five-year trend, rents, primary schools within 1 km, and what could be built nearby.')
    return name, description, main


def render(k, b, ctx, shell):
    name, description, main = page(k, b, ctx)
    town_path = town_slug(b['town_label'])
    url = f'https://www.ammonlim.com/blocks/{town_path}/{slug(*k)}/'
    up_name, up_url, _, list_name = crumbs_for(b['town_label'])
    crumbs = json.dumps({'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
        {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': 'https://www.ammonlim.com/'},
        {'@type': 'ListItem', 'position': 2, 'name': up_name, 'item': f'https://www.ammonlim.com{up_url}'},
        {'@type': 'ListItem', 'position': 3, 'name': list_name, 'item': f'https://www.ammonlim.com/blocks/{town_path}/'},
        {'@type': 'ListItem', 'position': 4, 'name': name, 'item': url}]}, indent=1)
    return document(f'{name} ({b["postal"]}) HDB Resale Prices | Ammon Lim', description, url, crumbs, main, shell)


def document(title, description, url, crumbs, main, shell):
    head = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{e(title)}</title>
<meta name="description" content="{e(description)}">
<meta name="author" content="Ammon Lim">
<meta name="robots" content="index, follow, max-image-preview:large">
<link rel="canonical" href="{url}">
<meta property="og:type" content="website">
<meta property="og:url" content="{url}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(description)}">
<meta property="og:image" content="https://www.ammonlim.com/ammon-lim-profile-hires.jpg">
<meta property="og:locale" content="en_SG">
<meta property="og:site_name" content="Ammon Lim · Property Agent">
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
<link rel="stylesheet" href="/styles.css?v=20260930b">
<link rel="stylesheet" href="/refresh.css?v=20261010green">
<link rel="stylesheet" href="/analytics.css?v=20261026a">
<link rel="stylesheet" href="/blocks/blocks.css?v=20261222c">
<script type="application/ld+json">
{crumbs}
</script>
<script src="/analytics.js?v=20261221b" defer></script>
<script src="/blocks/blocks.js?v=20261222c" defer></script>
</head>
'''
    return head + shell['top'] + main + shell['bottom']


def load_blocks(cache):
    """Every block with sold flats in every town: {(block, street): details}, with its location and postal code."""
    by_no, outlines = collections.defaultdict(list), {}
    for f in geojson(BUILDINGS, cache / 'geo/hdb-buildings.geojson'):
        p, at, ring = f['properties'], centroid(f['geometry']), max(outer_rings(f['geometry']), key=len)
        by_no[p['BLK_NO']].append((p['POSTAL_COD'], p['ST_COD'], at, ring))
        outlines[(p['BLK_NO'], p['POSTAL_COD'])] = (at, ring)
    todo = [(r, t) for code, t in TOWNS.items() for r in datastore(INFO, {'bldg_contract_town': code}, cache / f'blocks/{code}.json')
            if r['residential'] == 'Y' and sold_homes(r) and (r['blk_no'], r['street']) not in LEFT_OUT]  # rental-only blocks have nothing to resell
    # The map has a code for each street instead of its name. Blocks that match only one building show which code goes with which street.
    found = lambda r, t: [x for x in by_no.get(r['blk_no'], []) if x[0].startswith(t[2])]
    votes = collections.defaultdict(collections.Counter)
    for r, t in todo:
        hits = found(r, t)
        if len(hits) == 1:
            votes[r['street']][hits[0][1]] += 1
    code_of = {street: c.most_common(1)[0][0] for street, c in votes.items()}
    taken = {c: street for street, c in code_of.items()}
    loc = {}
    for r, t in todo:
        town, label, _, region = t
        hits = found(r, t)
        if len(hits) > 1:
            hits = [x for x in hits if x[1] == code_of.get(r['street'])] or [x for x in hits if taken.get(x[1], r['street']) == r['street']]
        if len(hits) != 1:
            print('skip (location not found):', town, r['blk_no'], r['street'], [x[:2] for x in found(r, t)])
            continue
        postal, _, at, ring = hits[0]
        loc[(r['blk_no'], r['street'])] = {'town': town, 'town_label': label, 'region': region, 'info': r, 'postal': postal, 'at': at, 'ring': ring,
                                           'box': box(ring), 'built': int(r['year_completed']), 'lease_start': None}
    return loc, outlines


def load_sales(region, loc, latest, months, cache):
    """Resale transactions since 2017 and rents over the last year. Recent prices use the last six months; older sales fill in the trend
    and the last-sold list. Towns outside the region only need their recent sales, for the blocks just over the border."""
    months24, window = set(months_back(latest, 24)), set(months_back(latest, months))
    y, m = map(int, latest.split('-'))
    last_q = y * 4 + (m - 1) // 3
    quarters = [f'{q // 4}-Q{q % 4 + 1}' for q in range(last_q - 19, last_q + 1)]
    q_of = lambda mo: f'{mo[:4]}-Q{(int(mo[5:]) - 1) // 3 + 1}'
    sales, older, sales24, history, town_sales = (collections.defaultdict(list) for _ in range(5))
    by_quarter = collections.defaultdict(list)
    for town, _, _, where in TOWNS.values():
        for r in town_records(RESALE, town, cache / f'history/{town}.json'):
            k = (r['block'], r['street_name'])
            if r['month'] > latest:
                continue
            if where != region:
                if r['month'] in window and k in loc:
                    sales[k].append(r)
                continue
            by_quarter[(r['town'], r['flat_type'], q_of(r['month']))].append(float(r['resale_price']))
            if k not in loc:
                continue
            history[k].append(r)
            loc[k]['lease_start'] = loc[k]['lease_start'] or int(r['lease_commence_date'])
            if r['month'] in months24:
                sales24[k].append(r)
                if r['month'] in window:
                    sales[k].append(r)
                    town_sales[r['town']].append(r)
                else:
                    older[k].append(r)

    rents, town_rents = collections.defaultdict(list), collections.defaultdict(list)
    rent_rows = [r for town, *_ in TOWNS.values() for r in town_records(RENT, town, cache / f'rent/{town}.json')]
    rent_months = months_back(max(r['rent_approval_date'] for r in rent_rows), 12)
    for r in rent_rows:
        if r['rent_approval_date'] in rent_months:
            rents[(r['block'], r['street_name'])].append(r)
            town_rents[r['town']].append(r)

    # How often flats change hands: blocks old enough to have been sellable for the whole two years
    turnover = {}
    for town in {t[0] for t in TOWNS.values() if t[3] == region}:
        old_enough = [k for k, b in loc.items() if b['town'] == town and b['built'] <= int(latest[:4]) - 7]
        homes = sum(sold_homes(loc[k]['info']) - studios(loc[k]['info']) for k in old_enough)
        turnover[town] = sum(len(sales24[k]) for k in old_enough) / homes / 2 * 100 if homes else 0
    return {'window_sales': sales, 'older_sales': older, 'sales24': sales24, 'history': history, 'town_sales': town_sales, 'quarters': quarters,
            'town_quarter': {key: statistics.median(v) for key, v in by_quarter.items() if len(v) >= 5}, 'rents': rents, 'town_rents': town_rents,
            'rent_months': rent_months, 'turnover': turnover, 'months': sorted(window, reverse=True)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cache', required=True)
    ap.add_argument('--only', nargs='*', help='"BLK STREET" pairs to build, e.g. "308A PUNGGOL WALK"')
    ap.add_argument('--region', choices=list(REGIONS), help='build one region (default: each in turn)')
    ap.add_argument('--months', type=int, default=6)
    ap.add_argument('--latest', help='latest month in the data, YYYY-MM (default: this month)')
    ap.add_argument('--out', default=str(ROOT), help='folder to write to (default: this site)')
    ap.add_argument('--plots', help='only write the list of plots to check to this file')
    args = ap.parse_args()
    cache = pathlib.Path(args.cache)
    latest = args.latest or date.today().strftime('%Y-%m')
    loc, outlines = load_blocks(cache)

    station_pts = collections.defaultdict(list)
    for f in geojson(EXITS, cache / 'geo/mrt-exits.geojson'):
        lon, lat = f['geometry']['coordinates'][:2]
        station_pts[STATION_NAMES.get(f['properties']['STATION_NA'], f['properties']['STATION_NA'])].append((lat, lon))

    def stations(at, n=2):
        best = sorted((min(metres(at, p) for p in pts), name) for name, pts in station_pts.items())
        return [(name, round(d / 10) * 10) for d, name in best[:n]]

    def same_age(k, radius, years=2, any_town=False):
        here = loc[k]
        return [j for j, b in loc.items() if j != k and (any_town or b['town'] == here['town']) and abs(b['built'] - here['built']) <= years
                and metres(b['at'], here['at']) <= radius]

    def nearest(k, n):
        here = loc[k]
        return sorted((metres(b['at'], here['at']), j) for j, b in loc.items() if j != k)[:n]

    def months_since(m):
        y1, m1 = map(int, m.split('-'))
        y2, m2 = map(int, latest.split('-'))
        return (y2 - y1) * 12 + (m2 - m1)

    template = (ROOT / 'towns/punggol/index.html').read_text()
    body = template[template.index('<body>'):]
    shell = {'top': body[:body.index('<!-- ─── PAGE HEADER ─── -->')], 'bottom': body[body.index('</main>') + len('</main>'):]}
    base = {'out': pathlib.Path(args.out), 'station_pts': station_pts, 'months_since': months_since, 'loc': loc, 'stations': stations,
            'same_age': same_age, 'nearest': nearest, 'year': int(latest[:4]), 'updated': date.today().strftime('%-d %b %Y')}
    wanted = {tuple(s.split(' ', 1)) for s in (args.only or [])}
    for region in [args.region] if args.region else REGIONS:
        todo = [k for k in sorted(loc) if loc[k]['region'] == region and (not wanted or k in wanted)]
        if todo:
            build_region(region, todo, base, shell, outlines, latest, args, bool(wanted))
    if not wanted and not args.plots:
        write_hub(base, shell)
        write_sitemap(loc, base['out'])


def build_region(region, todo, base, shell, outlines, latest, args, partial):
    south, west, north, east = REGIONS[region]
    cache = pathlib.Path(args.cache)
    places = Places(cache, {key: ring for key, (at, ring) in outlines.items() if south < at[0] < north and west < at[1] < east}, region,
                    [b['at'] for b in base['loc'].values() if b['region'] == region])
    if places.missing_schools:
        print('primary schools with no grounds on the map:', ', '.join(places.missing_schools))
    if args.plots:
        list_plots(todo, base['loc'], places, pathlib.Path(args.plots))
        return
    ctx = {**base, 'maps': {}, 'beside': {}, 'places': places, **load_sales(region, base['loc'], latest, args.months, cache)}
    jobs = max(1, min(os.cpu_count() // 2, 5)) if len(todo) > 40 else 1
    if jobs == 1:
        for k in todo:
            write_block(k, base['loc'][k], ctx, shell)
    else:
        gc.collect()
        gc.freeze()  # let the workers share this memory instead of each copying it
        with multiprocessing.get_context('fork').Pool(jobs, _start, (ctx, shell)) as pool:
            for n, _ in enumerate(pool.imap_unordered(_one, todo, chunksize=8), 1):
                if n % 200 == 0:
                    print(n, 'done', flush=True)
        gc.unfreeze()
    if not partial:
        for town, label, _, where in TOWNS.values():
            if where == region:
                write_town(town, label, ctx, shell)
    print(f'{region}: {len(todo)} block pages', flush=True)


def list_plots(todo, loc, places, out):
    """Every plot the pages would list, so each one can be checked on an aerial photo (see scripts/block_plots.json)."""
    found = {}
    for k in todo:
        for d, x in places.empty_near(loc[k]['ring']):
            c = centre(x['ring'])
            f = found.setdefault(id(x['zone_item']), {'at': [round(c[1] / KY + ORIGIN[1], 5), round(c[0] / KX + ORIGIN[0], 5)], 'zone': x['zone'], 'ratio': x['ratio'], 'area': round(x['area']), 'works': x['works'],
                                                      'seen': bool(x['seen']), 'blocks': 0, 'nearest': (9999, ''), 'ring': [[round(p[1] / KY + ORIGIN[1], 6), round(p[0] / KX + ORIGIN[0], 6)] for p in x['ring']]})
            f['blocks'] += 1
            f['nearest'] = min(f['nearest'], (d, ' '.join(k)))
    out.write_text(json.dumps(sorted(found.values(), key=lambda f: f['at'], reverse=True)))
    print(len(found), 'plots')


def save(path, text):
    """Write a file only when it has changed, so an update doesn't touch thousands of files for nothing."""
    if not path.exists() or path.read_text() != text:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def write_block(k, b, ctx, shell):
    out = ctx['out'] / 'blocks' / town_slug(b['town_label']) / slug(*k)
    save(out / 'index.html', render(k, b, ctx, shell))
    save(out / 'map.svg', ctx['maps'].pop(k))


def _start(ctx, shell):
    global CTX, SHELL
    CTX, SHELL = ctx, shell


def _one(k):
    write_block(k, CTX['loc'][k], CTX, SHELL)


def write_town(town, label, ctx, shell):
    """The list of every block in a town, by street."""
    mine = [(k, b) for k, b in ctx['loc'].items() if b['town'] == town]
    streets = collections.defaultdict(list)
    for k, b in mine:
        streets[k[1]].append((k, b))
    number = lambda k: (int(re.match(r'\d+', k[0]).group()), k[0])
    sales = sum(len(ctx['window_sales'][k]) for k, _ in mine)
    body = ''
    for street in sorted(streets, key=street_name):
        items = ''
        for k, b in sorted(streets[street], key=lambda x: number(x[0])):
            n = len(ctx['window_sales'][k])
            note = plural(n, 'sale') if n else 'before MOP' if not ctx['history'][k] and b['built'] + 5 > ctx['year'] else 'no recent sale'
            items += f'<li data-find="{e((k[0] + " " + street_name(street) + " " + b["postal"]).lower())}"><a href="{slug(*k)}/"><strong>{e(k[0])}</strong><span>{b["built"]} · {note}</span></a></li>'
        body += f'<section class="blk-section blk-street"><h2>{e(street_name(street))}</h2><ul class="blk-index">{items}</ul></section>'
    period = f'{month_label(ctx["months"][-1])} to {month_label(ctx["months"][0])}'
    up_name, up_url, list_name, long_name = crumbs_for(label)
    main = f'''<main id="main-content" class="blk-page">
<header class="blk-hero"><div class="blk-wrap">
  <div class="breadcrumbs"><a href="/">Home</a><span class="crumb-sep">›</span><a href="{up_url}">{up_name}</a><span class="crumb-sep">›</span>{list_name}</div>
  <h1>{label} HDB prices <em>block by block</em></h1>
  <p class="blk-intro">Pick your block to see its recent sales, five-year trend, rents, primary schools and what could be built nearby. There are {len(mine)} blocks here, {f'with {sales:,} resales from {period}' if sales else 'and none has reached its MOP yet'}.</p>
  <label class="blk-find"><span>Find a block</span><input type="search" placeholder="Block number, street or postal code" autocomplete="off" data-find-input></label>
  <p class="blk-find-none" hidden>No block matches that. Try just the number, like {e(sorted(mine, key=lambda x: number(x[0]))[0][0][0])}.</p>
</div></header>
<div class="blk-wrap">
{body}
<p class="blk-source">Each block shows the year it was completed{f' and its resales from {period}' if sales else ''}. Source: HDB data from data.gov.sg under the
<a href="https://data.gov.sg/open-data-licence" target="_blank" rel="noopener">Open Data Licence</a>. Updated {ctx["updated"]}.</p>
</div>
</main>'''
    url = f'https://www.ammonlim.com/blocks/{town_slug(label)}/'
    crumbs = json.dumps({'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
        {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': 'https://www.ammonlim.com/'},
        {'@type': 'ListItem', 'position': 2, 'name': up_name, 'item': f'https://www.ammonlim.com{up_url}'},
        {'@type': 'ListItem', 'position': 3, 'name': long_name, 'item': url}]}, indent=1)
    text = f'Resale prices for all {len(mine)} HDB blocks in {label}: recent sales, five-year trends, rents, primary schools and future plans for each block.'
    save(ctx['out'] / 'blocks' / town_slug(label) / 'index.html', document(f'{label} HDB Prices by Block | Ammon Lim', text, url, crumbs, main, shell))


def write_hub(ctx, shell):
    """The list of towns, each linking to its own list of blocks."""
    cards = ''
    for town, label, *_ in sorted(TOWNS.values(), key=lambda t: t[1]):
        mine = [b for b in ctx['loc'].values() if b['town'] == town]
        years = [b['built'] for b in mine]
        cards += (f'<li><a href="{town_slug(label)}/"><strong>{label}</strong><span>{len(mine):,} blocks, built {min(years)} to {max(years)}</span></a></li>')
    main = f'''<main id="main-content" class="blk-page">
<header class="blk-hero"><div class="blk-wrap">
  <div class="breadcrumbs"><a href="/">Home</a><span class="crumb-sep">›</span>Block prices</div>
  <h1>HDB prices <em>block by block</em></h1>
  <p class="blk-intro">Every block has its own page, with its recent sales, five-year trend, rents, primary schools and what could be built nearby. Pick a town to find yours. I’ve started with the non-mature towns, and the rest will follow.</p>
</div></header>
<div class="blk-wrap">
<section class="blk-section"><h2>Pick a town</h2><ul class="blk-towns">{cards}</ul></section>
<p class="blk-source">Source: HDB data from data.gov.sg under the <a href="https://data.gov.sg/open-data-licence" target="_blank" rel="noopener">Open Data Licence</a>. Updated {ctx["updated"]}.</p>
</div>
</main>'''
    url = 'https://www.ammonlim.com/blocks/'
    crumbs = json.dumps({'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
        {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': 'https://www.ammonlim.com/'},
        {'@type': 'ListItem', 'position': 2, 'name': 'Block prices', 'item': url}]}, indent=1)
    text = 'Resale prices for HDB blocks in Singapore\u2019s non-mature towns: recent sales, five-year trends, rents, primary schools and future plans for each block.'
    save(ctx['out'] / 'blocks/index.html', document('HDB Resale Prices by Block | Ammon Lim', text, url, crumbs, main, shell))


def write_sitemap(loc, out):
    """Block pages get their own sitemap, so Search Console reports on them separately."""
    today = date.today().isoformat()
    urls = ['blocks/'] + [f'blocks/{town_slug(t[1])}/' for t in TOWNS.values()] + [f'blocks/{town_slug(b["town_label"])}/{slug(*k)}/' for k, b in sorted(loc.items(), key=lambda x: (x[1]['town'], x[0][1], x[0][0]))]
    rows = ''.join(f'  <url><loc>https://www.ammonlim.com/{u}</loc><lastmod>{today}</lastmod></url>\n' for u in urls)
    save(out / 'sitemap-blocks.xml', f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{rows}</urlset>\n')


if __name__ == '__main__':
    main()
