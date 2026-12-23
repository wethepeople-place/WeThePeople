import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import ErrorBoundary, {
  isStaleAssetError,
  recoverFromStaleAsset,
  staleAssetRecoveryUrl,
} from '../../components/ErrorBoundary';
import {
  attemptStaleAssetRecovery,
  installStaleAssetRecovery,
} from '../../utils/staleAssetRecovery';

// A component that throws during render
function ThrowingComponent({ message }: { message: string }): React.JSX.Element {
  throw new Error(message);
}

// A component that renders normally
function GoodComponent() {
  return <div>All good</div>;
}

describe('ErrorBoundary', () => {
  // Suppress console.error from React's error boundary logging
  const originalConsoleError = console.error;
  beforeEach(() => {
    console.error = vi.fn();
  });
  afterEach(() => {
    console.error = originalConsoleError;
  });

  it('renders children when no error occurs', () => {
    render(
      <ErrorBoundary>
        <GoodComponent />
      </ErrorBoundary>
    );
    expect(screen.getByText('All good')).toBeTruthy();
  });

  it('catches render errors and shows error UI', () => {
    render(
      <ErrorBoundary>
        <ThrowingComponent message="Test explosion" />
      </ErrorBoundary>
    );
    expect(screen.getByText('Something went wrong.')).toBeTruthy();
    expect(screen.getByText('Test explosion')).toBeTruthy();
  });

  it('shows a Reload Page button', () => {
    render(
      <ErrorBoundary>
        <ThrowingComponent message="Kaboom" />
      </ErrorBoundary>
    );
    expect(screen.getByText('Reload Page')).toBeTruthy();
  });

  it('shows a Return to Home link', () => {
    render(
      <ErrorBoundary>
        <ThrowingComponent message="Kaboom" />
      </ErrorBoundary>
    );
    const homeLink = screen.getByText('Return to Home');
    expect(homeLink).toBeTruthy();
    expect(homeLink.closest('a')?.getAttribute('href')).toBe('/');
  });

  it('displays the error message text', () => {
    render(
      <ErrorBoundary>
        <ThrowingComponent message="Unique error message xyz" />
      </ErrorBoundary>
    );
    expect(screen.getByText('Unique error message xyz')).toBeTruthy();
  });

  it('recognizes stale deploy asset failures', () => {
    expect(isStaleAssetError(new Error(
      'Failed to fetch dynamically imported module: https://wethepeople.place/assets/TrendChart-old.js'
    ))).toBe(true);
    expect(isStaleAssetError(new Error('Loading chunk 42 failed'))).toBe(true);
  });

  it('does not treat ordinary application errors as stale assets', () => {
    expect(isStaleAssetError(new Error('Test explosion'))).toBe(false);
  });

  it('cache-busts stale asset recovery while preserving the current route', () => {
    expect(staleAssetRecoveryUrl(
      'https://wethepeople.place/issues/housing-rent?sort=newest#discussion',
      1_797_525_900_000,
    )).toBe(
      '/issues/housing-rent?sort=newest&wtp_asset_reload=1797525900000#discussion',
    );
  });

  it('replaces the stale page with the cache-busted recovery URL', () => {
    const replace = vi.fn();
    recoverFromStaleAsset({
      href: 'https://wethepeople.place/?wtp_asset_reload=old',
      replace,
    }, 1_797_525_900_001);

    expect(replace).toHaveBeenCalledWith('/?wtp_asset_reload=1797525900001');
  });

  it('intercepts Vite preload failures before the error boundary is rendered', () => {
    const target = new EventTarget();
    const replace = vi.fn();
    const storage = { getItem: vi.fn(() => null), setItem: vi.fn() };
    const remove = installStaleAssetRecovery(
      target,
      { href: 'https://wethepeople.place/messages', replace },
      storage,
      () => 1_797_525_900_002,
    );
    const event = new CustomEvent('vite:preloadError', {
      cancelable: true,
      detail: new Error('Failed to fetch dynamically imported module: /assets/MessagesPage-old.js'),
    });

    target.dispatchEvent(event);

    expect(event.defaultPrevented).toBe(true);
    expect(storage.setItem).toHaveBeenCalledWith('wtp:last-stale-asset-reload', '1797525900002');
    expect(replace).toHaveBeenCalledWith('/messages?wtp_asset_reload=1797525900002');
    remove();
  });

  it('does not reload repeatedly when the recovery URL is already recent', () => {
    const replace = vi.fn();
    const recovered = attemptStaleAssetRecovery(
      new Error('Loading chunk 42 failed'),
      { href: 'https://wethepeople.place/messages?wtp_asset_reload=1797525900000', replace },
      undefined,
      1_797_525_900_010,
    );

    expect(recovered).toBe(false);
    expect(replace).not.toHaveBeenCalled();
  });
});

