// Phones and tablets: the top bar slides away while the page scrolls down and comes back as
// soon as it scrolls up, with GiLu's bird flying in. Desktop keeps it fixed in place.

const SMALL_SCREEN = '(max-width: 1023px)';
const ALWAYS_SHOWN_ABOVE = 64; // px from the top of the page
const MIN_STEP = 8; // ignore tiny scroll jitter

/**
 * @param {HTMLElement} header - The app's top bar.
 * @param {HTMLElement} [sidebar] - The navigation drawer (the bar stays while it is open).
 */
export function hideTopbarOnScroll(header, sidebar) {
  const small = window.matchMedia(SMALL_SCREEN);
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  let lastY = window.scrollY;
  let hidden = false;
  let queued = false;

  const show = () => {
    if (!hidden) return;
    hidden = false;
    header.classList.remove('topbar--hidden');
    if (!reducedMotion.matches) {
      header.classList.remove('topbar--reveal');
      void header.offsetWidth; // restart the bird's animation
      header.classList.add('topbar--reveal');
    }
  };

  const hide = () => {
    if (hidden) return;
    // Keep the bar while one of its menus (search, notifications, language) is open or
    // while something inside it has keyboard focus.
    if (header.querySelector('[aria-expanded="true"]') || header.contains(document.activeElement))
      return;
    if (sidebar?.classList.contains('is-open')) return;
    hidden = true;
    header.classList.add('topbar--hidden');
  };

  const update = () => {
    queued = false;
    const y = Math.max(0, window.scrollY);
    if (!small.matches || y < ALWAYS_SHOWN_ABOVE) {
      show();
      lastY = y;
      return;
    }
    const step = y - lastY;
    if (Math.abs(step) < MIN_STEP) return;
    if (step > 0) hide();
    else show();
    lastY = y;
  };

  window.addEventListener(
    'scroll',
    () => {
      if (queued) return;
      queued = true;
      window.requestAnimationFrame(update);
    },
    { passive: true },
  );
  small.addEventListener('change', update);
  header.addEventListener('animationend', (event) => {
    if (event.animationName === 'topbar-bird-fly-in') header.classList.remove('topbar--reveal');
  });
  // Tabbing into a hidden bar brings it back.
  header.addEventListener('focusin', show);
}
