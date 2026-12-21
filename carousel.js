/* A slow, continuous card carousel that loops without a seam, shared by the homepage
   track record and the buying page's buyer cases. The cards are repeated so the strip can
   wrap round. It eases to a stop while a mouse is over it or it has keyboard focus, gives
   way to anyone who swipes or scrolls it, and starts moving as soon as the page loads.
   Use it with loopCarousel(element), or mark static markup with data-loop-carousel. */
window.loopCarousel = function loopCarousel(el) {
  const SPEED = 30; // pixels per second
  const cards = [...el.children];
  if (cards.length < 2 || el.classList.contains('is-carousel')) return;
  const addCopies = () => cards.forEach(card => {
    const copy = card.cloneNode(true);
    copy.setAttribute('aria-hidden', 'true');
    copy.inert = true;
    el.appendChild(copy);
  });
  addCopies();
  el.classList.add('is-carousel');
  el.parentElement.classList.add('is-carousel-wrap');
  const loopWidth = () => el.children[cards.length].offsetLeft - cards[0].offsetLeft;
  // Wide screens need more than one repeat so the strip never runs out before it wraps.
  const fill = () => {
    for (let i = 0; i < 6 && el.scrollWidth - loopWidth() < el.clientWidth + 40; i++) addCopies();
  };
  fill();
  window.addEventListener('resize', fill);

  let hovering = false, focused = false;
  let heldUntil = 0, pos = el.scrollLeft, lastSet = el.scrollLeft, speed = SPEED, last = performance.now();
  const hold = ms => { heldUntil = Math.max(heldUntil, Date.now() + ms); speed = 0; };

  const frame = now => {
    const dt = Math.min(0.25, (now - last) / 1000);
    last = now;
    if (Date.now() >= heldUntil) {
      if (Math.abs(el.scrollLeft - lastSet) > 2) pos = el.scrollLeft;
      const target = !hovering && !focused ? SPEED : 0;
      speed += (target - speed) * Math.min(1, dt * 2.5);
      if (speed > 0.2) {
        pos += speed * dt;
        const w = loopWidth();
        if (w > 0 && pos >= w) pos -= w;
        el.scrollLeft = pos;
        lastSet = el.scrollLeft;
      }
    }
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);

  el.addEventListener('scroll', () => {
    if (Math.abs(el.scrollLeft - lastSet) > 2) hold(1500);
  }, { passive: true });
  ['pointerdown', 'touchstart', 'wheel', 'keydown'].forEach(type =>
    el.addEventListener(type, () => hold(2500), { passive: true }));
  el.addEventListener('touchend', () => hold(2500), { passive: true });
  el.addEventListener('pointerenter', e => { if (e.pointerType === 'mouse') hovering = true; });
  el.addEventListener('pointerleave', e => { if (e.pointerType === 'mouse') hovering = false; });
  el.addEventListener('focusin', () => { focused = el.matches(':focus-visible') || !!el.querySelector(':focus-visible'); });
  el.addEventListener('focusout', () => { focused = false; });
};

document.querySelectorAll('[data-loop-carousel]').forEach(el => window.loopCarousel(el));
