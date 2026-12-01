import { useEffect } from 'react';
import { useLocation } from 'react-router-dom';

/**
 * Start normal client-side route changes at the top of the destination.
 * Hash links keep the browser's anchor behavior instead.
 */
export default function RouteScrollManager() {
  const { pathname, search, hash } = useLocation();

  useEffect(() => {
    if (hash || pathname === '/videos' || pathname.startsWith('/videos/')) return;
    window.scrollTo({ top: 0, left: 0, behavior: 'auto' });
  }, [hash, pathname, search]);

  return null;
}
