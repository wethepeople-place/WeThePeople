import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

import { completeCreatorVideoUpload, createCreatorVideoUpload, listCreatorVideoUploads, prepareCreatorVideoUpload, refreshCreatorVideoUpload, submitCreatorVideoUpload, type CreatorVideoUpload } from '../api/creatorVideos';
import PostComposerModal from '../components/PostComposerModal';

vi.hoisted(() => { vi.stubEnv('VITE_ENABLE_CREATOR_VIDEO_UPLOADS', 'true'); });
vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: true }) }));
vi.mock('../api/issues', () => ({
  fetchIssueAgenda: vi.fn().mockResolvedValue({ items: [{ slug: 'housing', title: 'Housing' }] }),
}));
vi.mock('../api/creatorVideos', () => ({
  createCreatorVideoUpload: vi.fn().mockResolvedValue({ id: 'upload-fixture' }),
  completeCreatorVideoUpload: vi.fn(),
  listCreatorVideoUploads: vi.fn(),
  prepareCreatorVideoUpload: vi.fn(),
  refreshCreatorVideoUpload: vi.fn(),
  submitCreatorVideoUpload: vi.fn(),
  newClientUploadId: () => crypto.randomUUID(),
}));

beforeEach(() => vi.clearAllMocks());

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

it('can restart an expired upload by selecting the same file and confirming rights again', async () => {
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL() { return 'blob:video-fixture'; }
    static revokeObjectURL() {}
  });
  vi.mocked(completeCreatorVideoUpload)
    .mockRejectedValueOnce(new Error('The resumable upload session expired.'))
    .mockResolvedValueOnce(undefined);

  render(<MemoryRouter><PostComposerModal open initialAction="video" onClose={vi.fn()} /></MemoryRouter>);
  const input = screen.getByLabelText('Video file');
  const file = new File(['video bytes'], 'clip.mp4', { type: 'video/mp4' });
  fireEvent.change(input, { target: { files: [file] } });
  expect(screen.getByText('clip.mp4')).toBeTruthy();
  fireEvent.click(screen.getByRole('combobox', { name: /Civic issue/ }));
  fireEvent.click(await screen.findByRole('option', { name: 'Housing' }));

  const rights = screen.getByRole('checkbox', { name: /I created this video/ });
  const submit = screen.getByRole<HTMLButtonElement>('button', { name: 'Upload & submit' });
  fireEvent.click(rights);
  fireEvent.click(submit);
  expect(await screen.findByText(/resumable upload session expired/)).toBeTruthy();

  fireEvent.change(input, { target: { files: [file] } });
  expect(submit.disabled).toBe(true);
  fireEvent.click(rights);
  fireEvent.click(submit);
  await waitFor(() => expect(screen.getByText('Video submitted')).toBeTruthy());

  const ids = vi.mocked(createCreatorVideoUpload).mock.calls.map(([data]) => data.client_upload_id);
  expect(ids).toHaveLength(2);
  expect(ids[1]).not.toBe(ids[0]);
});


it('saves privately without submitting, then opens and submits saved drafts without a file', async () => {
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL() { return 'blob:draft-fixture'; }
    static revokeObjectURL() {}
  });
  const ready = {
    id: 'upload-fixture',
    publication_status: 'draft',
    upload_status: 'ready',
    caption: 'Saved civic update',
  } as CreatorVideoUpload;
  vi.mocked(prepareCreatorVideoUpload).mockResolvedValueOnce(ready);
  vi.mocked(listCreatorVideoUploads).mockResolvedValueOnce({ items: [
    { ...ready, upload_status: 'processing', processing_progress: 60 },
    { ...ready, id: 'outside-view', publication_status: 'pending_review', caption: 'Already in review' },
  ] });
  vi.mocked(refreshCreatorVideoUpload).mockResolvedValueOnce(ready);
  vi.mocked(submitCreatorVideoUpload).mockResolvedValueOnce({
    id: ready.id, publication_status: 'pending_review', moderation_status: 'pending', message: 'Pending review',
  });

  const composer = <MemoryRouter><PostComposerModal open initialAction="video" onClose={vi.fn()} /></MemoryRouter>;
  const first = render(composer);
  const file = new File(['video bytes'], 'saved.mp4', { type: 'video/mp4' });
  fireEvent.change(screen.getByLabelText('Video file'), { target: { files: [file] } });
  fireEvent.click(screen.getByRole('combobox', { name: /Civic issue/ }));
  fireEvent.click(await screen.findByRole('option', { name: 'Housing' }));
  fireEvent.click(screen.getByRole('checkbox', { name: /I created this video/ }));
  fireEvent.click(screen.getByRole('button', { name: 'Save private draft' }));
  await screen.findByText('Private draft saved');
  expect(prepareCreatorVideoUpload).toHaveBeenCalledOnce();
  expect(completeCreatorVideoUpload).not.toHaveBeenCalled();
  expect(submitCreatorVideoUpload).not.toHaveBeenCalled();
  first.unmount();

  render(composer);
  fireEvent.click(screen.getByRole('button', { name: 'Video drafts' }));
  expect(await screen.findByText('Saved civic update')).toBeTruthy();
  expect(screen.queryByText('Already in review')).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Check processing' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Submit for review' }));
  expect(await screen.findByText('Video submitted for review.')).toBeTruthy();
  expect(submitCreatorVideoUpload).toHaveBeenCalledWith(ready.id, expect.any(AbortSignal));
  expect(createCreatorVideoUpload).toHaveBeenCalledOnce();
});
