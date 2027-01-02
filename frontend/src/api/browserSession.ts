let accessToken: string | null = null;
let viewerId: number | null = null;
let viewerVersion = 0;

export const browserSessionHeaders = { 'X-WTP-Browser-Session': '1' };

export function getAccessToken() {
  return accessToken;
}

export function setAccessToken(token: string | null) {
  accessToken = token;
}

export function setSessionViewer(id: number | null) {
  if (id !== viewerId) viewerVersion += 1;
  viewerId = id;
}

export function getSessionCacheScope() {
  return viewerVersion;
}

export async function withSessionLock<T>(operation: () => Promise<T>): Promise<T> {
  // Coordinate refresh cookie rotation between tabs when supported.
  return navigator.locks
    ? await navigator.locks.request('wtp-browser-session', operation)
    : operation();
}
