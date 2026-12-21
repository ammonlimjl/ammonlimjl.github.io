// Buyers page motion: sections ease in as they scroll into view, and the 3RV rounds draw their
// connecting line while the dots narrow from a wide search to one home. Skipped entirely when the
// visitor prefers reduced motion; without this script everything shows in its final state.
(() => {
  const page = document.querySelector('.rv-page');
  if (!page || !('IntersectionObserver' in window)) return;
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;

  // Buyer case cards are left out: they move in their own looping carousel (/carousel.js).
  const groups = ['.benefits > h2', '.benefit', '.shortlist', '.review-card', '.meet-photo', '.meet-copy > *', '.process-head', '.rounds > .round', '.pace', '.closing > *', '.more-link', '.cases > h2', '.cases > p', '.review > .eyebrow', '.cases > .eyebrow'];
  const io = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.add('is-in');
      io.unobserve(entry.target);
    }
  }, { rootMargin: '0px 0px -10% 0px', threshold: 0.12 });

  page.classList.add('has-motion');
  const fold = window.innerHeight;
  for (const selector of groups) {
    page.querySelectorAll(selector).forEach((el) => {
      // Leave anything already on screen alone, so nothing visible blinks out and back in.
      if (el.getBoundingClientRect().top < fold) return;
      const siblings = [...el.parentElement.children].filter((child) => child.matches(selector));
      el.style.setProperty('--d', Math.min(siblings.indexOf(el) * 120, 480) + 'ms');
      el.classList.add('reveal');
      io.observe(el);
    });
  }

  const rounds = page.querySelector('.rounds');
  if (rounds) {
    if (rounds.getBoundingClientRect().top < fold * 0.9) rounds.classList.add('is-in');
    else io.observe(rounds);
  }
})();
