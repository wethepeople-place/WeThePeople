import { type RefObject, useEffect } from 'react';

const CARD_SELECTOR = '[data-feed-post-id], [data-video-id], [data-official-event-id]';
const ANCHOR_SELECTOR = `[data-feed-scroll-anchor], ${CARD_SELECTOR}`;

type ScrollAnchor = {
  element: HTMLElement;
  top: number;
};

function selectAnchor(root: HTMLElement): ScrollAnchor | null {
  const viewportHeight = window.innerHeight || document.documentElement.clientHeight;
  const visible = Array.from(root.querySelectorAll<HTMLElement>(ANCHOR_SELECTOR))
    .map((element) => ({ element, rect: element.getBoundingClientRect() }))
    .filter(({ rect }) => rect.bottom > 0 && rect.top < viewportHeight);

  if (!visible.length) return null;
  const explicit = visible.filter(({ element }) => element.hasAttribute('data-feed-scroll-anchor'));
  const candidates = explicit.length ? explicit : visible;
  const belowTop = candidates
    .filter(({ rect }) => rect.top >= 0)
    .sort((left, right) => left.rect.top - right.rect.top)[0];
  const selected = belowTop || candidates.sort((left, right) => right.rect.top - left.rect.top)[0];
  return { element: selected.element, top: selected.rect.top };
}

/**
 * Keeps the content currently under the reader's eyes in the same place when
 * a card above it changes height (for example, when a third-party player or
 * an asynchronous preview finishes loading).
 */
export default function useStableFeedScroll(rootRef: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const root = rootRef.current;
    if (!root || typeof ResizeObserver === 'undefined') return;

    let anchor = selectAnchor(root);
    let frame = 0;
    let compensating = false;
    const observed = new Set<Element>();

    const captureAnchor = () => {
      frame = 0;
      if (!compensating) anchor = selectAnchor(root);
    };
    const scheduleCapture = () => {
      if (!frame) frame = window.requestAnimationFrame(captureAnchor);
    };
    const stabilize = () => {
      if (!anchor || !anchor.element.isConnected || window.scrollY < 1) {
        anchor = selectAnchor(root);
        return;
      }
      const nextTop = anchor.element.getBoundingClientRect().top;
      const delta = nextTop - anchor.top;
      if (Math.abs(delta) < 0.5) return;

      compensating = true;
      window.scrollBy(0, delta);
      if (typeof performance.mark === 'function') {
        performance.mark('wtp-feed-scroll-compensation', { detail: { delta } });
      }
      window.requestAnimationFrame(() => {
        compensating = false;
        anchor = selectAnchor(root);
      });
    };
    const resizeObserver = new ResizeObserver(stabilize);
    const observeTargets = () => {
      [root, ...Array.from(root.querySelectorAll<HTMLElement>(ANCHOR_SELECTOR))].forEach((element) => {
        if (observed.has(element)) return;
        observed.add(element);
        resizeObserver.observe(element);
      });
    };
    const mutationObserver = new MutationObserver(() => {
      observeTargets();
      stabilize();
    });

    observeTargets();
    mutationObserver.observe(root, { childList: true, subtree: true });
    window.addEventListener('scroll', scheduleCapture, { passive: true });
    window.addEventListener('resize', scheduleCapture);

    return () => {
      window.removeEventListener('scroll', scheduleCapture);
      window.removeEventListener('resize', scheduleCapture);
      mutationObserver.disconnect();
      resizeObserver.disconnect();
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, [rootRef]);
}

