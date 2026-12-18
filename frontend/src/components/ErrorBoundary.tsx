import React, { Component, ReactNode } from "react";

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
  error?: Error;
}

const ASSET_RELOAD_KEY = "wtp:last-stale-asset-reload";
const ASSET_RELOAD_COOLDOWN_MS = 60_000;
const ASSET_RELOAD_PARAM = "wtp_asset_reload";

export function staleAssetRecoveryUrl(href: string, now = Date.now()): string {
  const url = new URL(href);
  url.searchParams.set(ASSET_RELOAD_PARAM, String(now));
  return `${url.pathname}${url.search}${url.hash}`;
}

export function recoverFromStaleAsset(
  location: Pick<Location, "href" | "replace"> = window.location,
  now = Date.now(),
): void {
  location.replace(staleAssetRecoveryUrl(location.href, now));
}

export function isStaleAssetError(error: Error): boolean {
  const message = `${error.name} ${error.message}`.toLowerCase();
  return (
    message.includes("failed to fetch dynamically imported module") ||
    message.includes("error loading dynamically imported module") ||
    message.includes("importing a module script failed") ||
    message.includes("chunkloaderror") ||
    (message.includes("loading chunk") && message.includes("failed"))
  );
}

class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(error: Error) {
    return { hasError: true, error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    if (!isStaleAssetError(error)) return;

    // A user can keep an older SPA build open while a new deploy replaces its
    // hashed lazy-loaded chunks. Navigate once with a cache-busting query so
    // GitHub Pages and the browser must fetch the current HTML entrypoint.
    // An ordinary reload can reuse cached HTML and request the missing chunk
    // again. The cooldown prevents a bad deploy or network outage from causing
    // a reload loop; in that case the normal recovery screen remains visible.
    const now = Date.now();
    try {
      const lastReload = Number(window.sessionStorage.getItem(ASSET_RELOAD_KEY) || 0);
      if (now - lastReload < ASSET_RELOAD_COOLDOWN_MS) return;
      window.sessionStorage.setItem(ASSET_RELOAD_KEY, String(now));
    } catch {
      // Storage can be unavailable in strict privacy modes. A single reload is
      // still the most useful recovery for a missing deploy asset.
    }
    recoverFromStaleAsset();
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="bg-red-900/20 border border-red-500/40 text-red-300 p-6 rounded-xl mt-4">
          <h2 className="font-bold text-lg mb-2">Something went wrong.</h2>
          <div className="mb-4">{this.state.error?.message}</div>
          <div className="flex items-center gap-3">
            <button
              onClick={() => recoverFromStaleAsset()}
              className="rounded-lg bg-red-500/20 border border-red-500/30 px-4 py-2 text-sm font-medium text-red-300 hover:bg-red-500/30 transition-colors"
            >
              Reload Page
            </button>
            <a
              href="/"
              className="rounded-lg bg-white/5 border border-white/10 px-4 py-2 text-sm font-medium text-white/70 hover:bg-white/10 transition-colors no-underline"
            >
              Return to Home
            </a>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

export default ErrorBoundary;

