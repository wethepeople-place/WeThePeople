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
}): Promise<CreatorVideoUpload> {
  try {
    return await apiClient.fetchJSON('/creator/videos/uploads', { method: 'POST', body: data });
  } catch (error) {
    throw usefulApiError(error);
  }
}

export async function refreshCreatorVideoUpload(uploadId: string): Promise<CreatorVideoUpload> {
  try {
    return await apiClient.fetchJSON(`/creator/videos/uploads/${encodeURIComponent(uploadId)}/refresh`, { method: 'POST' });
  } catch (error) {
    throw usefulApiError(error);
  }
}

export async function submitCreatorVideoUpload(uploadId: string): Promise<void> {
  try {
    await apiClient.fetchJSON(`/creator/videos/uploads/${encodeURIComponent(uploadId)}/submit`, { method: 'POST' });
  } catch (error) {
    throw usefulApiError(error);
  }
}

const TRUSTED_PROVIDER_UPLOAD_HOSTS = new Set([
  'upload.cloudflarestream.com',
  'upload.videodelivery.net',
]);

function assertProviderUploadUrl(uploadUrl: string): void {
  const parsed = new URL(uploadUrl);
  if (
    parsed.protocol !== 'https:'
    || !TRUSTED_PROVIDER_UPLOAD_HOSTS.has(parsed.hostname.toLowerCase())
  ) {
    throw new Error('The video service returned an unsafe upload destination.');
  }
}

async function currentOffset(uploadUrl: string): Promise<number> {
  const response = await expoFetch(uploadUrl, { method: 'HEAD', headers: { 'Tus-Resumable': TUS_VERSION } });
  if (!response.ok) throw new Error('The interrupted upload session expired. Select the video again.');
  const offset = Number(response.headers.get('Upload-Offset') || '0');
  if (!Number.isSafeInteger(offset) || offset < 0) throw new Error('The video service returned an invalid resume position.');
  return offset;
}

export async function uploadVideoWithTus(
  uploadUrl: string,
  file: File,
  onProgress: (percent: number) => void,
): Promise<void> {
  assertProviderUploadUrl(uploadUrl);
  let offset = await currentOffset(uploadUrl);
  if (offset > file.size) throw new Error('The video service returned an invalid resume position.');
  onProgress(Math.round((offset / file.size) * 100));

  while (offset < file.size) {
    const end = Math.min(file.size, offset + TUS_CHUNK_BYTES);
    const response = await expoFetch(uploadUrl, {
      method: 'PATCH',
      headers: {
        'Tus-Resumable': TUS_VERSION,
        'Upload-Offset': String(offset),
        'Content-Type': 'application/offset+octet-stream',
      },
      body: file.slice(offset, end, 'application/offset+octet-stream'),
    });
    if (!response.ok) throw new Error('Video upload paused. Tap retry to continue from the last completed chunk.');
    const nextOffset = Number(response.headers.get('Upload-Offset'));
    if (!Number.isSafeInteger(nextOffset) || nextOffset <= offset || nextOffset > file.size) {
      throw new Error('The video service returned an invalid progress position.');
    }
    offset = nextOffset;
    onProgress(Math.round((offset / file.size) * 100));
  }
}

const wait = (milliseconds: number) => new Promise((resolve) => setTimeout(resolve, milliseconds));

export async function waitForCreatorVideoProcessing(
  uploadId: string,
  onProgress: (status: CreatorVideoUpload) => void,
): Promise<CreatorVideoUpload> {
  for (let attempt = 0; attempt < 100; attempt += 1) {
    const status = await refreshCreatorVideoUpload(uploadId);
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

