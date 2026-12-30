(() => {
  'use strict';
  const by = id => document.getElementById(id), front = by('try-front'), back = by('try-back'), pills = [...document.querySelectorAll('.try-pill')];
  let now = 'japandi', timer = 0, touched = false, wanted = '';
  const src = k => `/try/img/${k}.webp`;
  function show(k) {
    if (k === now || k === wanted) return;
    wanted = k; const next = new Image();
    next.onload = () => {
      if (wanted !== k) return;                       // another style was clicked while this one was loading
      back.src = front.src; front.classList.add('away'); front.src = next.src; front.alt = `The living room in the ${pills.find(p => p.dataset.look === k).textContent} style`;
      requestAnimationFrame(() => requestAnimationFrame(() => front.classList.remove('away')));
      pills.forEach(p => p.setAttribute('aria-pressed', String(p.dataset.look === k))); now = k; wanted = '';
    };
    next.src = src(k);
  }
  pills.forEach(p => p.addEventListener('click', () => { touched = true; clearInterval(timer); show(p.dataset.look); }));
  // until somebody clicks, the room changes by itself, once through all styles
  let left = pills.length;
  if (!matchMedia('(prefers-reduced-motion: reduce)').matches) timer = setInterval(() => {
    if (touched || document.hidden) return;
    if (!left--) { clearInterval(timer); return; }
    show(pills[(pills.findIndex(p => p.dataset.look === now) + 1) % pills.length].dataset.look);
  }, 3400);
  document.querySelector('.try-stage').addEventListener('pointerdown', () => { touched = true; clearInterval(timer); });
  const platform = (navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || '';
  if (/^mac/i.test(platform) && !navigator.maxTouchPoints) by('try-mac').hidden = false;
  by('try-share').addEventListener('click', async () => {
    const url = 'https://www.ammonlim.com/try/', note = by('try-copied');
    if (navigator.share) { try { await navigator.share({ title: 'Furnish your new flat', url }); return; } catch (e) { if (e && e.name === 'AbortError') return; } }
    try { await navigator.clipboard.writeText(url); note.textContent = 'The link is copied. Paste it into a message to yourself.'; } catch { note.textContent = 'Open www.ammonlim.com/try on your computer.'; }
  });
})();
