import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';

import { createDiscussion } from '../api/civic';
import PostComposerModal from '../components/PostComposerModal';

vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: true }) }));
vi.mock('../api/issues', () => ({ fetchIssueAgenda: vi.fn().mockResolvedValue({
  items: [{ slug: 'immigration', title: 'Immigration' }],
  posting_topics: [
    { slug: 'hemp-cannabis', title: 'Hemp & Cannabis' },
    { slug: 'uncategorized', title: 'New / Uncategorized' },
  ],
}) }));
vi.mock('../api/civic', () => ({ createDiscussion: vi.fn(), createImageDiscussion: vi.fn() }));

it('shows the video link field as soon as the composer opens', () => {
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} /></MemoryRouter>);

  expect(screen.getByRole('textbox', { name: /Video link/ })).toBeTruthy();
});

it('keeps Publish disabled until the required civic issue is explicitly confirmed', async () => {
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} /></MemoryRouter>);
  fireEvent.click(screen.getByRole('button', { name: 'Text' }));
  fireEvent.change(screen.getByRole('textbox', { name: /Commentary/ }), { target: { value: 'A sourced community update.' } });
  await waitFor(() => expect(screen.getByRole('option', { name: 'Immigration' })).toBeTruthy());
  fireEvent.change(screen.getByRole('combobox', { name: /Civic issue/ }), { target: { value: 'immigration' } });
  expect(screen.getByRole('button', { name: 'Confirm issue first' }).hasAttribute('disabled')).toBe(true);
  fireEvent.click(screen.getByRole('checkbox', { name: /I confirm this post belongs under Immigration/ }));
  expect(screen.getByRole('button', { name: 'Publish' }).hasAttribute('disabled')).toBe(false);
});


it('identifies a published video so the feed can open it directly', async () => {
  const onPublished = vi.fn();
  vi.mocked(createDiscussion).mockResolvedValueOnce({ id: 687, moderation_status: 'published', message: 'Posted' });
  render(<MemoryRouter><PostComposerModal open initialAction="video" onClose={vi.fn()} onPublished={onPublished} /></MemoryRouter>);
  fireEvent.change(screen.getByRole('textbox', { name: /Video link/ }), { target: { value: 'https://www.youtube.com/watch?v=gbIKDIUkFZ4' } });
  await waitFor(() => expect(screen.getByRole('option', { name: 'Immigration' })).toBeTruthy());
  fireEvent.change(screen.getByRole('combobox', { name: /Civic issue/ }), { target: { value: 'immigration' } });
  fireEvent.click(screen.getByRole('checkbox', { name: /I confirm this post belongs under Immigration/ }));
  fireEvent.click(screen.getByRole('button', { name: 'Publish' }));
  await waitFor(() => expect(onPublished).toHaveBeenCalledWith(687, 'video'));
});


it('offers a temporary uncategorized agenda for genuinely new civic topics', async () => {
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} /></MemoryRouter>);
  fireEvent.click(screen.getByRole('button', { name: 'Text' }));
  fireEvent.change(screen.getByRole('textbox', { name: /Commentary/ }), { target: { value: 'This introduces a new civic agenda.' } });
  await waitFor(() => expect(screen.getByRole('option', { name: 'New / Uncategorized' })).toBeTruthy());
  fireEvent.change(screen.getByRole('combobox', { name: /Civic issue/ }), { target: { value: 'uncategorized' } });
  expect(screen.getByText(/introduces a civic agenda that is not listed yet/)).toBeTruthy();
  fireEvent.click(screen.getByRole('checkbox', { name: /I confirm this post belongs under New \/ Uncategorized/ }));
  expect(screen.getByRole('button', { name: 'Publish' }).hasAttribute('disabled')).toBe(false);
});

it('keeps the narrow mobile composer contained without opening the keyboard', () => {
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} /></MemoryRouter>);

  const dialog = screen.getByRole('dialog');
  const videoInput = screen.getByRole('textbox', { name: /Video link/ });
  expect(dialog.className).toContain('overflow-x-hidden');
  expect(dialog.querySelector('form')?.className).toContain('min-w-0');
  expect(document.activeElement).not.toBe(videoInput);

  fireEvent.click(screen.getByRole('button', { name: 'Text' }));
  expect(document.activeElement).not.toBe(screen.getByRole('textbox', { name: /Commentary/ }));

  fireEvent.click(screen.getByRole('button', { name: 'Image' }));
  expect(document.activeElement).not.toBe(screen.getByLabelText('Attached image'));
});

