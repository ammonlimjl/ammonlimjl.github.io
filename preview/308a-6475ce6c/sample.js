/* Block page sample: the floor picker, the price range and the WhatsApp message. Nothing typed here leaves the page until the visitor sends the message. */
(() => {
  'use strict';
  const page = document.querySelector('.bx');
  const store = document.querySelector('#bx-data');
  if (!page || !store) return;
  const data = JSON.parse(store.textContent);
  const sales = data.sales.map(([blk, type, band, price, month]) => ({blk, type, band, price, month}));
  const {name, road, blk} = page.dataset;
  const state = {touched: false, who: 'own', type: data.type, band: null, when: null, hfe: null, ask: 0};
  const $ = selector => document.querySelector(selector);
  const $$ = selector => [...document.querySelectorAll(selector)];
  const money = n => '$' + Math.round(n).toLocaleString('en-SG');
  const floor = band => { const [a, b] = band.split(' to '); return `${+a} to ${+b}`; };
  const count = n => `${n} sale${n === 1 ? '' : 's'}`;
  const middle = list => { const s = [...list].sort((a, b) => a - b), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
  const bands = $$('.bx-floor').map(b => b.dataset.band).reverse();

  // Sales on the same storeys, then one step up and down, then every floor, until there are at least three.
  function similar() {
    const all = sales.filter(s => s.type === state.type);
    if (!state.band) return {list: all, floors: 'all floors'};
    const at = bands.indexOf(state.band);
    const same = all.filter(s => s.band === state.band);
    if (same.length >= 3) return {list: same, floors: `floors ${floor(state.band)}`};
    const few = same.length ? `Only ${count(same.length)} on floors ${floor(state.band)}` : `No sales on floors ${floor(state.band)}`;
    const near = all.filter(s => Math.abs(bands.indexOf(s.band) - at) <= 1);
    if (near.length >= 3) {
      const low = bands[Math.max(0, at - 1)], high = bands[Math.min(bands.length - 1, at + 1)];
      return {list: near, floors: `floors ${+low.split(' to ')[0]} to ${+high.split(' to ')[1]}`, why: `${few}, so this includes the floors next to it. `};
    }
    return {list: all, floors: 'all floors', why: `${few}, so this covers all floors. `};
  }

  function hero() {
    const here = sales.filter(s => s.type === state.type && s.blk === blk).map(s => s.price);
    $('[data-hero-price]').textContent = money(middle(here));
    $('[data-hero-note]').textContent = here.length > 1 ? `Middle price of ${count(here.length)} at this block in the last six months` : 'The only sale at this block in the last six months';
    const line = $('[data-hero-line]');
    line.hidden = here.length < 2;
    if (here.length > 1) {
      const low = Math.min(...here), high = Math.max(...here), x = p => (p - low) / (high - low || 1) * 100;
      line.innerHTML = `<div>${here.map(p => `<i style="left:${x(p)}%"></i>`).join('')}<b style="left:${x(middle(here))}%"></b></div><p><span>${money(low)}</span><span>${money(high)}</span></p>`;
    }
    $$('#trend .blk-card, #compare .blk-card, #rent .blk-card').forEach(card => { card.style.order = card.querySelector('h3').textContent === state.type ? -1 : 0; });
    $('[data-scene-title]').textContent = `${state.type} prices by floor on ${road}`;
    $$('.bx-floor').forEach(b => {
      const list = sales.filter(s => s.type === state.type && s.band === b.dataset.band).map(s => s.price);
      b.querySelector('.bx-tag').textContent = list.length ? money(middle(list)) : 'No sales';
      b.classList.toggle('none', !list.length);
    });
  }

  function message() {
    const flat = `${state.type === 'Executive' ? 'n Executive' : ' ' + state.type} flat at ${name}${state.band ? `, floor ${floor(state.band)}` : ''}`;
    if (state.who === 'own') {
      const when = {'just exploring': ' I’m just exploring for now.'}[state.when] || (state.when ? ` I might sell ${state.when}.` : '');
      return `Hi Ammon, I own a${flat}. Could you tell me what it could sell for?${when}`;
    }
    const hfe = state.hfe ? {ready: ' My HFE letter is ready.', 'being processed': ' I’ve applied for my HFE letter.', 'not started': ' I haven’t applied for my HFE letter yet.'}[state.hfe] : '';
    return `Hi Ammon, I’m looking at a${flat}${state.ask ? `, asking ${money(state.ask)}` : ''}. What do you think of the price?${hfe}`;
  }

  function result() {
    const {list, floors, why = ''} = similar();
    const prices = list.map(s => s.price), low = Math.min(...prices), high = Math.max(...prices), mid = middle(prices);
    const buying = state.who === 'buy' && state.ask >= 100000;
    $('[data-for]').textContent = `${state.type}${state.band ? `, floor ${floor(state.band)}` : ', any floor'}`;
    const gap = state.ask - mid;
    $('[data-big]').textContent = buying ? (Math.abs(gap) < 1000 ? 'Right at the middle' : `${money(Math.abs(gap))} ${gap > 0 ? 'above' : 'below'}`) : `${money(low)} to ${money(high)}`;
    $('[data-mid]').textContent = buying ? `the middle of similar sales, which is ${money(mid)}. They ran from ${money(low)} to ${money(high)}.`
      : state.band ? `is what similar flats sold for. The middle is ${money(mid)}.` : `is the full range. Pick your floor to narrow it down.`;
    const every = sales.filter(s => s.type === state.type).map(s => s.price).concat(buying ? state.ask : []);
    const min = Math.min(...every), max = Math.max(...every), pad = (max - min) * .06 || 10000, x = p => ((p - min + pad) / (max - min + pad * 2) * 100).toFixed(2);
    const used = new Set(list);
    $('[data-gauge]').innerHTML = `<span class="band" style="left:${x(low)}%;right:${100 - x(high)}%"></span>`
      + sales.filter(s => s.type === state.type).map(s => `<i class="${used.has(s) ? 'on' : ''}" style="left:${x(s.price)}%"></i>`).join('')
      + `<b style="left:${x(mid)}%"><em>${money(mid)}</em></b>` + (buying ? `<u style="left:${x(state.ask)}%"><em>Asking</em></u>` : '');
    $('[data-basis]').textContent = `${why}Based on ${count(list.length)} on ${road}, ${floors}, Jul to Dec 2026, in blocks built around the same time. `
      + (buying ? 'A higher price can make sense for a good renovation or facing.' : 'It’s a guide, not a valuation: it can’t see your renovation, facing or layout.');
    const text = message();
    $('[data-message]').textContent = text;
    // Before anything is picked, only the estimate's own button assumes the visitor is an owner.
    const open = `Hi Ammon, I was looking at prices for ${name} on your website. Can we chat?`;
    $$('[data-wa]').forEach(a => { a.href = 'https://wa.me/6580989441?text=' + encodeURIComponent(state.touched || a.dataset.wa === 'result' ? text : open); });
  }

  function render() {
    $$('[data-type]').forEach(b => b.setAttribute('aria-pressed', b.dataset.type === state.type));
    $$('[data-who]').forEach(b => b.setAttribute('aria-pressed', b.dataset.who === state.who));
    $$('.bx-floor').forEach(b => b.setAttribute('aria-pressed', b.dataset.band === state.band));
    $$('[data-group]').forEach(g => g.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', b.dataset.value === state[g.dataset.group])));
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
    if (b.dataset.type) state.type = b.dataset.type;
    else if (b.dataset.who) state.who = b.dataset.who;
    else if (b.dataset.go) state.who = b.dataset.go;
    else if (b.dataset.band) { state.band = b.dataset.band; state.touched = true; render(); show($(innerWidth < 769 ? '#result' : '#estimate')); return; }
    else if (b.dataset.value) { const key = b.closest('[data-group]').dataset.group; state[key] = state[key] === b.dataset.value ? null : b.dataset.value; }
    else if ('showMore' in b.dataset) { $$('[data-more]').forEach(li => { li.hidden = false; }); b.remove(); return; }
    else return;
    state.touched = true;
    render();
  });
  $('#bx-price-in').addEventListener('input', event => {
    const digits = event.target.value.replace(/\D/g, '').slice(0, 7);
    state.ask = +digits;
    state.touched = true;
    event.target.value = digits ? (+digits).toLocaleString('en-SG') : '';
    result();
  });

  // The bottom bar steps aside while the page's own main buttons are on screen.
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
