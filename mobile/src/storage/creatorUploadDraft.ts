import AsyncStorage from '@react-native-async-storage/async-storage';
import { Directory, File, Paths } from 'expo-file-system';

const DRAFT_SCHEMA_VERSION = 1;
const DRAFT_MAX_AGE_MS = 30 * 24 * 60 * 60 * 1000;
const DRAFT_DIRECTORY = new Directory(Paths.document, 'creator-video-drafts');
const draftOperations = new Map<number, Promise<unknown>>();

export type CreatorUploadDraft = {
  schema_version: 1;
  client_upload_id: string;
  upload_id: string | null;
  upload_url: string | null;
  upload_expires_at: string | null;
  file_uri: string;
  file_name: string;
  size_bytes: number;
  mime_type: 'video/mp4' | 'video/quicktime';
  caption: string;
  issue_slug: string;
  rights_confirmed: boolean;
  progress: number;
  stage: string;
  updated_at: string;
};

function storageKey(userId: number): string {
  return `@politicsgram_creator_upload_draft:${userId}`;
}

function validDraft(value: unknown): value is CreatorUploadDraft {
  if (!value || typeof value !== 'object') return false;
  const draft = value as Partial<CreatorUploadDraft>;
  return draft.schema_version === DRAFT_SCHEMA_VERSION
    && typeof draft.client_upload_id === 'string'
    && (draft.upload_id === null || typeof draft.upload_id === 'string')
    && (draft.upload_url === null || (typeof draft.upload_url === 'string' && draft.upload_url.startsWith('https://')))
    && (draft.upload_expires_at === null || typeof draft.upload_expires_at === 'string')
    && typeof draft.file_uri === 'string'
    && draft.file_uri.startsWith('file://')
    && typeof draft.file_name === 'string'
    && typeof draft.size_bytes === 'number'
    && draft.size_bytes > 0
    && (draft.mime_type === 'video/mp4' || draft.mime_type === 'video/quicktime')
    && typeof draft.caption === 'string'
    && typeof draft.issue_slug === 'string'
    && typeof draft.rights_confirmed === 'boolean'
    && typeof draft.progress === 'number'
    && typeof draft.stage === 'string'
    && typeof draft.updated_at === 'string';
}

function inDraftOrder<T>(userId: number, operation: () => Promise<T>): Promise<T> {
  const previous = draftOperations.get(userId) || Promise.resolve();
  const pending = previous.catch(() => undefined).then(operation);
  draftOperations.set(userId, pending);
  const forget = () => {
    if (draftOperations.get(userId) === pending) draftOperations.delete(userId);
  };
  void pending.then(forget, forget);
  return pending;
}

export function loadCreatorUploadDraft(userId: number): Promise<CreatorUploadDraft | null> {
  return inDraftOrder(userId, () => readDraft(userId));
}

async function readDraft(userId: number): Promise<CreatorUploadDraft | null> {
  const raw = await AsyncStorage.getItem(storageKey(userId));
  if (!raw) return null;
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!validDraft(parsed)) {
      await AsyncStorage.removeItem(storageKey(userId));
      return null;
    }
    const updatedAt = Date.parse(parsed.updated_at);
    if (!Number.isFinite(updatedAt) || Date.now() - updatedAt > DRAFT_MAX_AGE_MS) {
      await deleteCreatorUploadDraftFile(parsed.file_uri);
      await AsyncStorage.removeItem(storageKey(userId));
      return null;
    }
    return parsed;
  } catch {
    await AsyncStorage.removeItem(storageKey(userId));
    return null;
  }
}

export async function saveCreatorUploadDraft(
  userId: number,
  draft: Omit<CreatorUploadDraft, 'schema_version' | 'updated_at'>,
): Promise<void> {
  const payload: CreatorUploadDraft = {
    ...draft,
    schema_version: DRAFT_SCHEMA_VERSION,
    progress: Math.max(0, Math.min(100, Math.round(draft.progress))),
    updated_at: new Date().toISOString(),
  };
  await inDraftOrder(userId, () => AsyncStorage.setItem(storageKey(userId), JSON.stringify(payload)));
}

export function clearCreatorUploadDraft(userId: number): Promise<void> {
  return inDraftOrder(userId, () => AsyncStorage.removeItem(storageKey(userId)));
}

export async function persistCreatorUploadDraftFile(
  source: File,
  clientUploadId: string,
  mimeType: CreatorUploadDraft['mime_type'],
): Promise<File> {
  DRAFT_DIRECTORY.create({ idempotent: true, intermediates: true });
  const extension = mimeType === 'video/quicktime' ? 'mov' : 'mp4';
  const destination = new File(DRAFT_DIRECTORY, `${clientUploadId}.${extension}`);
  if (destination.exists) destination.delete();
  await source.copy(destination);
  return destination;
}

export async function deleteCreatorUploadDraftFile(fileUri: string): Promise<void> {
  if (!fileUri.startsWith(DRAFT_DIRECTORY.uri)) return;
  const file = new File(fileUri);
  if (file.exists) await file.delete();
}
