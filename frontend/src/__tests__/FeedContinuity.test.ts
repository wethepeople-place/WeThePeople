import { describe, expect, it } from 'vitest';

import { prioritizeUnseenEntries } from '../pages/WatchVideoPage';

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
});

