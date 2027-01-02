import { beforeEach, describe, expect, it, vi } from 'vitest';

import { completeCreatorVideoUpload, prepareCreatorVideoUpload, storedTusUploadUrl, uploadVideoWithTus, type CreatorVideoUpload } from '../../api/creatorVideos';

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


describe('creator video lifecycle recovery', () => {
  const file = new File([new Uint8Array(100)], 'clip.mp4', { type: 'video/mp4' });
  const upload = (fields: Partial<CreatorVideoUpload> = {}): CreatorVideoUpload => ({
    id: 'upload-recovery',
    upload_status: 'uploading',
    publication_status: 'draft',
    upload_url: null,
    processing_progress: 0,
    ...fields,
  } as CreatorVideoUpload);
  const response = (data: unknown) => ({ ok: true, json: async () => data });
  const pathsCalled = () => mockFetch.mock.calls.map(([url]) => new URL(String(url)).pathname);

  beforeEach(() => {
    sessionStorage.clear();
    mockFetch.mockReset();
  });

  it('checks Cloudflare processing through the API when transfer finished before the retry', async () => {
    mockFetch
      .mockResolvedValueOnce(response(upload({ upload_status: 'ready' })))
      .mockResolvedValueOnce(response({ publication_status: 'pending_review' }));
    const onStage = vi.fn();

    await completeCreatorVideoUpload(upload(), file, onStage, vi.fn());

    expect(pathsCalled()).toEqual([
      expect.stringMatching(/\/creator\/videos\/uploads\/upload-recovery\/refresh$/),
      expect.stringMatching(/\/creator\/videos\/uploads\/upload-recovery\/submit$/),
    ]);
    expect(onStage.mock.calls.flat()).toEqual(['processing', 'submitting']);
  });

  it('sends video bytes only to the direct capability before polling and submitting', async () => {
    const url = 'https://upload.videodelivery.net/tus/video-recovery';
    mockFetch
      .mockResolvedValueOnce({ ok: true, headers: new Headers({ 'Upload-Offset': '100' }) })
      .mockResolvedValueOnce(response(upload({ upload_status: 'ready' })))
      .mockResolvedValueOnce(response({ publication_status: 'pending_review' }));

    await completeCreatorVideoUpload(upload({ upload_url: url }), file, vi.fn(), vi.fn());

    expect(mockFetch.mock.calls[0][0]).toBe(url);
    expect(mockFetch.mock.calls[0][1]).toMatchObject({ method: 'PATCH', body: expect.any(Blob) });
    expect(mockFetch.mock.calls.slice(1).every(([, init]) => init.method === 'POST' && init.body === undefined)).toBe(true);
  });

  it('polls an already processing upload without sending the video again', async () => {
    mockFetch
      .mockResolvedValueOnce(response(upload({ upload_status: 'ready', processing_progress: 100 })))
      .mockResolvedValueOnce(response({ publication_status: 'pending_review' }));
    const onProgress = vi.fn();

    await completeCreatorVideoUpload(upload({ upload_status: 'processing' }), file, vi.fn(), onProgress);

    expect(pathsCalled()).toHaveLength(2);
    expect(mockFetch.mock.calls.every(([, init]) => init.method === 'POST' && init.body === undefined)).toBe(true);
    expect(onProgress).toHaveBeenCalledWith(100);
  });

  it('completes a private draft without submitting or resending video bytes', async () => {
    const ready = upload({ upload_status: 'ready' });
    mockFetch.mockResolvedValueOnce(response(ready));
    const saved = await prepareCreatorVideoUpload(upload({ upload_status: 'processing' }), file, vi.fn(), vi.fn());
    expect(saved.publication_status).toBe('draft');
    expect(pathsCalled()).toEqual([expect.stringMatching(/\/refresh$/)]);
  });

  it('submits an already ready draft without refreshing or uploading', async () => {
    mockFetch.mockResolvedValueOnce(response({ publication_status: 'pending_review' }));
    await completeCreatorVideoUpload(upload({ upload_status: 'ready' }), file, vi.fn(), vi.fn());
    expect(pathsCalled()).toEqual([expect.stringMatching(/\/submit$/)]);
  });

  it.each(['pending_review', 'scheduled', 'published'] as const)(
    'recognizes a lost submit response when the upload is already %s',
    async (publication_status) => {
      await completeCreatorVideoUpload(upload({ upload_status: 'ready', publication_status }), file, vi.fn(), vi.fn());
      expect(mockFetch).not.toHaveBeenCalled();
    },
  );

  it('reports a cancelled upload without sending another request', async () => {
    await expect(completeCreatorVideoUpload(upload({ upload_status: 'cancelled' }), file, vi.fn(), vi.fn()))
      .rejects.toThrow(/cancelled/);
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it('asks for a fresh upload if the transfer is incomplete and the capability is missing', async () => {
    mockFetch.mockResolvedValueOnce(response(upload()));
    await expect(completeCreatorVideoUpload(upload(), file, vi.fn(), vi.fn()))
      .rejects.toThrow(/session expired/);
    expect(pathsCalled()).toEqual([expect.stringMatching(/\/refresh$/)]);
  });

  it.each([undefined, '101'])('rejects a missing or out-of-bounds TUS offset (%s)', async (offset) => {
    const url = 'https://upload.videodelivery.net/tus/video-invalid-offset';
    sessionStorage.setItem('politicsgram_tus_upload-recovery', url);
    mockFetch.mockResolvedValueOnce({
      ok: true,
      headers: new Headers(offset === undefined ? {} : { 'Upload-Offset': offset }),
    });
    await expect(uploadVideoWithTus('upload-recovery', url, file, vi.fn())).rejects.toThrow(/resume position/);
    expect(mockFetch).toHaveBeenCalledWith(url, expect.objectContaining({ method: 'HEAD' }));
    expect(mockFetch).toHaveBeenCalledTimes(1);
  });
});
