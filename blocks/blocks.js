/* HDB block pages: hover and tap labels for the charts, the streets behind the school map, and the search box on each town's list of blocks. Everything else works without this file. */
(() => {
  const page = document.querySelector('.blk-page');
  if (!page) return;

  const input = page.querySelector('[data-find-input]');
  if (input) {
    const items = [...page.querySelectorAll('[data-find]')];
    const none = page.querySelector('.blk-find-none');
    input.addEventListener('input', () => {
      const words = input.value.toLowerCase().replace(/\b(blk|block)\b/g, ' ').split(/\s+/).filter(Boolean);
      items.forEach(item => { item.hidden = !words.every(word => ` ${item.dataset.find}`.includes(` ${word}`)); });
      page.querySelectorAll('.blk-street').forEach(street => { street.hidden = !street.querySelector('[data-find]:not([hidden])'); });
      none.hidden = items.some(item => !item.hidden);
    });
    return;
  }

  const tip = document.createElement('div');
  tip.className = 'blk-tip';
  tip.setAttribute('aria-hidden', 'true');
  page.append(tip);
  const hide = () => tip.classList.remove('on');
  const show = event => {
    const mark = event.target.closest('[data-tip]');
    if (!mark) return hide();
    tip.textContent = mark.dataset.tip;
    const { width, height } = tip.getBoundingClientRect();
    const left = Math.min(Math.max(event.clientX - width / 2, 8), innerWidth - width - 8);
    const above = event.clientY - height - 14;
    tip.style.left = `${left}px`;
    tip.style.top = `${above < 8 ? event.clientY + 18 : above}px`;
    tip.classList.add('on');
  };
  page.addEventListener('pointermove', show);
  page.addEventListener('pointerdown', show);
  page.addEventListener('pointerleave', hide);
  addEventListener('scroll', hide, { passive: true });

  // The school map: OneMap's streets behind the drawing, with zoom buttons, and dragging once it is zoomed in
  const geo = page.querySelector('.blk-geo');
  if (!geo) return;
  const svg = geo.querySelector('svg');
  const [lat, lon] = geo.dataset.at.split(',').map(Number);
  const full = svg.viewBox.baseVal.width;
  const pins = [...svg.querySelectorAll('.p')].map(pin => [pin, pin.getAttribute('transform').split(' scale')[0]]);
  const metres = [111320 * Math.cos(1.4 * Math.PI / 180), 110574]; // in one degree, as in scripts/block_places.py
  const layer = geo.insertBefore(document.createElement('div'), svg);
  layer.className = 'blk-tiles';
  const tiles = new Map();
  let x = 0, y = 0, wide = full, near = false;

  const draw = () => {
    const size = geo.clientWidth;
    if (!size) return;
    const room = (full - wide) / 2;
    x = Math.min(Math.max(x, -room), room);
    y = Math.min(Math.max(y, -room), room);
    svg.setAttribute('viewBox', `${x - wide / 2} ${y - wide / 2} ${wide} ${wide}`);
    pins.forEach(([pin, at]) => pin.setAttribute('transform', `${at} scale(${wide / size})`));
    if (!near) return;
    const zoom = Math.min(Math.max(Math.round(Math.log2(360 * metres[0] * size / (wide * 110))), 11), 19);
    const count = 2 ** zoom, turn = lat * Math.PI / 180;
    const col = (lon + 180) / 360 * count, row = (1 - Math.asinh(Math.tan(turn)) / Math.PI) / 2 * count;
    const w = 360 / count * metres[0], h = 360 / count * Math.cos(turn) * metres[1];
    const wanted = new Set();
    for (let i = Math.floor(col + (x - wide / 2) / w); i <= col + (x + wide / 2) / w; i++) {
      for (let j = Math.floor(row + (y - wide / 2) / h); j <= row + (y + wide / 2) / h; j++) {
        const key = `${zoom}/${i}/${j}`;
        wanted.add(key);
        if (tiles.has(key)) continue;
        const img = new Image();
        img.alt = '';
        img.crossOrigin = 'anonymous'; // no cookies either way
        img.onload = img.onerror = () => { img.done = true; tidy(); };
        img.at = [(i - col) * w, (j - row) * h, w, h];
        img.src = `https://www.onemap.gov.sg/maps/tiles/Default_HD/${key}.png`;
        tiles.set(key, img);
        layer.append(img);
      }
    }
    const scale = size / wide;
    tiles.forEach(img => {
      const [left, top, across, down] = img.at;
      img.style.cssText = `left:${(left - x + wide / 2) * scale}px;top:${(top - y + wide / 2) * scale}px;width:${across * scale + .6}px;height:${down * scale + .6}px`;
    });
    tidy.wanted = wanted;
    tidy();
  };
  // Pictures from the last zoom stay until the new ones have loaded
  const tidy = () => {
    if ([...tidy.wanted].some(key => !tiles.get(key).done)) return;
    tiles.forEach((img, key) => { if (!tidy.wanted.has(key)) { img.remove(); tiles.delete(key); } });
  };

  const buttons = document.createElement('div');
  buttons.className = 'blk-zoom';
  const [into, out] = [['+', 'Zoom in', .5], ['−', 'Zoom out', 2]].map(([sign, name, by]) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = sign;
    button.setAttribute('aria-label', name);
    button.addEventListener('click', () => {
      wide = Math.min(Math.max(wide * by, full / 16), full);
      into.disabled = wide === full / 16;
      out.disabled = wide === full;
      geo.classList.toggle('near', wide < full);
      draw();
    });
    buttons.append(button);
    return button;
  });
  out.disabled = true;
  geo.append(buttons);

  let from = null;
  geo.addEventListener('pointerdown', event => {
    if (wide === full || event.target.closest('button')) return;
    from = [event.clientX, event.clientY, x, y];
  });
  addEventListener('pointermove', event => {
    if (!from) return;
    const scale = wide / geo.clientWidth;
    x = from[2] - (event.clientX - from[0]) * scale;
    y = from[3] - (event.clientY - from[1]) * scale;
    draw();
  });
  ['pointerup', 'pointercancel'].forEach(type => addEventListener(type, () => { from = null; }));

  new ResizeObserver(draw).observe(geo);
  new IntersectionObserver((seen, watch) => {
    if (!seen.some(entry => entry.isIntersecting)) return;
    watch.disconnect();
    near = true;
    draw();
  }, { rootMargin: '400px' }).observe(geo);
})();
