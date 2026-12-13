import { beforeEach, describe, expect, it, vi } from 'vitest';

import { storedTusUploadUrl, uploadVideoWithTus } from '../../api/creatorVideos';

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

describe('creator video resumable uploads', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    sessionStorage.clear();
  });

  it('sends chunks directly to the TUS capability and clears it after completion', async () => {
    const file = new File([new Uint8Array(6_000_000)], 'clip.mp4', { type: 'video/mp4' });
    const progress: number[] = [];
    mockFetch
      .mockResolvedValueOnce({ ok: true, headers: new Headers({ 'Upload-Offset': '5242880' }) })
      .mockResolvedValueOnce({ ok: true, headers: new Headers({ 'Upload-Offset': '6000000' }) });

    await uploadVideoWithTus('upload-123', 'https://upload.videodelivery.net/tus/video-123', file, (value) => progress.push(value));

    expect(mockFetch).toHaveBeenCalledTimes(2);
    expect(mockFetch.mock.calls[0][1]).toMatchObject({
      method: 'PATCH',
      headers: {
        'Tus-Resumable': '1.0.0',
        'Upload-Offset': '0',
        'Content-Type': 'application/offset+octet-stream',
      },
    });
    expect(progress).toEqual([87, 100]);
    expect(storedTusUploadUrl('upload-123')).toBeNull();
  });

  it('resumes at the provider offset within the same browser tab', async () => {
    const uploadUrl = 'https://upload.videodelivery.net/tus/video-456';
    const file = new File([new Uint8Array(100)], 'clip.mp4', { type: 'video/mp4' });
    sessionStorage.setItem('politicsgram_tus_upload-456', uploadUrl);
    mockFetch
      .mockResolvedValueOnce({ ok: true, headers: new Headers({ 'Upload-Offset': '40' }) })
      .mockResolvedValueOnce({ ok: true, headers: new Headers({ 'Upload-Offset': '100' }) });

    await uploadVideoWithTus('upload-456', uploadUrl, file, vi.fn());

    expect(mockFetch.mock.calls[0][1]).toMatchObject({ method: 'HEAD' });
    expect(mockFetch.mock.calls[1][1]).toMatchObject({
      method: 'PATCH',
      headers: expect.objectContaining({ 'Upload-Offset': '40' }),
    });
    expect((mockFetch.mock.calls[1][1]?.body as Blob).size).toBe(60);
  });

  it('keeps the short-lived capability when a transfer is interrupted', async () => {
    const uploadUrl = 'https://upload.videodelivery.net/tus/video-789';
    const file = new File([new Uint8Array(100)], 'clip.mp4', { type: 'video/mp4' });
    mockFetch.mockResolvedValueOnce({ ok: false });

    await expect(uploadVideoWithTus('upload-789', uploadUrl, file, vi.fn())).rejects.toThrow(/interrupted/);
    expect(storedTusUploadUrl('upload-789')).toBe(uploadUrl);
  });
});

