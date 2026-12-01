import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';

import PostComposerModal from '../components/PostComposerModal';

vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: true }) }));
vi.mock('../api/issues', () => ({ fetchIssueAgenda: vi.fn().mockResolvedValue({ items: [{ slug: 'immigration', title: 'Immigration' }] }) }));
vi.mock('../api/civic', () => ({ createDiscussion: vi.fn(), createImageDiscussion: vi.fn() }));

it('keeps Publish disabled until the required civic issue is explicitly confirmed', async () => {
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} /></MemoryRouter>);
  fireEvent.change(screen.getByRole('textbox', { name: /Commentary/ }), { target: { value: 'A sourced community update.' } });
  await waitFor(() => expect(screen.getByRole('option', { name: 'Immigration' })).toBeTruthy());
  fireEvent.change(screen.getByRole('combobox', { name: /Civic issue/ }), { target: { value: 'immigration' } });
  expect(screen.getByRole('button', { name: 'Confirm issue first' }).hasAttribute('disabled')).toBe(true);
  fireEvent.click(screen.getByRole('checkbox', { name: /I confirm this post belongs under Immigration/ }));
  expect(screen.getByRole('button', { name: 'Publish' }).hasAttribute('disabled')).toBe(false);
});
