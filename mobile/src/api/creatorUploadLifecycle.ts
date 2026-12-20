import { apiClient, ApiError } from './client';

export async function cancelCreatorVideoUpload(uploadId: string): Promise<void> {
  try {
    await apiClient.fetchJSON(
      `/creator/videos/uploads/${encodeURIComponent(uploadId)}`,
      { method: 'DELETE' },
    );
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return;
    throw error instanceof Error ? error : new Error('The saved upload could not be cancelled.');
  }
}
