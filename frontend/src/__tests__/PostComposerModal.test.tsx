import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';

import { createAgendaProposal, createDiscussion } from '../api/civic';
import PostComposerModal from '../components/PostComposerModal';

vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: true }) }));
vi.mock('../api/issues', () => ({ fetchIssueAgenda: vi.fn().mockResolvedValue({
  items: [{ slug: 'immigration', title: 'Immigration' }],
  posting_topics: [
    { slug: 'hemp-cannabis', title: 'Hemp & Cannabis' },
    { slug: 'uncategorized', title: 'New / Uncategorized' },
  ],
}) }));
vi.mock('../api/civic', () => ({ createAgendaProposal: vi.fn(), createDiscussion: vi.fn(), createImageDiscussion: vi.fn() }));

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
  await waitFor(() => expect(onPublished).toHaveBeenCalledWith(687, 'video', undefined));
});

it('publishes an X status link as a civic post, including iPhone share parameters', async () => {
  const onPublished = vi.fn();
  vi.mocked(createDiscussion).mockResolvedValueOnce({ id: 688, moderation_status: 'published', message: 'Posted' });
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} onPublished={onPublished} /></MemoryRouter>);
  const url = 'https://x.com/zerohedge/status/2131099243796410433?a=i1mmm6-oTA16RN-h51c&s=46';
  fireEvent.change(screen.getByRole('textbox', { name: /Video link or X post/ }), { target: { value: url } });
  await waitFor(() => expect(screen.getByRole('option', { name: 'Immigration' })).toBeTruthy());
  fireEvent.change(screen.getByRole('combobox', { name: /Civic issue/ }), { target: { value: 'immigration' } });
  fireEvent.click(screen.getByRole('checkbox', { name: /I confirm this post belongs under Immigration/ }));
  fireEvent.click(screen.getByRole('button', { name: 'Publish' }));
  await waitFor(() => expect(createDiscussion).toHaveBeenCalledWith({ body: '', issue_slug: 'immigration', link_url: url }));
  expect(onPublished).toHaveBeenCalledWith(688, 'post', undefined);
});

it('uses the server classification for a TikTok short link that resolves to a photo post', async () => {
  const onPublished = vi.fn();
  vi.mocked(createDiscussion).mockResolvedValueOnce({ id: 778, moderation_status: 'published', message: 'Posted', content_kind: 'post' });
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} onPublished={onPublished} /></MemoryRouter>);
  const url = 'https://www.tiktok.com/t/ZPFRAeKku/';
  fireEvent.change(screen.getByRole('textbox', { name: /Video link or X post/ }), { target: { value: url } });
  await waitFor(() => expect(screen.getByRole('option', { name: 'Immigration' })).toBeTruthy());
  fireEvent.change(screen.getByRole('combobox', { name: /Civic issue/ }), { target: { value: 'immigration' } });
  fireEvent.click(screen.getByRole('checkbox', { name: /I confirm this post belongs under Immigration/ }));
  fireEvent.click(screen.getByRole('button', { name: 'Publish' }));

  await waitFor(() => expect(createDiscussion).toHaveBeenCalledWith({ body: '', issue_slug: 'immigration', video_url: url }));
  expect(onPublished).toHaveBeenCalledWith(778, 'post', undefined);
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
  expect(videoInput.className).toContain('text-base');
  expect(screen.getByRole('combobox', { name: /Civic issue/ }).className).toContain('text-base');
  expect(document.activeElement).not.toBe(videoInput);

  fireEvent.click(screen.getByRole('button', { name: 'Text' }));
  const commentary = screen.getByRole('textbox', { name: /Commentary/ });
  expect(commentary.className).toContain('text-base');
  expect(document.activeElement).not.toBe(commentary);

  fireEvent.click(screen.getByRole('button', { name: 'Image' }));
  expect(document.activeElement).not.toBe(screen.getByLabelText('Attached image'));
});



it('creates a public proposed agenda from an uncategorized post', async () => {
  const onPublished = vi.fn();
  vi.mocked(createDiscussion).mockResolvedValueOnce({ id: 902, moderation_status: 'published', message: 'Posted' });
  vi.mocked(createAgendaProposal).mockResolvedValueOnce({
    id: 12,
    slug: 'ai-in-schools',
    title: 'AI in Schools',
    summary: 'How schools should use and regulate artificial intelligence.',
    status: 'proposed',
    support_count: 1,
    viewer_supports: true,
    author: { id: 1, display_name: 'Community member' },
    source_post: { id: 902, body: 'A new topic.', created_at: '2026-12-06T00:00:00Z' },
    approved_issue_slug: null,
    duplicate_of_id: null,
    review_note: null,
    created_at: '2026-12-06T00:00:00Z',
    updated_at: '2026-12-06T00:00:00Z',
  });
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} onPublished={onPublished} /></MemoryRouter>);

  fireEvent.click(screen.getByRole('button', { name: 'Text' }));
  fireEvent.change(screen.getByRole('textbox', { name: /Commentary/ }), { target: { value: 'A new topic.' } });
  await waitFor(() => expect(screen.getByRole('option', { name: 'New / Uncategorized' })).toBeTruthy());
  fireEvent.change(screen.getByRole('combobox', { name: /Civic issue/ }), { target: { value: 'uncategorized' } });
  fireEvent.click(screen.getByRole('checkbox', { name: /create a proposed agenda/ }));
  fireEvent.change(screen.getByRole('textbox', { name: /Proposed agenda name/ }), { target: { value: 'AI in Schools' } });
  fireEvent.change(screen.getByRole('textbox', { name: /Why this deserves/ }), { target: { value: 'How schools should use and regulate artificial intelligence.' } });
  fireEvent.click(screen.getByRole('checkbox', { name: /I confirm this post belongs under New \/ Uncategorized/ }));
  fireEvent.click(screen.getByRole('button', { name: 'Publish & propose agenda' }));

  await waitFor(() => expect(createAgendaProposal).toHaveBeenCalledWith({
    title: 'AI in Schools',
    summary: 'How schools should use and regulate artificial intelligence.',
    source_post_id: 902,
  }));
  expect(onPublished).toHaveBeenCalledWith(902, 'post', 'ai-in-schools');
});

it('opens a focused agenda form and submits the proposal without the general post controls', async () => {
  const onPublished = vi.fn();
  vi.mocked(createDiscussion).mockResolvedValueOnce({ id: 903, moderation_status: 'published', message: 'Posted' });
  vi.mocked(createAgendaProposal).mockResolvedValueOnce({
    id: 13,
    slug: 'public-transit-access',
    title: 'Public Transit Access',
    summary: 'Make reliable public transit available to more communities.',
    status: 'proposed',
    support_count: 1,
    viewer_supports: true,
    author: { id: 1, display_name: 'Community member' },
    source_post: { id: 903, body: 'Make reliable public transit available to more communities.', created_at: '2026-12-13T00:00:00Z' },
    approved_issue_slug: null,
    duplicate_of_id: null,
    review_note: null,
    created_at: '2026-12-13T00:00:00Z',
    updated_at: '2026-12-13T00:00:00Z',
  });

  render(<MemoryRouter><PostComposerModal open initialAction="agenda" onClose={vi.fn()} onPublished={onPublished} /></MemoryRouter>);

  expect(screen.getByRole('heading', { name: 'Add an agenda' })).toBeTruthy();
  expect(screen.queryByLabelText('Post type')).toBeNull();
  expect(screen.queryByRole('combobox', { name: /Civic issue/ })).toBeNull();
  fireEvent.change(screen.getByRole('textbox', { name: /Agenda name/ }), { target: { value: 'Public Transit Access' } });
  fireEvent.change(screen.getByRole('textbox', { name: /Why this should be on the agenda/ }), { target: { value: 'Make reliable public transit available to more communities.' } });
  fireEvent.click(screen.getByRole('button', { name: 'Submit agenda' }));

  await waitFor(() => expect(createDiscussion).toHaveBeenCalledWith({
    body: 'Make reliable public transit available to more communities.',
    issue_slug: 'uncategorized',
  }));
  expect(createAgendaProposal).toHaveBeenCalledWith({
    title: 'Public Transit Access',
    summary: 'Make reliable public transit available to more communities.',
    source_post_id: 903,
  });
  expect(onPublished).toHaveBeenCalledWith(903, 'post', 'public-transit-access');
});

