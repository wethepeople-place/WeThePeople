import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';

import { FeedLoadingIndicator } from '../pages/WatchVideoPage';

it('shows one compact animated spinner with the single visible label Loading', () => {
  const { container } = render(<FeedLoadingIndicator ariaLabel="Loading more posts" />);

  expect(screen.getByRole('status', { name: 'Loading more posts' })).toBeTruthy();
  expect(screen.getByText('Loading')).toBeTruthy();
  expect(screen.queryByText('Loading more posts.')).toBeNull();
  expect(container.querySelector('.animate-spin')).toBeTruthy();
});
