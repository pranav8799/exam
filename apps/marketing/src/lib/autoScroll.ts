/**
 * Card strips that move by themselves and can also be scrolled by the visitor.
 *
 * Markup: a scroll container with `data-auto-scroll`, holding one track whose children are the same
 * cards repeated `data-copies` times. The container scrolls natively (swipe, trackpad, keyboard), so it
 * still works without this script; the script adds the slow movement, the endless loop and mouse drag.
 */
const SPEED = 50; // px per second
const RESUME_AFTER = 2000; // ms of quiet after the visitor scrolls

function setup(box: HTMLElement) {
  const track = box.firstElementChild as HTMLElement | null;
  const copies = Number(box.dataset.copies ?? 1);
  if (!track || copies < 2) return;

  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  const cards = Array.from(track.children) as HTMLElement[];
  const perCopy = cards.length / copies;
  // Width of one copy, gap included. Zero while the copies are hidden (reduced motion).
  const copyWidth = () => (cards[perCopy].offsetParent ? cards[perCopy].offsetLeft - cards[0].offsetLeft : 0);

  let pos = 0; // own position: scrollLeft may be rounded to whole pixels
  let last = 0;
  let frame = 0;
  let holdUntil = 0;
  let visible = false;
  let hovered = false;
  let touching = false;
  let dragFrom: { x: number; left: number } | null = null;
  let dragged = false;

  const hold = () => { holdUntil = performance.now() + RESUME_AFTER; };
  const paused = (now: number) => hovered || touching || !!dragFrom || now < holdUntil || !!box.querySelector(':focus-visible') || box.matches(':focus-visible');

  const tick = (now: number) => {
    const dt = Math.min(now - last, 100);
    last = now;
    const width = copyWidth();
    if (width > 0) {
      if (paused(now)) {
        pos = box.scrollLeft;
      } else {
        // Keep to the second copy, so there are always cards on both sides to swipe to.
        pos = width + ((pos + (SPEED * dt) / 1000) % width);
        box.scrollLeft = pos;
      }
    }
    frame = requestAnimationFrame(tick);
  };
  const update = () => {
    cancelAnimationFrame(frame);
    if (!visible || reduced.matches) return;
    pos = box.scrollLeft;
    last = performance.now();
    frame = requestAnimationFrame(tick);
  };

  new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; update(); }).observe(box);
  reduced.addEventListener('change', update);

  box.addEventListener('pointerenter', (e) => { if (e.pointerType === 'mouse') hovered = true; });
  box.addEventListener('pointerleave', () => { hovered = false; });
  box.addEventListener('wheel', hold, { passive: true });
  box.addEventListener('keydown', hold);
  box.addEventListener('touchstart', () => { touching = true; }, { passive: true });
  for (const end of ['touchend', 'touchcancel']) {
    box.addEventListener(end, () => { touching = false; hold(); }, { passive: true });
  }
  // A swipe keeps gliding after the finger lifts: wait until that has stopped.
  box.addEventListener('scroll', () => { if (performance.now() < holdUntil) hold(); }, { passive: true });

  // Mouse drag; touch already scrolls natively.
  box.addEventListener('pointerdown', (e) => {
    if (e.pointerType !== 'mouse' || e.button !== 0) return;
    dragFrom = { x: e.clientX, left: box.scrollLeft };
    dragged = false;
  });
  window.addEventListener('pointermove', (e) => {
    if (!dragFrom) return;
    const dx = e.clientX - dragFrom.x;
    if (Math.abs(dx) > 5) { dragged = true; box.classList.add('is-dragging'); }
    if (dragged) box.scrollLeft = dragFrom.left - dx;
  });
  for (const end of ['pointerup', 'pointercancel']) {
    window.addEventListener(end, () => {
      if (!dragFrom) return;
      dragFrom = null;
      box.classList.remove('is-dragging');
      if (dragged) hold();
      setTimeout(() => { dragged = false; }); // after the click that ends this drag, if any
    });
  }
  box.addEventListener('dragstart', (e) => e.preventDefault());
  // Letting go of a drag on top of a link must not open it.
  box.addEventListener('click', (e) => { if (dragged) e.preventDefault(); }, true);
}

export function initAutoScroll() {
  document.querySelectorAll<HTMLElement>('[data-auto-scroll]').forEach(setup);
}
