import { describe, expect, it } from 'vitest';

import { SEEN_VISIBILITY_DELAY_MS, prioritizeUnseenEntries, shouldRestoreFeedScroll } from '../pages/WatchVideoPage';

describe('feed continuity', () => {
  it('keeps unseen posts first while preserving the relative order of both groups', () => {
    const entries = [
      { key: 'post:4' },
      { key: 'video:3' },
      { key: 'government:2' },
      { key: 'post:1' },
    ];

    expect(prioritizeUnseenEntries(entries, new Set(['post:4', 'government:2']), (entry) => entry.key))
      .toEqual([
        { key: 'video:3' },
        { key: 'post:1' },
        { key: 'post:4' },
        { key: 'government:2' },
      ]);
  });

  it('does not disturb a feed when nothing has been seen', () => {
    const entries = [{ key: 'post:2' }, { key: 'post:1' }];
    expect(prioritizeUnseenEntries(entries, new Set(), (entry) => entry.key)).toEqual(entries);
  });

  it('records a substantially visible card without making the reader linger', () => {
    expect(SEEN_VISIBILITY_DELAY_MS).toBe(700);
  });

  it('restores only established browser-back navigation, never a fresh visit or reload', () => {
    expect(shouldRestoreFeedScroll('POP', 2, 'navigate', true)).toBe(true);
    expect(shouldRestoreFeedScroll('POP', 0, 'back_forward', false)).toBe(true);
    expect(shouldRestoreFeedScroll('PUSH', 2, 'navigate', true)).toBe(false);
    expect(shouldRestoreFeedScroll('POP', 2, 'reload', true)).toBe(false);
    expect(shouldRestoreFeedScroll('POP', 0, 'navigate', false)).toBe(false);
  });
});

