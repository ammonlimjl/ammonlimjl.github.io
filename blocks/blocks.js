/* HDB block pages: hover and tap labels for the charts, and the search box on each town's list of blocks. Everything else works without this file. */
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
})();
