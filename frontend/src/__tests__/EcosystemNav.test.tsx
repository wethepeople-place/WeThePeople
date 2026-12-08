import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';

import EcosystemNav from '../components/EcosystemNav';

vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: false }) }));

it('shows the global quiz, search, and desktop post actions', () => {
  render(<MemoryRouter><EcosystemNav active="core" /></MemoryRouter>);

  expect(screen.queryByRole('link', { name: 'Civic Hub' })).toBeNull();
  expect(screen.getByRole('link', { name: 'Take agenda quiz' }).getAttribute('href')).toBe('/agenda?quiz=1');
  expect(screen.getByRole('button', { name: 'Search WeThePeople' })).toBeTruthy();
  const postLink = screen.getByRole('link', { name: 'Create a civic post' });
  expect(postLink.getAttribute('href')).toBe('/videos?compose=1');
  expect(postLink.className).toContain('lg:inline-flex');
  expect(postLink.textContent).toContain('Post');
  expect(screen.getAllByText('WeThePeople')).toHaveLength(1);
});

