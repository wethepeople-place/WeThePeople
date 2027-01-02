import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';

import { suggestDiscussionIssue, checkDiscussionLink, createAgendaProposal, createDiscussion } from '../api/civic';
import { fetchIssueAgenda } from '../api/issues';
import PostComposerModal from '../components/PostComposerModal';

vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: true }) }));
vi.mock('../api/issues', () => ({ fetchIssueAgenda: vi.fn().mockResolvedValue({
  items: [{ slug: 'immigration', title: 'Immigration' }],
  posting_topics: [
    { slug: 'hemp-cannabis', title: 'Hemp & Cannabis' },
    { slug: 'uncategorized', title: 'New / Uncategorized' },
  ],
}) }));
vi.mock('../api/civic', () => ({ suggestDiscussionIssue: vi.fn(), checkDiscussionLink: vi.fn().mockResolvedValue({ duplicate: false, post_id: null }), createAgendaProposal: vi.fn(), createDiscussion: vi.fn(), createImageDiscussion: vi.fn() }));
async function selectIssue(title = 'Immigration') {
  fireEvent.click(screen.getByRole('combobox', { name: /Civic issue/ }));
  fireEvent.click(await screen.findByRole('option', { name: title }));
}


it('shows the video link field as soon as the composer opens', () => {
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} /></MemoryRouter>);

  expect(screen.getByRole('textbox', { name: /Video link/ })).toBeTruthy();
  expect(screen.getByRole('dialog').parentElement?.className).toContain('modern-theme-page');
});

it('enables Publish as soon as the required civic issue is selected', async () => {
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} /></MemoryRouter>);
  fireEvent.click(screen.getByRole('button', { name: 'Text' }));
  fireEvent.change(screen.getByRole('textbox', { name: /Commentary/ }), { target: { value: 'A sourced community update.' } });
  expect(screen.getByRole('button', { name: 'Publish' }).hasAttribute('disabled')).toBe(true);
  await selectIssue();
  expect(screen.queryByRole('checkbox', { name: /I confirm this post belongs/ })).toBeNull();
  expect(screen.getByRole('button', { name: 'Publish' }).hasAttribute('disabled')).toBe(false);
});

it('searches the topic list without opening the native mobile select menu', async () => {
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} /></MemoryRouter>);
  fireEvent.click(screen.getByRole('combobox', { name: /Civic issue/ }));
  const search = await screen.findByRole('searchbox', { name: 'Search civic issues' });
  fireEvent.change(search, { target: { value: 'hemp' } });
  expect(screen.queryByRole('option', { name: 'Immigration' })).toBeNull();
  fireEvent.click(screen.getByRole('option', { name: 'Hemp & Cannabis' }));
  expect(screen.getByRole('combobox', { name: /Civic issue/ }).textContent).toContain('Hemp & Cannabis');
  expect(screen.queryByRole('searchbox', { name: 'Search civic issues' })).toBeNull();
});

it('offers to create a missing agenda directly from the topic search', async () => {
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} /></MemoryRouter>);
  fireEvent.click(screen.getByRole('combobox', { name: /Civic issue/ }));
  const search = await screen.findByRole('searchbox', { name: 'Search civic issues' });
  fireEvent.change(search, { target: { value: 'Quality of Life' } });
  fireEvent.click(screen.getByRole('button', { name: 'Create "Quality of Life" as a new agenda' }));

  expect(screen.getByRole('combobox', { name: /Civic issue/ }).textContent).toContain('Proposed agenda: Quality of Life');
  expect(screen.getByRole('textbox', { name: /Proposed agenda name/ })).toHaveProperty('value', 'Quality of Life');
  expect(screen.queryByRole('textbox', { name: /Why this deserves/ })).toBeNull();
  expect(screen.getByText('A public Proposed Agenda page will be created immediately from this post.')).toBeTruthy();
});


it('identifies a published video so the feed can open it directly', async () => {
  const onPublished = vi.fn();
  vi.mocked(createDiscussion).mockResolvedValueOnce({ id: 687, moderation_status: 'published', message: 'Posted' });
  render(<MemoryRouter><PostComposerModal open initialAction="video" onClose={vi.fn()} onPublished={onPublished} /></MemoryRouter>);
  fireEvent.change(screen.getByRole('textbox', { name: /Video link/ }), { target: { value: 'https://www.youtube.com/watch?v=gbIKDIUkFZ4' } });
  await selectIssue();
  fireEvent.click(screen.getByRole('button', { name: 'Publish' }));
  await waitFor(() => expect(onPublished).toHaveBeenCalledWith(687, 'video', undefined));
});

it('preserves topic search and selection across feed updates while sharing an X link', async () => {
  const composer = () => <MemoryRouter><PostComposerModal open onClose={vi.fn()} /></MemoryRouter>;
  const { rerender } = render(composer());
  const url = 'https://x.com/repthomasmassie/status/2132381611014402437?a=WOKPHOsAIM8lBewreSM&s=46';
  fireEvent.change(screen.getByRole('textbox', { name: /Video link/ }), { target: { value: url } });
  fireEvent.click(screen.getByRole('combobox'));
  await screen.findByRole('option', { name: 'Immigration' });
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'imm' } });
  rerender(composer());
  expect(screen.getByRole('searchbox')).toHaveProperty('value', 'imm');
  fireEvent.click(screen.getByRole('option', { name: 'Immigration' }));
  rerender(composer());
  expect(screen.getByRole('combobox').textContent).toContain('Immigration');
  vi.mocked(createDiscussion).mockResolvedValueOnce({ id: 689, moderation_status: 'published', message: 'Posted' });
  fireEvent.click(screen.getByRole('button', { name: 'Publish' }));
  await waitFor(() => expect(createDiscussion).toHaveBeenCalledWith({ body: '', issue_slug: 'immigration', link_url: url }));
});

it('retries loading topics without clearing the draft', async () => {
  vi.mocked(fetchIssueAgenda).mockRejectedValueOnce(new Error('offline'));
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} /></MemoryRouter>);
  const input = screen.getByRole('textbox', { name: /Video link/ });
  fireEvent.change(input, { target: { value: 'https://x.com/example/status/123456' } });
  fireEvent.click(screen.getByRole('combobox'));
  fireEvent.click(await screen.findByRole('button', { name: 'Retry' }));
  fireEvent.click(await screen.findByRole('option', { name: 'Immigration' }));
  expect(input).toHaveProperty('value', 'https://x.com/example/status/123456');
});

it.each([
  'https://www.reddit.com/r/redscarepod/s/3oYoCewi8H',
  'https://x.com/zerohedge/status/2131099243796410433?a=i1mmm6-oTA16RN-h51c&s=46',
])('publishes %s as a civic post without a video', async (url) => {
  const onPublished = vi.fn();
  vi.mocked(createDiscussion).mockResolvedValueOnce({ id: 688, moderation_status: 'published', message: 'Posted' });
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} onPublished={onPublished} /></MemoryRouter>);

  fireEvent.change(screen.getByRole('textbox', { name: /Video link, X post or Reddit post/ }), { target: { value: url } });
  await selectIssue();
  fireEvent.click(screen.getByRole('button', { name: 'Publish' }));
  await waitFor(() => expect(createDiscussion).toHaveBeenCalledWith({ body: '', issue_slug: 'immigration', link_url: url }));
  expect(onPublished).toHaveBeenCalledWith(688, 'post', undefined);
});

it('uses the server classification for a TikTok short link that resolves to a photo post', async () => {
  const onPublished = vi.fn();
  vi.mocked(createDiscussion).mockResolvedValueOnce({ id: 778, moderation_status: 'published', message: 'Posted', content_kind: 'post' });
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} onPublished={onPublished} /></MemoryRouter>);
  const url = 'https://www.tiktok.com/t/ZPFRAeKku/';
  fireEvent.change(screen.getByRole('textbox', { name: /Video link, X post or Reddit post/ }), { target: { value: url } });
  await selectIssue();
  fireEvent.click(screen.getByRole('button', { name: 'Publish' }));

  await waitFor(() => expect(createDiscussion).toHaveBeenCalledWith({ body: '', issue_slug: 'immigration', video_url: url }));
  expect(onPublished).toHaveBeenCalledWith(778, 'post', undefined);
});


it('offers a temporary uncategorized agenda for genuinely new civic topics', async () => {
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} /></MemoryRouter>);
  fireEvent.click(screen.getByRole('button', { name: 'Text' }));
  fireEvent.change(screen.getByRole('textbox', { name: /Commentary/ }), { target: { value: 'This introduces a new civic agenda.' } });
  await selectIssue('New / Uncategorized');
  expect(screen.getByText(/introduces a civic agenda that is not listed yet/)).toBeTruthy();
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

it('orders video-link topic selection before optional commentary', () => {
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} /></MemoryRouter>);
  const videoInput = screen.getByRole('textbox', { name: /Video link/ });
  const topic = screen.getByRole('combobox', { name: /Civic issue/ });
  const commentary = screen.getByRole('textbox', { name: /Commentary/ });
  expect(videoInput.compareDocumentPosition(topic) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(topic.compareDocumentPosition(commentary) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  const topicSection = topic.parentElement;
  expect(topicSection?.querySelector('legend')).toBeNull();
  expect(topicSection?.textContent).toContain('Civic issue (Required)');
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
  await selectIssue('New / Uncategorized');
  fireEvent.click(screen.getByRole('checkbox', { name: /create a proposed agenda/ }));
  fireEvent.change(screen.getByRole('textbox', { name: /Proposed agenda name/ }), { target: { value: 'AI in Schools' } });
  fireEvent.click(screen.getByRole('button', { name: 'Publish & propose agenda' }));

  await waitFor(() => expect(createAgendaProposal).toHaveBeenCalledWith({
    title: 'AI in Schools',
    summary: 'Community agenda topic: AI in Schools.',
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
  expect(screen.queryByRole('textbox', { name: /Why this should be on the agenda/ })).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Submit agenda' }));

  await waitFor(() => expect(createDiscussion).toHaveBeenCalledWith({
    body: 'Community agenda topic: Public Transit Access.',
    issue_slug: 'uncategorized',
  }));
  expect(createAgendaProposal).toHaveBeenCalledWith({
    title: 'Public Transit Access',
    summary: 'Community agenda topic: Public Transit Access.',
    source_post_id: 903,
  });
  expect(onPublished).toHaveBeenCalledWith(903, 'post', 'public-transit-access');
});



it('blocks a known link, links to its post, and allows a replacement', async () => {
  vi.mocked(checkDiscussionLink).mockResolvedValueOnce({ duplicate: true, post_id: 42 });
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} /></MemoryRouter>);
  await selectIssue();
  const input = screen.getByRole('textbox', { name: /Video link/ });
  fireEvent.change(input, { target: { value: 'https://youtu.be/maODCSHgPww' } });
  expect((await screen.findByRole('link', { name: 'View original post' })).getAttribute('href')).toBe('/?post=42');
  expect(screen.getByRole('button', { name: 'Publish' }).hasAttribute('disabled')).toBe(true);
  fireEvent.change(input, { target: { value: 'https://youtu.be/ssTeslcxXbY' } });
  expect(screen.queryByRole('alert')).toBeNull();
  expect(screen.getByRole('button', { name: 'Publish' }).hasAttribute('disabled')).toBe(false);
});

it('handles another publisher winning after the preview', async () => {
  vi.mocked(createDiscussion).mockRejectedValueOnce({ duplicateLink: { duplicate: true, post_id: 91 } });
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} /></MemoryRouter>);
  await selectIssue();
  fireEvent.change(screen.getByRole('textbox', { name: /Video link/ }), { target: { value: 'https://youtu.be/maODCSHgPww' } });
  fireEvent.click(screen.getByRole('button', { name: 'Publish' }));
  expect((await screen.findByRole('link', { name: 'View original post' })).getAttribute('href')).toBe('/?post=91');
});

it('offers an editable AI description without replacing a manual note', async () => {
  vi.mocked(suggestDiscussionIssue).mockResolvedValue({ description: 'The post compares ticket prices.' } as Awaited<ReturnType<typeof suggestDiscussionIssue>>);
  render(<MemoryRouter><PostComposerModal open onClose={vi.fn()} /></MemoryRouter>);
  const input = screen.getByRole('textbox', { name: /Video link/ });
  fireEvent.change(input, { target: { value: 'https://www.tiktok.com/@example/photo/7725494023103810837' } });
  const note = await screen.findByDisplayValue('The post compares ticket prices.', {}, { timeout: 2500 });
  fireEvent.change(note, { target: { value: 'I visited in 1999.' } });
  fireEvent.change(input, { target: { value: 'https://www.tiktok.com/@example/photo/7725494023103810838' } });
  expect(screen.getByDisplayValue('I visited in 1999.')).toBeTruthy();
});
