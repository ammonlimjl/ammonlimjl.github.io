"""The top half of each block page: the price, the drawn block, the estimate and the ways to message me.

build-blocks.py calls comparables() to choose the recent sales each flat type is compared with, then uses the rest to draw the page.
The text shown before anyone taps anything is written here. blocks/estimate.js says the same thing in the same words, so change both together.
"""
import collections, html, json, math, statistics, urllib.parse

import block_charts as charts

PHONE = '6580989441'
WORDS = {'EXECUTIVE': 'Executive', 'MULTI-GENERATION': 'Multi-generation'}
# How far to look for sales of the same flat type: (years apart in age, metres), widening until there are at least five
STEPS = [(2, 400), (2, 800), (5, 800), (5, 1500), (10, 1500), (10, 3000)]
NEXT_DOOR = [(5, 2000), (10, 2000), (10, 4000)]  # for a new town like Tengah, where nothing can be resold yet
ENOUGH, STREET = 5, 600

e = lambda s: html.escape(str(s), quote=True)
money = lambda v: f'${math.floor(v + .5):,}'
label = lambda t: WORDS.get(t, t.title().replace(' Room', '-room'))
count = lambda n: f'{n} sale{"" if n == 1 else "s"}'
band_of = lambda r: (int(r['storey_range'][:2]) - 1) // 3
price_of = lambda r: math.floor(float(r['resale_price']) + .5)
icon = lambda name: f'<svg aria-hidden="true"><use href="/blocks/icons.svg#{name}"/></svg>'
wa = lambda text: f'https://wa.me/{PHONE}?text={urllib.parse.quote(text)}'
how_far = lambda m: f'{m} m' if m < 1000 else f'{m / 1000:g} km'


def period(months):
    """['2026-12', ..., '2026-07'] to "Jul to Dec 2026"."""
    names = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()
    (y1, m1), (y2, m2) = (map(int, m.split('-')) for m in (months[-1], months[0]))
    return f'{names[m1 - 1]}{"" if y1 == y2 else f" {y1}"} to {names[m2 - 1]} {y2}'


# ─── Which sales to compare with ──────────────────────────────────────────────
def comparables(k, b, types, ctx):
    """{flat type: the recent sales to compare it with}. Same street and age first, the way I'd value a flat, then further out."""
    window, loc, near = ctx['window_sales'], ctx['loc'], ctx['around'](k)
    top = max([(int(b['info']['max_floor_lvl']) - 1) // 3] + [band_of(r) for r in window[k]])
    apart = lambda j: abs(loc[j]['built'] - b['built'])
    next_door = not ctx['town_sales'][b['town']]
    out = {}
    for t in types:
        own = [r for r in window[k] if r['flat_type'] == t]
        tries = [(f'on {ctx["street_name"](k[1])}', 2, [j for d, j in near if d <= STREET and j[1] == k[1] and j != k and apart(j) <= 2])]
        tries += [(f'within {how_far(m)}', years, [j for d, j in near if d <= m and j != k and loc[j]['town'] == b['town'] and apart(j) <= years]) for years, m in STEPS]
        if next_door:
            tries = [('in the towns next door', years, [j for d, j in near if d <= m and j != k and apart(j) <= years]) for years, m in NEXT_DOOR]
        for where, years, blocks in tries:
            others = [r for j in blocks for r in window[j] if r['flat_type'] == t]
            fits = [r for r in others if band_of(r) <= top]  # nothing from floors this block doesn't have
            if len(own) + len(fits) >= ENOUGH:
                break
        rows = own + fits
        if not rows:
            continue
        built = {loc[(r['block'], r['street_name'])]['built'] for r in rows}
        out[t] = {'rows': rows, 'own': len(own), 'where': where if fits else 'at this block', 'built': f'built {min(built)} to {max(built)}' if len(built) > 1 else f'built in {min(built)}',
                  'rough': bool(fits) and (years > 5 or where in ('within 1.5 km', 'within 3 km')), 'next_door': next_door, 'capped': len(fits) < len(others)}
    return out


class Estimate:
    """Everything the page says about price, for one block."""

    def __init__(self, k, b, name, road, groups, homes, ctx):
        self.k, self.b, self.name, self.road, self.groups = k, b, name, road, groups
        self.storeys = max([int(b['info']['max_floor_lvl'])] + [band_of(r) * 3 + 1 for r in ctx['window_sales'][k]])
        self.bands = range((self.storeys - 1) // 3 + 1)
        self.period = period(ctx['months'])
        self.mop = b['built'] + 5 if not ctx['history'][k] and b['built'] + 5 > ctx['year'] else 0
        self.any_own = any(g['own'] for g in groups.values())
        # Open on the type that has sold most here, or failing that the most common one in the block
        self.start = max(groups, key=lambda t: (groups[t]['own'], homes.get(t, 0), len(groups[t]['rows']))) if groups else None
        self.hello = f'Hi Ammon, I was looking at prices for {name} on your website. Can we chat?'

    def floor(self, band):
        low, high = band * 3 + 1, min(band * 3 + 3, self.storeys)
        return f'{low} to {high}' if high > low else str(low)

    def data(self):
        """What the page's script needs, kept short because it's on every page."""
        group = lambda g: [g['where'], g['built'], (1 if g['rough'] else 0) + (2 if g['next_door'] else 0) + (4 if g['capped'] else 0),
                           [[int((r['block'], r['street_name']) == self.k), band_of(r), price_of(r)] for r in g['rows']]]
        return json.dumps({'type': label(self.start), 'floors': self.storeys, 'mop': self.mop, 'town': self.b['town_label'], 'period': self.period,
                           'groups': {label(t): group(g) for t, g in self.groups.items()}}, separators=(',', ':'), ensure_ascii=False)

    # The words and numbers shown before anything is tapped (the same as in estimate.js)
    def opening(self):
        g = self.groups[self.start]
        t, every = label(self.start), [price_of(r) for r in g['rows']]
        own = [price_of(r) for r in g['rows'] if (r['block'], r['street_name']) == self.k]
        n, low, high = len(every), min(every), max(every)
        if own:
            price, note = statistics.median(own), f'Middle price of {count(len(own))} at this block in the last six months' if len(own) > 1 else f'The only {t} sale at this block in the last six months'
        else:
            price = statistics.median(every)
            note = (f'No {t} has sold here in the last six months. ' if self.any_own else '') + (f'Middle price of {count(n)}' if n > 1 else 'The only recent sale') + f' {g["where"]}, in blocks {g["built"]}'
        floors = f'up to floor {self.storeys}' if g['capped'] else 'all floors'
        basis = f'Based on {count(n)} {g["where"]}, {floors}, {self.period}{"" if g["where"] == "at this block" else ", in blocks " + g["built"]}. '
        if g['next_door']:
            basis += f'Nothing in {self.b["town_label"]} can be resold yet, so prices here could turn out quite different. '
        elif g['rough']:
            basis += 'They’re the closest I could find, so the match isn’t perfect. '
        if self.mop:
            basis += f'Flats here should start reaching their MOP around {self.mop}, and prices may have moved by then. '
        basis += 'It’s a guide, not a valuation: it can’t see your renovation, facing or layout.'
        message = f'Hi Ammon, I own a{"n" if t == "Executive" else ""} {t} flat at {self.name}. Could you tell me what it could sell for{" once it reaches its MOP" if self.mop else ""}?'
        return {'price': money(price), 'note': note, 'for': f'{t}, any floor', 'big': f'{money(low)} to {money(high)}' if high > low else money(low),
                'mid': 'is the full range. Pick your floor to narrow it down.' if n > 1 else 'is the only recent sale I can compare with.', 'basis': basis, 'message': message,
                'title': f'{t} prices by floor {g["where"]}'}

    def tabs(self, cls):
        return f'<div class="{cls}" role="group" aria-label="Flat type">' + ''.join(
            f'<button type="button" data-type="{label(t)}" aria-pressed="{"true" if t == self.start else "false"}">{label(t)}</button>' for t in self.groups) + '</div>'

    def building(self, title):
        """A drawing of the block, one row for each three floors. Each row is a button that shows what those floors sell for."""
        g, blk = self.groups[self.start], self.k[0]
        rows = ''
        for i in reversed(self.bands):
            here = [price_of(r) for r in g['rows'] if band_of(r) == i]
            tag = money(statistics.median(here)) if here else 'No sales'
            rows += (f'<button type="button" class="bx-floor{"" if here else " none"}" data-band="{i}" style="--i:{i};--shift:{(i * 37) % 104}px" aria-pressed="false">'
                     f'<span class="bx-n">{self.floor(i)}</span><span class="bx-wall"></span><span class="bx-tag">{tag}</span></button>')
        n = len(self.bands)
        row = min(46 if n <= 9 else 38, 400 / n)
        size = 15 if n <= 2 else min(30, math.floor((n * row - 26) / len(blk)))  # so the block number fits on a low block
        return (f'<figure class="bx-scene{" tall" if n > 9 else " low" if n <= 2 else ""}" style="--rows:{n}"><figcaption><strong data-scene-title>{e(title)}</strong><span>Tap a floor to see what similar flats sold for</span></figcaption>'
                f'<div class="bx-block" role="group" aria-label="Choose a floor"><i class="bx-roof" aria-hidden="true"></i>{rows}'
                f'<i class="bx-gable" aria-hidden="true"><b style="font-size:{size}px">{e(blk)}</b></i><i class="bx-deck" aria-hidden="true"></i></div><i class="bx-ground" aria-hidden="true"></i></figure>')

    def hero(self, crumbs, facts, why):
        head = f'{crumbs}<h1>{e(self.name)} <em>resale prices</em></h1>'
        if not self.groups:
            return (f'<header class="bx-hero bx-plain"><div class="blk-wrap"><div class="bx-answer">{head}<p class="bx-why">{why}</p>'
                    f'<div class="bx-actions">{self.button("hero", "Ask me about this block")}</div></div>{facts}</div></header>')
        o = self.opening()
        return (f'<header class="bx-hero"><div class="blk-wrap"><div class="bx-hero-grid"><div class="bx-answer">{head}{self.tabs("bx-tabs")}'
                f'<p class="bx-price" data-hero-price>{o["price"]}</p><p class="bx-price-note" data-hero-note>{e(o["note"])}</p><div class="bx-line" data-hero-line></div>'
                f'<div class="bx-actions"><a class="bx-btn" href="#estimate" data-go="own">What could mine sell for?</a><a class="bx-btn bx-btn-line" href="#estimate" data-go="buy">Check an asking price</a></div>'
                f'{f"""<p class="bx-why">{why}</p>""" if why else ""}'
                f'</div>{self.building(o["title"])}</div>{facts}</div></header>')

    def button(self, place, text, message=None):
        return f'<a class="bx-btn bx-btn-wa" data-wa="{place}" href="{e(wa(message or self.hello))}" target="_blank" rel="noopener">{icon("whatsapp")}<span>{text}</span></a>'

    def tool(self):
        if not self.groups:
            return ''
        o = self.opening()
        chips = lambda key, items: f'<div class="bx-chips" data-group="{key}">' + ''.join(f'<button type="button" data-value="{v}" aria-pressed="false">{t}</button>' for v, t in items) + '</div>'
        when = ([('mop', 'Once I reach MOP'), ('later', 'A year or more after'), ('exploring', 'Just exploring')] if self.mop
                else [('exploring', 'Just exploring'), ('within 3 months', 'Within 3 months'), ('in 3 to 6 months', '3 to 6 months'), ('in 6 to 12 months', '6 to 12 months')])
        guess = round(statistics.median(price_of(r) for r in self.groups[self.start]['rows']) / 10000) * 10000
        return f'''<section class="bx-tool" id="estimate" aria-labelledby="tool-h"><div class="blk-wrap">
<div class="bx-tool-head"><h2 id="tool-h"><span data-own>What could your flat sell for?</span><span data-buy hidden>How does the asking price compare?</span></h2>
<div class="bx-who" role="group" aria-label="Are you selling or buying?"><button type="button" data-who="own" aria-pressed="true">I own a flat here</button><button type="button" data-who="buy" aria-pressed="false">I’m looking to buy</button></div></div>
<div class="bx-tool-grid"><div class="bx-ask">
<div class="bx-step"><h3><b>1</b>Flat type</h3>{self.tabs("bx-chips")}</div>
<div class="bx-step"><h3><b>2</b>Floor</h3>{chips("band", [(i, self.floor(i)) for i in self.bands])}</div>
<div class="bx-step" data-buy hidden><h3><b>3</b><label for="bx-price-in">Asking price</label></h3><div class="bx-money"><span>$</span><input id="bx-price-in" inputmode="numeric" autocomplete="off" placeholder="{guess:,}" maxlength="9"></div></div>
<div class="bx-step" data-own><h3><b>3</b>When might you sell?<small>optional</small></h3>{chips("when", when)}</div>
<div class="bx-step" data-buy hidden><h3><b>4</b>Is your HFE letter ready?<small>optional</small></h3>{chips("hfe", [("ready", "Ready"), ("applied", "Applied"), ("no", "Not yet")])}</div>
</div><div class="bx-result" id="result" aria-live="polite">
<p class="bx-result-for" data-for>{o["for"]}</p><p class="bx-result-big" data-big>{o["big"]}</p><p class="bx-result-mid" data-mid>{o["mid"]}</p>
<div class="bx-gauge" data-gauge aria-hidden="true"></div><p class="bx-basis" data-basis>{e(o["basis"])}</p>
<div class="bx-send"><div class="bx-chat"><img src="/buy-hdb/ammon-portrait-2026.jpg" alt="" width="880" height="1100"><p data-message>{e(o["message"])}</p></div>
<a class="bx-btn bx-btn-wa" data-wa="result" href="{e(wa(o["message"]))}" target="_blank" rel="noopener">{icon("whatsapp")}<span data-own>Ask me for a closer figure</span><span data-buy hidden>Ask me what I think of it</span></a>
<p class="bx-small">Opens WhatsApp with this message ready. You tap send.</p></div></div></div></div></section>'''

    def after(self):
        """What happens once someone messages me, for owners and for buyers."""
        if not self.groups:
            return ''
        steps = lambda items: '<ol class="bx-path">' + ''.join(f'<li>{icon(i)}<div><h3>{t}</h3><p>{p}</p></div></li>' for i, t, p in items) + '</ol>'
        own = steps([('chat', 'You send the message', 'Your flat’s details are already in it, so there’s nothing to explain.'),
                     ('chart', 'I work out your price', 'I compare recent sales and competing listings, then ask about your renovation and facing.'),
                     ('door', 'I come and see the flat', 'We go through a realistic asking price, your estimated proceeds and your next home.'),
                     ('tick', 'You decide', 'Sell now, later or not at all. There’s no obligation.')])
        buy = steps([('chat', 'You send me the flat', 'Include the floor and asking price, and I’ll take it from there.'),
                     ('chart', 'I check the price', 'I compare it with recent sales, the lease left and the block’s ethnic quota.'),
                     ('door', 'We view it together', 'I’ll point out what’s worth paying for, and what isn’t.'),
                     ('tick', 'You decide on the offer', 'I’ll negotiate for you, and tell you if I think you should walk away.')])
        quote = lambda t, w: f'<blockquote><span class="bx-stars" role="img" aria-label="5 stars">★★★★★</span><p>“{t}”</p><cite>{w}</cite></blockquote>'
        shot = lambda f, w, h, alt: f'<li><img src="/sell-hdb/portfolio/{f}" alt="{alt}" width="{w}" height="{h}" loading="lazy" decoding="async"></li>'
        return f'''<section class="bx-next"><div class="blk-wrap"><h2><span data-own>What happens after you message me</span><span data-buy hidden>How I help you buy</span></h2>
<div class="bx-next-grid"><div class="bx-me"><img src="/buy-hdb/ammon-portrait-2026.jpg" alt="Ammon Lim" width="880" height="1100" loading="lazy" decoding="async">
<div><p class="bx-me-name"><strong>Ammon Lim</strong>HDB resale agent, SEA<br>CEA R065633I</p>
<div data-own>{quote("Ammon &amp; Edmund were really honest and helpful! They advised me accordingly and did not rush me to decide", "Lim Lena, PropertyGuru")}</div>
<div data-buy hidden>{quote("We bought our house at valuation price with 0 COV thanks to Ammon and Edmund.", "A buyer, PropertyGuru")}</div></div></div>
<div data-own>{own}</div><div data-buy hidden>{buy}</div></div>
<div class="bx-shots" data-own><div><h3>If you do sell, this is how I’d show your flat</h3><p>I get it photo-ready room by room, shoot it in daylight, and I’m there for every viewing. These are from flats I’ve listed. <a href="/sell-hdb/">See how I sell a flat</a></p></div><ul>
{shot("659a-punggol.jpg", 1000, 666, "Bright living room with a timber ceiling")}{shot("171a-punggol.jpg", 1168, 880, "Living room with timber flooring and a green view")}{shot("191-toa-payoh-living.jpg", 1400, 788, "Living and dining area of a renovated flat")}
</ul></div></div></section>'''

    def middle(self):
        """A second chance to message me, halfway down the page."""
        if not self.groups:
            return ''
        own = (f'<h2>Planning your move after MOP?</h2><p>Flats here should start reaching MOP around {self.mop}. Tell me your floor and I’ll help you plan the timing.</p>' if self.mop
               else '<h2>Thinking of selling in the next year?</h2><p>Send me your floor and I’ll tell you what I’d list it at today.</p>')
        return (f'<aside class="bx-mid"><img src="/buy-hdb/ammon-portrait-2026.jpg" alt="" width="880" height="1100" loading="lazy" decoding="async"><div data-own>{own}</div>'
                f'<div data-buy hidden><h2>Viewing a flat {"nearby" if self.mop else "here"}?</h2><p>Send me the asking price and I’ll tell you how it compares with recent sales.</p></div>{self.button("middle", "Message me")}</aside>')

    def final(self):
        if self.groups:
            head, text = 'Want a second opinion on the price?', f'Whether you’re selling at {e(self.name)} or looking at a flat {"nearby" if self.mop else "here"}, send me the details and I’ll tell you what I honestly think it’s worth.'
            back = '<a class="bx-btn bx-btn-line" href="#estimate">Back to the estimate</a>'
        else:
            head, text, back = 'Have a question about this block?', f'Tell me what you’re trying to work out about {e(self.name)}, and I’ll give you a straight answer.', ''
        photo = ' bx-punggol' if self.b['town'] == 'PUNGGOL' else ''
        return f'<section class="bx-final{photo}"><div class="blk-wrap"><h2>{head}</h2><p>{text}</p><div class="bx-actions">{self.button("final", "Message me on WhatsApp")}{back}</div></div></section>'

    def bar(self, shell):
        """The bottom bar and the round WhatsApp button come from the shared footer. On block pages they carry this block's details."""
        link = e(wa(self.hello))
        shell = shell.replace(f'<a href="https://wa.me/{PHONE}" class="wa-float"', f'<a href="{link}" data-wa="float" class="wa-float"')
        old = f'<a href="https://wa.me/{PHONE}" class="stickybar-btn"'
        assert old in shell and 'data-wa="float"' in shell, 'the shared footer has changed'
        shell = shell.replace(old, f'<a href="{link}" data-wa="bar" class="stickybar-btn"')
        if self.groups:
            at = shell.index('<a href="/valuation/" class="stickybar-btn stickybar-btn-primary">')
            end = shell.index('</a>', at) + 4
            shell = shell[:at] + '<a href="#estimate" class="stickybar-btn stickybar-btn-primary" data-bar>Estimate My Flat</a>' + shell[end:]
            shell = shell.replace('</body>', f'<script type="application/json" id="bx-data">{self.data()}</script>\n</body>')
        return shell


# ─── The rest of the page ─────────────────────────────────────────────────────
def fact_row(items):
    return '<ul class="bx-facts">' + ''.join(f'<li>{icon(i)}<span><strong>{e(big)}</strong>{e(small)}</span></li>' for i, big, small in items) + '</ul>'


def sale_rows(rows, floor, month, more=6, block=None):
    """Sales as a list that reads well on a phone, with the price always in view. block(r) adds where each one is."""
    top = max(price_of(r) for r in rows)
    out = ''
    for i, r in enumerate(rows):
        colour = charts.TYPE_COLOUR.get(r['flat_type'], '#26372d')
        out += (f'<li{" hidden data-more" if i >= more else ""} style="--c:{colour};--w:{price_of(r) / top:.3f}"><p class="bx-s-what"><i></i><strong>{label(r["flat_type"])}</strong>'
                f'<span>{block(r) if block else ""}Floor {floor(r)} · {float(r["floor_area_sqm"]):g} sqm</span></p><p class="bx-s-price">{money(price_of(r))}<small>{month(r["month"])}</small></p><b></b></li>')
    button = f'<button type="button" class="bx-more" data-show-more>Show all {len(rows)} sales</button>' if len(rows) > more else ''
    return f'<ul class="bx-sales">{out}</ul>{button}'


swipe = lambda section: section.replace('class="blk-cards ', 'class="bx-swipe blk-cards ')
