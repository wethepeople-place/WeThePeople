import { describe, expect, it } from 'vitest';

import { isRecoverableLazyImportError } from '../lib/lazyWithRefresh';

describe('lazyWithRefresh', () => {
  it.each([
    'Failed to fetch dynamically imported module: /assets/ForecastDiscoveryPage-old.js',
    'Importing a module script failed.',
    'error loading dynamically imported module',
    'ChunkLoadError: Loading chunk 42 failed',
  ])('recognizes stale deployment errors: %s', (message) => {
    expect(isRecoverableLazyImportError(new Error(message))).toBe(true);
  });

  it('does not reload for an ordinary rendering error', () => {
    expect(isRecoverableLazyImportError(new Error('Cannot read properties of undefined'))).toBe(false);
  });
});
