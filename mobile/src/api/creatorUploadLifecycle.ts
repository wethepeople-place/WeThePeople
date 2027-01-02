import { ApiError, apiClient, DEFAULT_FETCH_TIMEOUT_MS } from './client';

export async function cancelCreatorVideoUpload(uploadId: string, signal?: AbortSignal): Promise<void> {
  const controller = new AbortController();
  const abort = () => controller.abort();
  if (signal?.aborted) abort();
  else signal?.addEventListener('abort', abort, { once: true });
  const timeout = setTimeout(() => controller.abort(), DEFAULT_FETCH_TIMEOUT_MS);
  try {
    const token = apiClient.getAuthToken();
    const response = await fetch(
      `${apiClient.base}/creator/videos/uploads/${encodeURIComponent(uploadId)}`,
      {
        method: 'DELETE',
        headers: {
          Accept: 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        signal: controller.signal,
      },
    );
    if (response.status === 404 || response.status === 204) return;
    if (!response.ok) {
      const body = await response.text().catch(() => '');
      throw new ApiError(response.status, `HTTP ${response.status}`, body.slice(0, 500));
    }
  } catch (error: any) {
    if (error?.name === 'AbortError') {
      throw new ApiError(0, 'Cancelling the saved upload timed out.');
    }
    throw error instanceof Error ? error : new Error('The saved upload could not be cancelled.');
  } finally {
    clearTimeout(timeout);
    signal?.removeEventListener('abort', abort);
  }
}
