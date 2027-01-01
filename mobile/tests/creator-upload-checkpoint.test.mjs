import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { test } from 'node:test';

const stubs = new Map([
  ['@react-native-async-storage/async-storage', 'export default globalThis.checkpointStorageFixture;'],
  ['expo-file-system', `
    export class Directory { constructor() { this.uri = 'file:///creator-video-drafts/'; } }
    export class File {}
    export const Paths = { document: 'file:///' };
  `],
]);
const memory = new Map();
let delayNextWrite;
let failNextWrite = false;
globalThis.checkpointStorageFixture = {
  async getItem(key) { return memory.get(key) ?? null; },
  async setItem(key, value) {
    if (delayNextWrite) {
      const delay = delayNextWrite;
      delayNextWrite = undefined;
      await delay;
    }
    if (failNextWrite) {
      failNextWrite = false;
      throw new Error('storage full');
    }
    memory.set(key, value);
  },
  async removeItem(key) { memory.delete(key); },
};
const hook = registerHooks({
  resolve(specifier, context, nextResolve) {
    const code = stubs.get(specifier);
    return code ? { url: `data:text/javascript,${encodeURIComponent(code)}`, shortCircuit: true }
      : nextResolve(specifier, context);
  },
});
const {
  loadCreatorUploadDraft, saveCreatorUploadDraft, clearCreatorUploadDraft,
} = await import('../src/storage/creatorUploadDraft.ts');
hook.deregister();
delete globalThis.checkpointStorageFixture;

function example(overrides = {}) {
  return {
    client_upload_id: 'saved-upload-001',
    upload_id: null, upload_url: null, upload_expires_at: null,
    file_uri: 'file:///creator-video-drafts/example.mp4',
    file_name: 'example.mp4', size_bytes: 100,
    mime_type: 'video/mp4', caption: '', issue_slug: 'housing',
    rights_confirmed: true, progress: 0, stage: '', ...overrides,
  };
}

test('a delayed autosave cannot overwrite the following transfer checkpoint', async () => {
  const delay = Promise.withResolvers();
  delayNextWrite = delay.promise;
  const autosave = saveCreatorUploadDraft(1, example());
  const checkpoint = saveCreatorUploadDraft(1, example({ upload_id: 'upload-a' }));
  const reopened = loadCreatorUploadDraft(1);

  delay.resolve();
  await Promise.all([autosave, checkpoint]);
  assert.equal((await reopened).upload_id, 'upload-a');
});

test('discard stays ordered behind writes and does not clear another account', async () => {
  const delay = Promise.withResolvers();
  delayNextWrite = delay.promise;
  const save = saveCreatorUploadDraft(2, example({ upload_id: 'upload-b' }));
  const discard = clearCreatorUploadDraft(2);
  await saveCreatorUploadDraft(3, example({ upload_id: 'upload-c' }));
  assert.equal((await loadCreatorUploadDraft(3)).upload_id, 'upload-c');

  delay.resolve();
  await Promise.all([save, discard]);
  assert.equal(await loadCreatorUploadDraft(2), null);
});

test('a failed write rejects and a later retry can still save the draft', async () => {
  failNextWrite = true;
  await assert.rejects(saveCreatorUploadDraft(4, example()), /storage full/);
  assert.equal(await loadCreatorUploadDraft(4), null);
  await saveCreatorUploadDraft(4, example({ upload_id: 'upload-d' }));
  assert.equal((await loadCreatorUploadDraft(4)).upload_id, 'upload-d');
});
