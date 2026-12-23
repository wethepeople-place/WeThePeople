import { useEffect, useState } from 'react';

type NetworkInformationLike = {
  saveData?: boolean;
  effectiveType?: string;
  addEventListener?: (type: 'change', listener: () => void) => void;
  removeEventListener?: (type: 'change', listener: () => void) => void;
};

type NavigatorWithConnection = Navigator & {
  connection?: NetworkInformationLike;
  mozConnection?: NetworkInformationLike;
  webkitConnection?: NetworkInformationLike;
};

function currentConnection() {
  if (typeof navigator === 'undefined') return undefined;
  const value = navigator as NavigatorWithConnection;
  return value.connection || value.mozConnection || value.webkitConnection;
}

export function prefersReducedData(
  connection: Pick<NetworkInformationLike, 'saveData' | 'effectiveType'> | undefined,
  mediaQueryMatches = false,
) {
  const effectiveType = connection?.effectiveType?.toLowerCase();
  return Boolean(
    mediaQueryMatches
    || connection?.saveData
    || effectiveType === 'slow-2g'
    || effectiveType === '2g',
  );
}

function readReducedData() {
  const mediaQueryMatches = typeof window !== 'undefined'
    && typeof window.matchMedia === 'function'
    && window.matchMedia('(prefers-reduced-data: reduce)').matches;
  return prefersReducedData(currentConnection(), mediaQueryMatches);
}

export default function useReducedData() {
  const [reducedData, setReducedData] = useState(readReducedData);

  useEffect(() => {
    const connection = currentConnection();
    const mediaQuery = typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      ? window.matchMedia('(prefers-reduced-data: reduce)')
      : undefined;
    const sync = () => setReducedData(readReducedData());

    connection?.addEventListener?.('change', sync);
    mediaQuery?.addEventListener?.('change', sync);
    return () => {
      connection?.removeEventListener?.('change', sync);
      mediaQuery?.removeEventListener?.('change', sync);
    };
  }, []);

  return reducedData;
}
