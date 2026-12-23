const ASSET_RELOAD_KEY = 'wtp:last-stale-asset-reload';
const ASSET_RELOAD_COOLDOWN_MS = 60_000;
const ASSET_RELOAD_PARAM = 'wtp_asset_reload';

type RecoveryLocation = Pick<Location, 'href' | 'replace'>;
type RecoveryStorage = Pick<Storage, 'getItem' | 'setItem'>;

function availableSessionStorage(): RecoveryStorage | undefined {
  try {
    return window.sessionStorage;
  } catch {
    return undefined;
  }
}

export function staleAssetRecoveryUrl(href: string, now = Date.now()): string {
  const url = new URL(href);
  url.searchParams.set(ASSET_RELOAD_PARAM, String(now));
  return `${url.pathname}${url.search}${url.hash}`;
}

export function recoverFromStaleAsset(
  location: RecoveryLocation = window.location,
  now = Date.now(),
): void {
  location.replace(staleAssetRecoveryUrl(location.href, now));
}

export function isStaleAssetError(error: unknown): boolean {
  const candidate = error instanceof Error ? error : new Error(String(error));
  const message = `${candidate.name} ${candidate.message}`.toLowerCase();
  return (
    message.includes('failed to fetch dynamically imported module') ||
    message.includes('error loading dynamically imported module') ||
    message.includes('importing a module script failed') ||
    message.includes('chunkloaderror') ||
    (message.includes('loading chunk') && message.includes('failed'))
  );
}

export function attemptStaleAssetRecovery(
  error: unknown,
  location: RecoveryLocation = window.location,
  storage: RecoveryStorage | undefined = availableSessionStorage(),
  now = Date.now(),
): boolean {
  if (!isStaleAssetError(error)) return false;

  // Check both session storage and the current URL. The URL timestamp still
  // prevents a reload loop when storage is unavailable in privacy mode.
  const urlReload = Number(new URL(location.href).searchParams.get(ASSET_RELOAD_PARAM) || 0);
  let storedReload = 0;
  try {
    storedReload = Number(storage?.getItem(ASSET_RELOAD_KEY) || 0);
  } catch {
    // The URL guard above remains available when session storage is blocked.
  }
  if (now - Math.max(urlReload, storedReload) < ASSET_RELOAD_COOLDOWN_MS) return false;

  try {
    storage?.setItem(ASSET_RELOAD_KEY, String(now));
  } catch {
    // Recovery still works without storage because the replacement URL is marked.
  }
  recoverFromStaleAsset(location, now);
  return true;
}

export function installStaleAssetRecovery(
  target: Pick<EventTarget, 'addEventListener' | 'removeEventListener'> = window,
  location: RecoveryLocation = window.location,
  storage: RecoveryStorage | undefined = availableSessionStorage(),
  now: () => number = Date.now,
): () => void {
  const onPreloadError = (event: Event) => {
    const error = (event as CustomEvent<unknown>).detail;
    if (!attemptStaleAssetRecovery(error, location, storage, now())) return;
    // Vite otherwise rethrows the failed preload after this event, briefly
    // exposing the generic error boundary before navigation completes.
    event.preventDefault();
  };

  target.addEventListener('vite:preloadError', onPreloadError);
  return () => target.removeEventListener('vite:preloadError', onPreloadError);
}
