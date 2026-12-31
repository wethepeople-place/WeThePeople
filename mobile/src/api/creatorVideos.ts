import { fetch as expoFetch } from 'expo/fetch';
import { File } from 'expo-file-system';

import { apiClient, ApiError } from './client';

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
  issue_slug: string;
  upload_expires_at: string | null;
  upload_url: string | null;
  upload_protocol: 'tus' | null;
};

export type CreatorIssue = { slug: string; title: string };

function usefulApiError(error: unknown): Error {
  if (!(error instanceof ApiError) || !error.body) return error instanceof Error ? error : new Error('Video service is unavailable.');
  try {
    const detail = JSON.parse(error.body)?.detail;
    if (typeof detail === 'string' && detail) return new Error(detail);
  } catch {
    // Keep the structured API error when the response is not JSON.
  }
  return error;
}

export async function fetchCreatorIssues(): Promise<CreatorIssue[]> {
  const response = await apiClient.fetchJSON<{
    items?: CreatorIssue[];
    additional_items?: CreatorIssue[];
    posting_topics?: CreatorIssue[];
  }>('/issues');
  const values = [...(response.items || []), ...(response.additional_items || []), ...(response.posting_topics || [])];
  return values.filter((topic, index) => values.findIndex((other) => other.slug === topic.slug) === index);
}

export async function createCreatorVideoUpload(data: {
  client_upload_id: string;
  size_bytes: number;
  mime_type: 'video/mp4' | 'video/quicktime';
  caption: string;
  issue_slug: string;
  rights_confirmed: boolean;
}, signal?: AbortSignal): Promise<CreatorVideoUpload> {
  try {
    return await apiClient.fetchJSON('/creator/videos/uploads', { method: 'POST', body: data, signal });
  } catch (error) {
    throw usefulApiError(error);
  }
}

export async function refreshCreatorVideoUpload(uploadId: string, signal?: AbortSignal): Promise<CreatorVideoUpload> {
  try {
    return await apiClient.fetchJSON(`/creator/videos/uploads/${encodeURIComponent(uploadId)}/refresh`, { method: 'POST', signal });
  } catch (error) {
    throw usefulApiError(error);
  }
}

export async function submitCreatorVideoUpload(uploadId: string, signal?: AbortSignal): Promise<void> {
  try {
    await apiClient.fetchJSON(`/creator/videos/uploads/${encodeURIComponent(uploadId)}/submit`, { method: 'POST', signal });
  } catch (error) {
    throw usefulApiError(error);
  }
}

function assertProviderUploadUrl(uploadUrl: string): void {
  const parsed = new URL(uploadUrl);
  if (parsed.protocol !== 'https:' || parsed.hostname !== 'upload.videodelivery.net') {
    throw new Error('The video service returned an unsafe upload destination.');
  }
}

async function currentOffset(uploadUrl: string, signal?: AbortSignal): Promise<number> {
  const response = await expoFetch(uploadUrl, { method: 'HEAD', headers: { 'Tus-Resumable': TUS_VERSION }, signal });
  if (!response.ok) throw new Error('The interrupted upload session expired. Select the video again.');
  const header = response.headers.get('Upload-Offset');
  const offset = header && /^\d+$/.test(header) ? Number(header) : NaN;
  if (!Number.isSafeInteger(offset)) throw new Error('The video service returned an invalid resume position.');
  return offset;
}

export async function uploadVideoWithTus(
  uploadUrl: string,
  file: File,
  onProgress: (percent: number) => void,
  signal?: AbortSignal,
): Promise<void> {
  assertProviderUploadUrl(uploadUrl);
  requireActiveUpload(signal);
  let offset = await currentOffset(uploadUrl, signal);
  requireActiveUpload(signal);
  if (offset > file.size) throw new Error('The video service returned an invalid resume position.');
  onProgress(Math.round((offset / file.size) * 100));

  while (offset < file.size) {
    requireActiveUpload(signal);
    const end = Math.min(file.size, offset + TUS_CHUNK_BYTES);
    const response = await expoFetch(uploadUrl, {
      method: 'PATCH',
      signal,
      headers: {
        'Tus-Resumable': TUS_VERSION,
        'Upload-Offset': String(offset),
        'Content-Type': 'application/offset+octet-stream',
      },
      body: file.slice(offset, end, 'application/offset+octet-stream'),
    });
    requireActiveUpload(signal);
    if (!response.ok) throw new Error('Video upload paused. Tap retry to continue from the last completed chunk.');
    const nextOffset = Number(response.headers.get('Upload-Offset'));
    if (!Number.isSafeInteger(nextOffset) || nextOffset <= offset || nextOffset > file.size) {
      throw new Error('The video service returned an invalid progress position.');
    }
    offset = nextOffset;
    onProgress(Math.round((offset / file.size) * 100));
  }
}

function requireActiveUpload(signal?: AbortSignal): void {
  if (signal?.aborted) throw new Error('Upload paused. Reopen the saved draft to continue.');
}

const wait = (milliseconds: number) => new Promise((resolve) => setTimeout(resolve, milliseconds));

export async function waitForCreatorVideoProcessing(
  uploadId: string,
  onProgress: (status: CreatorVideoUpload) => void,
  signal?: AbortSignal,
): Promise<CreatorVideoUpload> {
  for (let attempt = 0; attempt < 100; attempt += 1) {
    requireActiveUpload(signal);
    const status = await refreshCreatorVideoUpload(uploadId, signal);
    requireActiveUpload(signal);
    onProgress(status);
    if (status.upload_status === 'ready') return status;
    if (status.upload_status === 'failed') throw new Error('PoliticsGram could not process this video.');
    await wait(3_000);
  }
  throw new Error('Processing is taking longer than expected. The upload remains saved for review.');
}

export function newClientUploadId(): string {
  const randomUuid = globalThis.crypto && 'randomUUID' in globalThis.crypto
    ? globalThis.crypto.randomUUID()
    : null;
  return randomUuid || `mobile-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

