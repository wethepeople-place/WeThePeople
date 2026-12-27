import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';

const { createCreatorVideoUpload, completeCreatorVideoUpload } = vi.hoisted(() => ({
  createCreatorVideoUpload: vi.fn(),
  completeCreatorVideoUpload: vi.fn(),
}));

vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: true }) }));
vi.mock('../api/issues', () => ({ fetchIssueAgenda: vi.fn().mockResolvedValue({
  items: [{ slug: 'immigration', title: 'Immigration' }],
  posting_topics: [{ slug: 'uncategorized', title: 'New / Uncategorized' }],
}) }));
vi.mock('../api/civic', () => ({
  createAgendaProposal: vi.fn(),
  createDiscussion: vi.fn(),
  createImageDiscussion: vi.fn(),
}));
vi.mock('../api/creatorVideos', () => ({
  createCreatorVideoUpload,
  newClientUploadId: () => 'quality-of-life-client-upload',
  completeCreatorVideoUpload,
}));

it('carries a new agenda through a native video upload and moderation handoff', async () => {
  vi.stubEnv('VITE_ENABLE_CREATOR_VIDEO_UPLOADS', 'true');
  Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: vi.fn(() => 'blob:preview') });
  Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: vi.fn() });
  createCreatorVideoUpload.mockResolvedValue({ id: 'upload-1', upload_url: 'https://upload.example.test/tus/1' });
  completeCreatorVideoUpload.mockResolvedValue(undefined);
  const { default: PostComposerModal } = await import('../components/PostComposerModal');

  render(<MemoryRouter><PostComposerModal open initialAction="video" onClose={vi.fn()} /></MemoryRouter>);
  const file = new File(['video'], 'quality-of-life.mp4', { type: 'video/mp4' });
  fireEvent.change(screen.getByLabelText('Video file'), { target: { files: [file] } });
  fireEvent.click(screen.getByRole('checkbox', { name: /I created this video/ }));

  fireEvent.click(screen.getByRole('combobox', { name: /Civic issue/ }));
  fireEvent.change(await screen.findByRole('searchbox'), { target: { value: 'Quality of Life' } });
  fireEvent.click(screen.getByRole('button', { name: 'Create "Quality of Life" as a new agenda' }));
  expect(screen.queryByRole('textbox', { name: /Why this deserves/ })).toBeNull();
  const submit = screen.getByRole('button', { name: 'Upload & propose agenda' });
  await waitFor(() => expect(submit.hasAttribute('disabled')).toBe(false));
  fireEvent.submit(submit.closest('form')!);

  await waitFor(() => expect(createCreatorVideoUpload).toHaveBeenCalledWith(expect.objectContaining({
    issue_slug: 'uncategorized',
    proposed_agenda_title: 'Quality of Life',
    proposed_agenda_summary: 'Community agenda topic: Quality of Life.',
    rights_confirmed: true,
  })));
  await screen.findByRole('heading', { name: 'Video submitted' });
  expect(completeCreatorVideoUpload).toHaveBeenCalledWith(
    expect.objectContaining({ id: 'upload-1' }), file, expect.any(Function), expect.any(Function),
  );
  expect(screen.getByRole('dialog').textContent).toContain('Quality of Life');
  expect(screen.getByRole('dialog').textContent).toContain('will be created as a public proposed agenda');
});

