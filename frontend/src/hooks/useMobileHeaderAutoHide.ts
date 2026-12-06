import { useEffect } from 'react';

const MOBILE_QUERY = '(max-width: 639px)';
const TOP_REVEAL_POINT = 12;
const DIRECTION_THRESHOLD = 8;

/**
 * Keeps the compact mobile header visible at the top and while scrolling up,
 * then gets it out of the way while the reader scrolls down.
 *
 * The state lives on the document element so the shared sector header and
 * sticky content immediately use the same offset without competing scroll
 * listeners.
 */
export default function useMobileHeaderAutoHide() {
  useEffect(() => {
    const media = window.matchMedia?.(MOBILE_QUERY);
    if (!media) return;

    let lastY = Math.max(window.scrollY, 0);
    let ticking = false;

    const showHeader = () => document.documentElement.classList.remove('wtp-mobile-header-hidden');

    const update = () => {
      ticking = false;
      if (!media.matches) {
        showHeader();
        lastY = Math.max(window.scrollY, 0);
        return;
      }

      const nextY = Math.max(window.scrollY, 0);
      const delta = nextY - lastY;

      if (nextY <= TOP_REVEAL_POINT || delta < -DIRECTION_THRESHOLD) {
        showHeader();
      } else if (delta > DIRECTION_THRESHOLD) {
        document.documentElement.classList.add('wtp-mobile-header-hidden');
      }

      lastY = nextY;
    };

    const onScroll = () => {
      if (ticking) return;
      ticking = true;
      window.requestAnimationFrame(update);
    };

    const onMediaChange = () => {
      showHeader();
      lastY = Math.max(window.scrollY, 0);
    };

    window.addEventListener('scroll', onScroll, { passive: true });
    media.addEventListener?.('change', onMediaChange);

    return () => {
      window.removeEventListener('scroll', onScroll);
      media.removeEventListener?.('change', onMediaChange);
      showHeader();
    };
  }, []);
}
