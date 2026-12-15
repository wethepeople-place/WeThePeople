import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { DEFAULT_FEED_PREFERENCES, type FeedPreferences } from '../api/governmentFeed';
import FeedPreferencesPanel from '../components/FeedPreferencesPanel';

describe('FeedPreferencesPanel', () => {
  it('lets a member turn off all system posts and saves the choice', async () => {
    const onSave = vi.fn(async (_value: FeedPreferences) => undefined);
    render(
      <FeedPreferencesPanel
        open
        authenticated
        value={DEFAULT_FEED_PREFERENCES}
        onClose={() => undefined}
        onSave={onSave}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Turn off all system posts' }));
    expect(screen.getByRole('switch', { name: 'Show all system posts' }).getAttribute('aria-checked')).toBe('false');

    fireEvent.click(screen.getByRole('button', { name: 'Save preferences' }));
    await waitFor(() => expect(onSave).toHaveBeenCalledTimes(1));
    expect(onSave.mock.calls[0][0].hidden_types).toContain('system');
  });

  it('supports hiding community posts independently', async () => {
    const onSave = vi.fn(async (_value: FeedPreferences) => undefined);
    render(
      <FeedPreferencesPanel
        open
        authenticated
        value={DEFAULT_FEED_PREFERENCES}
        onClose={() => undefined}
        onSave={onSave}
      />,
    );

    fireEvent.click(screen.getByRole('switch', { name: 'Show Community posts' }));
    fireEvent.click(screen.getByRole('button', { name: 'Save preferences' }));
    await waitFor(() => expect(onSave).toHaveBeenCalledTimes(1));
    expect(onSave.mock.calls[0][0].hidden_types).toContain('community');
  });
});

