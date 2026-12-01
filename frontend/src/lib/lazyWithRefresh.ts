import React from 'react';

const RETRY_QUERY = '__asset_retry';
const RETRY_WINDOW_MS = 60_000;

export function isRecoverableLazyImportError(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error || '');
  return /Failed to fetch dynamically imported module|Importing a module script failed|error loading dynamically imported module|ChunkLoadError/i.test(message);
}

function clearRetryMarker() {
  if (typeof window === 'undefined') return;
  try {
    const url = new URL(window.location.href);
    const retryKey = `wtp:lazy-retry:${url.pathname}`;
    window.sessionStorage.removeItem(retryKey);
    if (url.searchParams.has(RETRY_QUERY)) {
      url.searchParams.delete(RETRY_QUERY);
      window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}${url.hash}`);
    }
  } catch {
    // The imported page is already usable; marker cleanup is best-effort.
  }
}

export default function lazyWithRefresh<T extends React.ComponentType<any>>(
  loader: () => Promise<{ default: T }>,
) {
  return React.lazy(async () => {
    try {
      const module = await loader();
      clearRetryMarker();
      return module;
    } catch (error) {
      if (typeof window !== 'undefined' && isRecoverableLazyImportError(error)) {
        try {
          const url = new URL(window.location.href);
          const retryKey = `wtp:lazy-retry:${url.pathname}`;
          const lastRetry = Number(window.sessionStorage.getItem(retryKey) || 0);
          if (!lastRetry || Date.now() - lastRetry > RETRY_WINDOW_MS) {
            window.sessionStorage.setItem(retryKey, String(Date.now()));
            url.searchParams.set(RETRY_QUERY, String(Date.now()));
            window.location.replace(url.toString());
            return await new Promise<never>(() => {});
          }
        } catch {
          // Fall through to the normal error boundary if storage/navigation fails.
        }
      }
      throw error;
    }
  });
}
