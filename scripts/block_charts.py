"""Charts for the HDB block pages, drawn as plain HTML and SVG when the pages are built.

No chart library: each function returns markup that works without JavaScript. /blocks/blocks.js only adds the
hover labels (read from data-tip). Every chart has its figures in text or a table on the same page.
"""
import collections, html, math

# One colour per flat type, the same on every page. Checked for colour-blind safety side by side on white.
TYPE_COLOUR = {'1 ROOM': '#7d8a80', '2 ROOM': '#9a4f8c', '3 ROOM': '#c9921a', '4 ROOM': '#b54c2b', '5 ROOM': '#1c9272',
               'EXECUTIVE': '#3f74c4', 'MULTI-GENERATION': '#7d8a80'}
INK, MUTED, LINE, SOFT, TRACK = '#26372d', '#5f6a61', '#dfe3d8', '#edf1e9', '#e3e8de'
e = lambda s: html.escape(str(s), quote=True)
f1 = lambda v: f'{v:.1f}'.rstrip('0').rstrip('.')


def short_money(v):
    return f'${v / 1e6:.2f}m' if v >= 999500 else f'${round(v / 1000)}k'


def ticks(lo, hi, n=4):
    span = max(hi - lo, 1)
    raw = span / n
    mag = 10 ** math.floor(math.log10(raw))
    step = next(s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= raw)
    a, b = math.floor(lo / step) * step, math.ceil(hi / step) * step
    return [a + i * step for i in range(round((b - a) / step) + 1)]


# ─── Circle charts ────────────────────────────────────────────────────────────
def _arc(cx, cy, r, a0, a1):
    p = lambda a: (cx + r * math.sin(a), cy - r * math.cos(a))
    (x0, y0), (x1, y1) = p(a0), p(a1)
    return f'M{x0:.2f} {y0:.2f}A{r} {r} 0 {1 if a1 - a0 > math.pi else 0} 1 {x1:.2f} {y1:.2f}'


def _ring(label, body, big, small):
    return (f'<svg class="blk-ring" viewBox="0 0 160 160" role="img" aria-label="{e(label)}">{body}'
            f'<text x="80" y="{80 if small else 88}" class="blk-ring-big">{e(big)}</text>'
            + (f'<text x="80" y="101" class="blk-ring-small">{e(small)}</text>' if small else '') + '</svg>')


def donut(parts, big, small):
    """parts: [(name, value, colour)]"""
    total = sum(v for _, v, _ in parts)
    gap = 2 / 64 if len(parts) > 1 else 0
    a, body = 0, ''
    for name, v, colour in parts:
        sweep = v / total * 2 * math.pi
        tip = f'{name}: {v:,} of {total:,} ({round(v / total * 100)}%)'
        if len(parts) == 1:
            body += f'<circle cx="80" cy="80" r="64" fill="none" stroke="{colour}" stroke-width="20" data-tip="{e(tip)}"/>'
        else:
            body += f'<path d="{_arc(80, 80, 64, a + gap / 2, max(a + sweep - gap / 2, a + gap / 2 + .01))}" fill="none" stroke="{colour}" stroke-width="20" data-tip="{e(tip)}"/>'
        a += sweep
    return _ring(', '.join(f'{n} {v:,}' for n, v, _ in parts), body, big, small)


def meter(share, colour, big, small, tip):
    share = max(0, min(share, 1))
    body = f'<circle cx="80" cy="80" r="64" fill="none" stroke="{TRACK}" stroke-width="20"/>'
    if share >= .999:
        body += f'<circle cx="80" cy="80" r="64" fill="none" stroke="{colour}" stroke-width="20" data-tip="{e(tip)}"/>'
    elif share > 0:
        body += f'<path d="{_arc(80, 80, 64, 0, share * 2 * math.pi)}" fill="none" stroke="{colour}" stroke-width="20" data-tip="{e(tip)}"/>'
    return _ring(tip, body, big, small)


def legend(items):
    return '<ul class="blk-legend">' + ''.join(
        f'<li><i class="{kind}" style="--c:{colour}"></i>{e(name)}</li>' for name, colour, kind in items) + '</ul>'


# ─── Every sale, by floor and price ───────────────────────────────────────────
def floor_dots(sales, bands, types, label):
    """sales: [(band, flat_type, price, is_recent, tip)]; bands from low to high."""
    prices = [s[2] for s in sales]
    ax = ticks(min(prices), max(prices), 5)
    lo, hi = ax[0], ax[-1]
    pos = lambda v: (v - lo) / (hi - lo) * 100
    rows = ''
    for band in reversed(bands):
        here = sorted((s for s in sales if s[0] == band), key=lambda s: s[2])
        dots, lanes = '', []
        for _, t, price, recent, tip in here:
            x = pos(price)
            lane = next((i for i, last in enumerate(lanes) if x - last > 3.4), len(lanes))
            lanes[lane:lane + 1] = [x]
            dots += (f'<i class="blk-dot{"" if recent else " old"}" style="left:{x:.2f}%;--l:{lane};--c:{TYPE_COLOUR.get(t, INK)}" data-tip="{e(tip)}"></i>')
        n = max(len(lanes), 1)
        rows += f'<div class="blk-floor" style="--n:{n}"><span>{e(band.replace(" TO ", " to "))}</span><div class="blk-lane">{dots}</div></div>'
    grid = ''.join(f'<b style="left:{pos(v):.2f}%"></b>' for v in ax)
    axis = ''.join(f'<span style="left:{pos(v):.2f}%">{short_money(v)}</span>' for v in ax)
    return (f'<div class="blk-floors" role="img" aria-label="{e(label)}"><div class="blk-floors-grid">{grid}</div>{rows}'
            f'<div class="blk-floors-axis">{axis}</div></div>')


# ─── Trend: the town's median line, with this block's sales as dots ───────────
def trend(quarters, line, dots, colour, label, town):
    """quarters: ['2022-Q1', ...]; line: {quarter: median}; dots: [(quarter position as a float, price, tip)]"""
    W, H, L, R, T, B = 340, 214, 44, 12, 14, 26
    vals = list(line.values()) + [d[1] for d in dots]
    ax = ticks(min(vals), max(vals), 5)
    n = len(quarters)
    x = lambda q: L + (q + .5) / n * (W - L - R)
    y = lambda v: T + (ax[-1] - v) / (ax[-1] - ax[0]) * (H - T - B)
    out = ''.join(f'<line x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="g"/><text x="{L - 6}" y="{y(v) + 3.5:.1f}" class="t" text-anchor="end">{short_money(v)}</text>' for v in ax)
    for i, q in enumerate(quarters):
        if q.endswith('Q1'):
            out += f'<text x="{L + (i + 2) / n * (W - L - R):.1f}" y="{H - 8}" class="t" text-anchor="middle">{q[:4]}</text>'
    pts = [(x(i), y(line[q])) for i, q in enumerate(quarters) if q in line]
    out += f'<path d="M{"L".join(f"{a:.1f} {b:.1f}" for a, b in pts)}" class="town"/>'
    for i, q in enumerate(quarters):
        if q in line:
            out += f'<rect x="{x(i) - (W - L - R) / n / 2:.1f}" y="{T}" width="{(W - L - R) / n:.1f}" height="{H - T - B}" fill="transparent" data-tip="{e(f"{town} median, {q[5:]} {q[:4]}: ${line[q]:,.0f}")}"/>'
    for q, price, tip in dots:
        out += f'<circle cx="{x(q - .5):.1f}" cy="{y(price):.1f}" r="4.5" fill="{colour}" stroke="#fff" stroke-width="1.5" data-tip="{e(tip)}"/>'
    return f'<svg class="blk-trend" viewBox="0 0 {W} {H}" role="img" aria-label="{e(label)}">{out}</svg>'


# ─── Bars (plain HTML, so the text stays readable on phones) ──────────────────
def bars(rows, top=None):
    """rows: [(name, value, shown value, css class, note)]"""
    top = top or max(r[1] for r in rows)
    return '<div class="blk-bars">' + ''.join(
        f'<div class="blk-bar {cls}"><span class="n">{e(name)}{f"<small>{e(note)}</small>" if note else ""}</span>'
        f'<span class="b"><i style="--v:{max(v / top, .005):.3f}" data-tip="{e(f"{name}: {shown}")}"></i><strong>{e(shown)}</strong></span></div>'
        for name, v, shown, cls, note in rows) + '</div>'


# ─── Maps ─────────────────────────────────────────────────────────────────────
def simplify(pts, tol):
    if len(pts) < 4:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (x0, y0), (x1, y1) = pts[a], pts[b]
        dx, dy = x1 - x0, y1 - y0
        L = math.hypot(dx, dy)
        best, at = 0, None
        for i in range(a + 1, b):
            d = abs(dy * (pts[i][0] - x0) - dx * (pts[i][1] - y0)) / L if L else math.hypot(pts[i][0] - x0, pts[i][1] - y0)
            if d > best:
                best, at = d, i
        if best > tol:
            keep[at] = True
            stack += [(a, at), (at, b)]
    return [p for p, k in zip(pts, keep) if k]


def school_rings(schools, label):
    """schools: [(number, metres, bearing in radians, name, band)] around the block; rings at 1 km and 2 km."""
    c, k = 170, 150 / 2000
    out = f'<circle cx="{c}" cy="{c}" r="150" fill="#f7f8f4" stroke="{LINE}"/><circle cx="{c}" cy="{c}" r="75" fill="{SOFT}" stroke="#a9b7a6"/>'
    out += f'<text x="{c}" y="{c - 79}" class="t" text-anchor="middle">1 km</text><text x="{c}" y="{c - 154}" class="t" text-anchor="middle">2 km</text>'
    placed = []
    for num, d, brg, name, band in schools:
        x, y = c + d * k * math.sin(brg), c - d * k * math.cos(brg)
        for _ in range(40):  # nudge apart numbers that would sit on top of each other
            hit = next(((a, b) for a, b in placed + [(c, c)] if math.hypot(x - a, y - b) < 18), None)
            if not hit:
                break
            ang = math.atan2(y - hit[1], x - hit[0]) if (x, y) != hit else brg
            x, y = hit[0] + 18.5 * math.cos(ang), hit[1] + 18.5 * math.sin(ang)
        placed.append((x, y))
        out += (f'<g data-tip="{e(f"{name}, about {d:,} m")}"><circle cx="{x:.1f}" cy="{y:.1f}" r="9" class="s{band}"/>'
                f'<text x="{x:.1f}" y="{y + 3.6:.1f}" class="k{band}" text-anchor="middle">{num}</text></g>')
    out += f'<circle cx="{c}" cy="{c}" r="6" fill="#b54c2b" stroke="#fff" stroke-width="2" data-tip="This block"/>'
    return f'<svg class="blk-map" viewBox="0 0 340 340" role="img" aria-label="{e(label)}">{out}</svg>'


def marker_spot(ring, taken):
    """The roomiest visible spot inside a plot (in map units), clear of labels that are already placed."""
    best, at = -1, None
    edges = [(ring[i - 1], ring[i]) for i in range(len(ring))]
    for x in range(12, 350, 6):
        for y in range(12, 350, 6):
            c = False
            for (ax, ay), (bx, by) in edges:
                if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
                    c = not c
            if not c:
                continue
            room = min([x, y, 360 - x, 360 - y] + [_edge(x, y, a, b) for a, b in edges])
            if any(l - 11 < x < r + 11 and t - 11 < y < b + 11 for l, t, r, b in taken):
                room -= 200
            if at is None or room > best:
                best, at = room, (x, y)
    if at:
        return at
    x, y = min(ring, key=lambda p: math.hypot(p[0] - 180, p[1] - 180))
    return min(max(x, 14), 346), min(max(y, 14), 346)


def _edge(x, y, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0, min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / L))
    return math.hypot(x - a[0] - t * dx, y - a[1] - t * dy)


SITE_FILL = '#eebb55'
ZONE_FILL = {'homes': '#f0ece2', 'green': '#cfe0c3', 'water': '#bdd8e4', 'school': '#efe3bd', 'other': '#e4e2db'}


def _clip(ring, lo=-6, hi=366):
    """Cut an outline to the edges of the map (Sutherland-Hodgman)."""
    for axis, edge, keep in ((0, lo, 1), (0, hi, -1), (1, lo, 1), (1, hi, -1)):
        out = []
        for i in range(len(ring)):
            a, b = ring[i - 1], ring[i]
            ina, inb = (a[axis] - edge) * keep >= 0, (b[axis] - edge) * keep >= 0
            if ina != inb:
                t = (edge - a[axis]) / (b[axis] - a[axis])
                out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
            if inb:
                out.append(b)
        ring = out
        if not ring:
            return []
    return ring


def _outline(ring):
    """A closed path in tenths of a map unit, with relative steps to keep the file small."""
    pts = [(round(x * 10), round(y * 10)) for x, y in ring]
    out, (px, py) = f'M{pts[0][0]} {pts[0][1]}l', pts[0]
    steps = []
    for x, y in pts[1:]:
        if (x, y) != (px, py):
            steps.append(f'{x - px}{"" if y < py else " "}{y - py}')
            px, py = x, y
    return out + ''.join(s if s[0] == '-' or i == 0 else ' ' + s for i, s in enumerate(steps)) + 'z' if len(steps) > 1 else ''


MAP_STYLE = ('.m{font:700 11px/1 Arial,sans-serif;fill:#26372d;paint-order:stroke;stroke:#fff;stroke-width:3px;stroke-linejoin:round}'
             '.k{font:700 11px/1 Arial,sans-serif;fill:#fff}')


def zone_map(plots, buildings, home, stations, reach, named=(), works=()):
    """A standalone SVG. plots: [(ring, kind, open plot number or None, use)], works: [(ring, letter)]; all rings in metres from the block."""
    S = 360 / (2 * reach)
    pt = lambda p: (180 + p[0] * S, 180 - p[1] * S)
    shape = lambda ring, tol: _clip([pt(p) for p in simplify(ring, tol)])
    fills, marks, stripes, sites, spots, taken = collections.defaultdict(str), '', '', '', [], [(292, 325, 360, 360), (0, 0, 36, 44)]
    for name, p in stations:
        x, y = pt(p)
        if 0 < x < 360 and 0 < y < 360:
            wide = 14 + 6.3 * len(name)
            end = x + wide > 356  # no room on the right: the name goes above the dot
            mid = min(x, 356 - 3.2 * len(name))
            spots.append((name, x, y, end, mid))
            taken.append((mid - 3.2 * len(name), y - 22, mid + 3.2 * len(name), y + 8) if end else (x - 8, y - 10, x + wide, y + 10))
    for ring, kind, num, _ in [*plots, *((r, 'site', letter, '') for r, letter in works)]:
        r = shape(ring, 1.5)
        if len(r) < 3:
            continue
        if num:
            if kind == 'site':
                sites += _outline(r)
            else:
                stripes += _outline(r)
            mx, my = marker_spot([pt(p) for p in ring], taken)
            taken.append((mx - 13, my - 13, mx + 13, my + 13))
            marks += f'<circle cx="{mx:.0f}" cy="{my:.0f}" r="10" fill="{INK}" stroke="#fff" stroke-width="1.5"/><text x="{mx:.0f}" y="{my + 4:.0f}" class="k" text-anchor="middle">{num}</text>'
        else:
            fills[kind] += _outline(r)
    built = ''.join(_outline(r) for r in (shape(b, 1.5) for b in buildings) if len(r) > 2)
    out = '<rect width="360" height="360" fill="#fff"/><g transform="scale(.1)">'
    out += ''.join(f'<path d="{d}" fill="{ZONE_FILL[kind]}"/>' for kind, d in sorted(fills.items()))
    out += f'<path d="{stripes}" fill="url(#h)" stroke="#b54c2b" stroke-width="14"/>' if stripes else ''
    out += f'<path d="{sites}" fill="{SITE_FILL}" stroke="#8a5a00" stroke-width="14"/>' if sites else ''
    out += f'<path d="{built}" fill="#c9c3b4"/><path d="{_outline([pt(p) for p in simplify(home, .8)])}" fill="#b54c2b"/></g>' + marks
    for name, x, y, end, mid in spots:
        out += (f'<circle cx="{x:.0f}" cy="{y:.0f}" r="4.5" fill="#fff" stroke="{INK}" stroke-width="2.5"/>'
                f'<text x="{mid if end else x + 9:.0f}" y="{y - 10 if end else y + 4:.0f}" class="m" text-anchor="{"middle" if end else "start"}">{e(name)}</text>')
    for text, p in dict(named).items():
        x, y = pt(p)
        half = 3.2 * len(text)
        at = (x - half, y - 8, x + half, y + 8)
        if 14 < x < 346 and 10 < y < 372 and not any(l < at[2] and r > at[0] and t < at[3] and b > at[1] for l, t, r, b in taken):
            taken.append(at)
            out += f'<text x="{x:.0f}" y="{min(y + 4, 352):.0f}" class="m" text-anchor="middle">{e(text)}</text>'
    bar = 100 * S
    out += (f'<path d="M{344 - bar:.0f} 346H344" stroke="{INK}" stroke-width="2"/><text x="344" y="340" class="m" text-anchor="end">100 m</text>'
            f'<text x="18" y="22" class="m" text-anchor="middle">N</text><path d="M18 40V27M14 31l4-5 4 5" stroke="{INK}" stroke-width="1.6" fill="none"/>')
    defs = ('<defs><pattern id="h" width="70" height="70" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="70" height="70" fill="#fbe9e0"/>'
            '<path d="M0 0V70" stroke="#b54c2b" stroke-width="24"/></pattern></defs>') if stripes else ''
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 360"><style>{MAP_STYLE}</style>{defs}{out}</svg>\n'
