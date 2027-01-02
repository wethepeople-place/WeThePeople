import { getAccessToken } from './browserSession';
import { getApiBaseUrl } from './client';

const BASE = getApiBaseUrl();
const TUS_VERSION = '1.0.0';
const TUS_CHUNK_BYTES = 5_242_880;

export type CreatorVideoUpload = {
  id: string;
  client_upload_id: string;
  upload_status: 'authorizing' | 'authorized' | 'uploading' | 'processing' | 'ready' | 'failed' | 'cancelled' | 'deleted';
  publication_status: 'draft' | 'pending_review' | 'scheduled' | 'published' | 'rejected' | 'cancelled';
  moderation_status: 'pending' | 'reviewing' | 'approved' | 'rejected';
  processing_progress: number;
  failure_code: string | null;
  caption: string;
  issue_slug: string;
  proposed_agenda_title: string | null;
  proposed_agenda_summary: string | null;
  mime_type: string;
  size_bytes: number;
  ingest_method: 'direct_upload' | 'remote_import';
  source_host: string | null;
  scheduled_for: string | null;
  duration_seconds: number | null;
  width: number | null;
  height: number | null;
  upload_expires_at: string | null;
  ready_at: string | null;
  upload_url: string | null;
  upload_protocol: 'tus' | null;
  resume_required: boolean;
};

export type CreatorVideoReviewItem = {
  id: string;
  creator_user_id: number;
  creator_display_name: string;
  caption: string;
  issue_slug: string;
  duration_seconds: number | null;
  width: number | null;
  height: number | null;
  size_bytes: number;
  ingest_method: 'direct_upload' | 'remote_import';
  submitted_at: string;
};

function apiUrl(path: string) {
  const origin = typeof window !== 'undefined' ? window.location.origin : 'http://localhost';
  return new URL(`${BASE}${path}`, origin).toString();
}

async function apiRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getAccessToken();
  const response = await fetch(apiUrl(path), {
    credentials: 'include',
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({ detail: response.statusText }));
    throw new Error(payload.detail || response.statusText);
  }
  return response.json() as Promise<T>;
}

export function createCreatorVideoUpload(data: {
  client_upload_id: string;
  size_bytes: number;
  mime_type: 'video/mp4' | 'video/quicktime';
  caption: string;
  issue_slug: string;
  proposed_agenda_title?: string;
  proposed_agenda_summary?: string;
  rights_confirmed: boolean;
  scheduled_for?: string;
}) {
  return apiRequest<CreatorVideoUpload>('/creator/videos/uploads', {
    method: 'POST',
    body: JSON.stringify(data),
  });
}

export function listCreatorVideoUploads(signal?: AbortSignal) {
  return apiRequest<{ items: CreatorVideoUpload[] }>('/creator/videos/uploads', { signal });
}

export function refreshCreatorVideoUpload(uploadId: string, signal?: AbortSignal) {
  return apiRequest<CreatorVideoUpload>(`/creator/videos/uploads/${encodeURIComponent(uploadId)}/refresh`, { method: 'POST', signal });
}

export function submitCreatorVideoUpload(uploadId: string, signal?: AbortSignal) {
  return apiRequest<{ id: string; publication_status: 'pending_review'; moderation_status: 'pending'; message: string }>(
    `/creator/videos/uploads/${encodeURIComponent(uploadId)}/submit`,
    { method: 'POST', signal },
  );
}

export function fetchCreatorVideoReviewQueue() {
  return apiRequest<{ items: CreatorVideoReviewItem[] }>('/creator/videos/admin/review-queue');
}

export function fetchCreatorVideoReviewPlayback(uploadId: string) {
  return apiRequest<{ iframe_url: string; expires_at: string }>(
    `/creator/videos/admin/uploads/${encodeURIComponent(uploadId)}/playback`,
  );
}

export function autoReviewCreatorVideo(uploadId: string) {
  return apiRequest<{ id: string; moderation_status: 'pending' | 'reviewing'; message: string }>(
    `/creator/videos/admin/uploads/${encodeURIComponent(uploadId)}/auto-review`,
    { method: 'POST' },
  );
}

export function moderateCreatorVideo(uploadId: string, decision: 'approved' | 'rejected', reason: string) {
  return apiRequest<{ id: string; moderation_status: string; publication_status: string; discussion_post_id: number | null }>(
    `/creator/videos/admin/uploads/${encodeURIComponent(uploadId)}/moderate`,
    { method: 'POST', body: JSON.stringify({ decision, reason }) },
  );
}

function resumeKey(uploadId: string) {
  return `politicsgram_tus_${uploadId}`;
}

export function storedTusUploadUrl(uploadId: string) {
  return sessionStorage.getItem(resumeKey(uploadId));
}

async function startingOffset(uploadUrl: string) {
  const response = await fetch(uploadUrl, { method: 'HEAD', headers: { 'Tus-Resumable': TUS_VERSION } });
  if (!response.ok) throw new Error('The interrupted upload could not be resumed. Start a new upload.');
  const header = response.headers.get('Upload-Offset');
  const value = header && /^\d+$/.test(header) ? Number(header) : NaN;
  if (!Number.isSafeInteger(value)) throw new Error('The upload service returned an invalid resume position.');
  return value;
}

export async function uploadVideoWithTus(
  uploadId: string,
  uploadUrl: string,
  file: File,
  onProgress: (percent: number) => void,
) {
  let offset = 0;
  const prior = sessionStorage.getItem(resumeKey(uploadId));
  if (prior === uploadUrl) offset = await startingOffset(uploadUrl);
  if (offset > file.size) throw new Error('The upload service returned an invalid resume position.');
  // The TUS URL is a short-lived bearer capability. Keep it only in this tab
  // so a browser restart does not leave a reusable upload credential behind.
  sessionStorage.setItem(resumeKey(uploadId), uploadUrl);
  try {
    while (offset < file.size) {
      const chunk = file.slice(offset, Math.min(file.size, offset + TUS_CHUNK_BYTES));
      const response = await fetch(uploadUrl, {
        method: 'PATCH',
        headers: {
          'Tus-Resumable': TUS_VERSION,
          'Upload-Offset': String(offset),
          'Content-Type': 'application/offset+octet-stream',
        },
        body: chunk,
      });
      if (!response.ok) throw new Error('Video upload was interrupted. Try again to resume it.');
      const nextOffset = Number(response.headers.get('Upload-Offset'));
      if (!Number.isSafeInteger(nextOffset) || nextOffset <= offset || nextOffset > file.size) {
        throw new Error('The upload service returned an invalid progress position.');
      }
      offset = nextOffset;
      onProgress(Math.round((offset / file.size) * 100));
    }
  } finally {
    if (offset >= file.size) sessionStorage.removeItem(resumeKey(uploadId));
  }
}

function wait(milliseconds: number) {
  return new Promise((resolve) => window.setTimeout(resolve, milliseconds));
}

export async function waitForCreatorVideoProcessing(
  uploadId: string,
  onProgress: (status: CreatorVideoUpload) => void,
  attempts = 100,
) {
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    const status = await refreshCreatorVideoUpload(uploadId);
    onProgress(status);
    assertUploadCanContinue(status);
    if (status.upload_status === 'ready' || alreadySubmitted(status)) return status;
    if (attempt + 1 < attempts) await wait(3_000);
  }
  throw new Error('Video processing is taking longer than expected. It remains saved in your uploads.');
}

function alreadySubmitted(upload: CreatorVideoUpload) {
  return ['pending_review', 'scheduled', 'published'].includes(upload.publication_status);
}

function assertUploadCanContinue(upload: CreatorVideoUpload) {
  if (upload.publication_status === 'rejected') throw new Error('This video was rejected in moderation.');
  if (upload.publication_status === 'cancelled' || ['cancelled', 'deleted'].includes(upload.upload_status)) {
    throw new Error('This video upload was cancelled. Choose a video to start a new upload.');
  }
  if (upload.upload_status === 'failed') {
    throw new Error('PoliticsGram could not process this video. Choose a video to start a new upload.');
  }
}

type CreatorUploadStage = 'uploading' | 'processing' | 'submitting';

export async function prepareCreatorVideoUpload(
  authorization: CreatorVideoUpload,
  file: File,
  onStage: (stage: CreatorUploadStage) => void,
  onProgress: (percent: number) => void,
) {
  let upload = authorization;
  assertUploadCanContinue(upload);
  if (alreadySubmitted(upload) || ['processing', 'ready'].includes(upload.upload_status)) {
    sessionStorage.removeItem(resumeKey(upload.id));
  }
  if (alreadySubmitted(upload)) return upload;

  if (upload.upload_status !== 'processing' && upload.upload_status !== 'ready') {
    const uploadUrl = upload.upload_url || storedTusUploadUrl(upload.id);
    if (uploadUrl) {
      onStage('uploading');
      await uploadVideoWithTus(upload.id, uploadUrl, file, onProgress);
    } else {
      // The final PATCH may have reached Cloudflare before the previous
      // attempt lost its connection or discarded the transfer capability.
      onStage('processing');
      upload = await refreshCreatorVideoUpload(upload.id);
      assertUploadCanContinue(upload);
      if (alreadySubmitted(upload)) return upload;
      if (upload.upload_status !== 'processing' && upload.upload_status !== 'ready') {
        throw new Error('The resumable upload session expired. Choose the video again to start a new upload.');
      }
    }
  }

  if (upload.upload_status !== 'ready') {
    onStage('processing');
    upload = await waitForCreatorVideoProcessing(upload.id, (status) => onProgress(status.processing_progress));
  }
  return upload;
}

export async function completeCreatorVideoUpload(
  authorization: CreatorVideoUpload,
  file: File,
  onStage: (stage: CreatorUploadStage) => void,
  onProgress: (percent: number) => void,
) {
  const upload = await prepareCreatorVideoUpload(authorization, file, onStage, onProgress);
  if (alreadySubmitted(upload)) return;
  onStage('submitting');
  await submitCreatorVideoUpload(upload.id);
}

export function newClientUploadId() {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID();
  return `upload-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}
