/* Block pages: the floor picker, the price range and the WhatsApp message. Nothing typed here leaves the page until the visitor sends the message.
   scripts/block_estimate.py writes what shows before anything is tapped, in the same words, so change both together. */
(() => {
  'use strict';
  const page = document.querySelector('.bx');
  if (!page) return;
  const $ = selector => document.querySelector(selector);
  const $$ = selector => [...document.querySelectorAll(selector)];

  // "Show all sales" works on every block page, with or without an estimate
  page.addEventListener('click', event => {
    const more = event.target.closest('[data-show-more]');
    if (!more) return;
    const hidden = $$('[data-more]');
    hidden.forEach(li => { li.hidden = false; });
    more.remove();
    hidden[0].tabIndex = -1;
    hidden[0].focus({preventScroll: true});
  });

  const store = $('#bx-data');
  if (!store) return;
  const {type: first, floors: top, mop, town, period, groups: raw} = JSON.parse(store.textContent);
  const groups = Object.fromEntries(Object.entries(raw).map(([type, [where, built, flags, list]]) => [type, {
    where, built, rough: flags & 1, nextDoor: flags & 2, capped: flags & 4,
    sales: list.map(([own, band, price]) => ({own, band, price}))
  }]));
  const anyOwn = Object.values(groups).some(g => g.sales.some(s => s.own));
  const {name} = page.dataset;
  const state = {touched: false, who: 'own', type: first, band: null, when: null, hfe: null, ask: 0};
  const money = n => '$' + Math.round(n).toLocaleString('en-SG');
  const count = n => `${n} sale${n === 1 ? '' : 's'}`;
  const middle = list => { const s = [...list].sort((a, b) => a - b), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
  const lastBand = Math.floor((top - 1) / 3);
  const range = (from, to) => { const low = from * 3 + 1, high = Math.min(to * 3 + 3, top); return high > low ? `${low} to ${high}` : `${low}`; };
  const floor = band => range(band, band);
  const floors = (from, to) => { const text = range(from, to); return `floor${text.includes(' ') ? 's' : ''} ${text}`; };

  // Sales on the same storeys, then one step up and down, then every floor, until there are at least three
  function similar() {
    const g = groups[state.type], all = g.sales, every = g.capped ? `up to floor ${top}` : 'all floors';
    if (state.band === null) return {list: all, floors: every, why: ''};
    const same = all.filter(s => s.band === state.band);
    if (same.length >= 3) return {list: same, floors: floors(state.band, state.band), why: ''};
    const few = `${same.length ? `Only ${count(same.length)}` : 'No sales'} on ${floors(state.band, state.band)}`;
    const near = all.filter(s => Math.abs(s.band - state.band) <= 1);
    if (near.length >= 3) return {list: near, floors: floors(Math.max(0, state.band - 1), Math.min(lastBand, state.band + 1)), why: `${few}, so this includes the floors next to it. `};
    return {list: all, floors: every, why: all.length > same.length ? `${few}, so this covers ${g.capped ? `every floor up to ${top}` : 'all floors'}. ` : ''};
  }

  function hero() {
    const g = groups[state.type], own = g.sales.filter(s => s.own).map(s => s.price), every = g.sales.map(s => s.price);
    $('[data-hero-price]').textContent = money(middle(own.length ? own : every));
    $('[data-hero-note]').textContent = own.length > 1 ? `Middle price of ${count(own.length)} at this block in the last six months`
      : own.length ? `The only ${state.type} sale at this block in the last six months`
      : `${anyOwn ? `No ${state.type} has sold here in the last six months. ` : ''}${every.length > 1 ? `Middle price of ${count(every.length)}` : 'The only recent sale'} ${g.where}, in blocks ${g.built}`;
    const shown = own.length ? own : every, low = Math.min(...shown), high = Math.max(...shown), line = $('[data-hero-line]');
    line.hidden = high === low;
    if (high > low) {
      const x = p => ((p - low) / (high - low) * 100).toFixed(1);
      line.innerHTML = `<div>${shown.map(p => `<i style="left:${x(p)}%"></i>`).join('')}<b style="left:${x(middle(shown))}%"></b></div><p><span>${money(low)}</span><span>${money(high)}</span></p>`;
    }
    $$('#trend .blk-card, #compare .blk-card, #rent .blk-card').forEach(card => { card.style.order = card.querySelector('h3').textContent === state.type ? -1 : 0; });
    $('[data-scene-title]').textContent = `${state.type} prices by floor ${g.where}`;
    $$('.bx-floor').forEach(b => {
      const list = g.sales.filter(s => s.band === +b.dataset.band).map(s => s.price);
      b.querySelector('.bx-tag').textContent = list.length ? money(middle(list)) : 'No sales';
      b.classList.toggle('none', !list.length);
    });
  }

  function message() {
    const flat = `a${state.type === 'Executive' ? 'n' : ''} ${state.type} flat`, at = state.band === null ? '' : `, floor ${floor(state.band)}`;
    if (state.who === 'own') {
      const when = {exploring: ' I’m just exploring for now.', mop: ' I’m thinking of selling once I reach my MOP.', later: ' I might sell a year or more after my MOP.'}[state.when] || (state.when ? ` I might sell ${state.when}.` : '');
      return `Hi Ammon, I own ${flat} at ${name}${at}. Could you tell me what it could sell for${mop ? ' once it reaches its MOP' : ''}?${when}`;
    }
    const hfe = {ready: ' My HFE letter is ready.', applied: ' I’ve applied for my HFE letter.', no: ' I haven’t applied for my HFE letter yet.'}[state.hfe] || '';
    return `Hi Ammon, I’m looking at ${flat} ${mop ? 'near' : 'at'} ${name}${at}${state.ask ? `, asking ${money(state.ask)}` : ''}. What do you think of the price?${hfe}`;
  }

  function result() {
    const g = groups[state.type], {list, floors: which, why} = similar();
    const prices = list.map(s => s.price), low = Math.min(...prices), high = Math.max(...prices), mid = middle(prices), gap = state.ask - mid;
    const buying = state.who === 'buy' && state.ask >= 100000, one = list.length === 1;
    $('[data-for]').textContent = `${state.type}, ${state.band === null ? 'any floor' : `floor ${floor(state.band)}`}`;
    $('[data-big]').textContent = buying ? (Math.abs(gap) < 1000 ? `Right at the ${one ? 'last price' : 'middle'}` : `${money(Math.abs(gap))} ${gap > 0 ? 'above' : 'below'}`)
      : high > low ? `${money(low)} to ${money(high)}` : money(low);
    $('[data-mid]').textContent = buying ? (one ? `the only recent sale I can compare with, which was ${money(mid)}.` : `the middle of similar sales, which is ${money(mid)}. They ran from ${money(low)} to ${money(high)}.`)
      : one ? 'is the only recent sale I can compare with.' : state.band === null ? 'is the full range. Pick your floor to narrow it down.' : `is what similar flats sold for. The middle is ${money(mid)}.`;
    const every = g.sales.map(s => s.price).concat(buying ? state.ask : []);
    const min = Math.min(...every), max = Math.max(...every), pad = (max - min) * .06 || 10000, x = p => ((p - min + pad) / (max - min + pad * 2) * 100).toFixed(2);
    // A label near either end turns inwards, so it stays on the card
    const side = p => x(p) < 14 ? ' class="l"' : x(p) > 86 ? ' class="r"' : '';
    const used = new Set(list);
    $('[data-gauge]').innerHTML = `<span class="band" style="left:${x(low)}%;right:${100 - x(high)}%"></span>`
      + g.sales.map(s => `<i class="${used.has(s) ? 'on' : ''}" style="left:${x(s.price)}%"></i>`).join('')
      + `<b style="left:${x(mid)}%"><em${side(mid)}>${money(mid)}</em></b>` + (buying ? `<u style="left:${x(state.ask)}%"><em${side(state.ask)}>Asking</em></u>` : '');
    $('[data-basis]').textContent = `${why}Based on ${count(list.length)} ${g.where}, ${which}, ${period}${g.where === 'at this block' ? '' : `, in blocks ${g.built}`}. `
      + (g.nextDoor ? `Nothing in ${town} can be resold yet, so prices here could turn out quite different. ` : g.rough ? 'They’re the closest I could find, so the match isn’t perfect. ' : '')
      + (mop && state.who === 'own' ? `Flats here should start reaching their MOP around ${mop}, and prices may have moved by then. ` : '')
      + (buying ? 'A higher price can make sense for a good renovation or facing.' : 'It’s a guide, not a valuation: it can’t see your renovation, facing or layout.');
    const text = message();
    $('[data-message]').textContent = text;
    // Before anything is picked, only the estimate's own button assumes the visitor is an owner
    const open = `Hi Ammon, I was looking at prices for ${name} on your website. Can we chat?`;
    $$('[data-wa]').forEach(a => { a.href = 'https://wa.me/6580989441?text=' + encodeURIComponent(state.touched || a.dataset.wa === 'result' ? text : open); });
  }

  function render() {
    $$('[data-type]').forEach(b => b.setAttribute('aria-pressed', b.dataset.type === state.type));
    $$('[data-who]').forEach(b => b.setAttribute('aria-pressed', b.dataset.who === state.who));
    $$('.bx-floor').forEach(b => b.setAttribute('aria-pressed', +b.dataset.band === state.band && state.band !== null));
    $$('[data-group]').forEach(g => g.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', b.dataset.value === String(state[g.dataset.group]))));
    $$('[data-own]').forEach(el => { el.hidden = state.who !== 'own'; });
    $$('[data-buy]').forEach(el => { el.hidden = state.who !== 'buy'; });
    $('[data-bar]').textContent = state.who === 'own' ? 'Estimate My Flat' : 'Check a Price';
    hero();
    result();
  }

  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const show = el => el.scrollIntoView({behavior: calm ? 'auto' : 'smooth', block: 'start'});
  page.addEventListener('click', event => {
    const b = event.target.closest('button, a');
    if (!b) return;
    const {type, who, go, band, value} = b.dataset;
    if (type) state.type = type;
    else if (who || go) state.who = who || go;
    else if (band) state.band = +band;
    else if (value) {
      const key = b.closest('[data-group]').dataset.group, picked = key === 'band' ? +value : value;
      state[key] = state[key] === picked ? null : picked;
    } else return;
    state.touched = true;
    render();
    if (band) show($(innerWidth < 769 ? '#result' : '#estimate'));
  });
  $('#bx-price-in').addEventListener('input', event => {
    const digits = event.target.value.replace(/\D/g, '').slice(0, 7);
    state.ask = +digits;
    state.touched = true;
    event.target.value = digits ? (+digits).toLocaleString('en-SG') : '';
    result();
  });

  // The bottom bar steps aside while the page's own main buttons are on screen
  if ('IntersectionObserver' in window) {
    const inView = new Set();
    const watch = new IntersectionObserver(entries => {
      entries.forEach(entry => inView[entry.isIntersecting ? 'add' : 'delete'](entry.target));
      document.body.classList.toggle('bx-bar-off', inView.size > 0);
    }, {rootMargin: '-64px 0px -12% 0px'});
    [$('.bx-answer .bx-actions'), $('#estimate'), $('.bx-mid .bx-btn'), $('.bx-final .bx-actions')].forEach(el => watch.observe(el));
  }
  render();
})();
