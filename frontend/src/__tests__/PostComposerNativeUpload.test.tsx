import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';

import { completeCreatorVideoUpload, createCreatorVideoUpload } from '../api/creatorVideos';
import PostComposerModal from '../components/PostComposerModal';

vi.hoisted(() => { vi.stubEnv('VITE_ENABLE_CREATOR_VIDEO_UPLOADS', 'true'); });
vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: true }) }));
vi.mock('../api/issues', () => ({
  fetchIssueAgenda: vi.fn().mockResolvedValue({ items: [{ slug: 'housing', title: 'Housing' }] }),
}));
vi.mock('../api/creatorVideos', () => ({
  createCreatorVideoUpload: vi.fn().mockResolvedValue({ id: 'upload-fixture' }),
  completeCreatorVideoUpload: vi.fn(),
  newClientUploadId: () => crypto.randomUUID(),
}));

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
