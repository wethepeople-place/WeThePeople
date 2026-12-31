import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { test } from 'node:test';

const stubs = new Map([
  ['expo/fetch', 'export const fetch = (...args) => globalThis.fetch(...args);'],
  ['expo-file-system', 'export const File = globalThis.File;'],
  ['./client', `
    export class ApiError extends Error {}
    export const apiClient = { fetchJSON: (...args) => globalThis.mobileApiFixture(...args) };
  `],
]);
const hook = registerHooks({
  resolve(specifier, context, nextResolve) {
    const stub = stubs.get(specifier);
    return stub
      ? { url: `data:text/javascript,${encodeURIComponent(stub)}`, shortCircuit: true }
      : nextResolve(specifier, context);
  },
});
const { uploadVideoWithTus, waitForCreatorVideoProcessing } = await import('../src/api/creatorVideos.ts');
hook.deregister();

const capability = 'https://upload.videodelivery.net/tus/mock-asset';

test('cancelling an in-flight TUS chunk prevents further video writes', async (t) => {
  const abort = new AbortController();
  const file = new File([new Uint8Array(5_242_881)], 'mock.mp4', { type: 'video/mp4' });
  const progress = [];
  const fetch = t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, capability);
    assert.equal(options.signal, abort.signal);
    if (options.method === 'HEAD') {
      return new Response(null, { headers: { 'Upload-Offset': '0' } });
    }
    assert.equal(options.method, 'PATCH');
    assert.equal(options.body.size, 5_242_880);
    abort.abort();
    return new Response(null, { headers: { 'Upload-Offset': '5242880' } });
  });
  await assert.rejects(uploadVideoWithTus(capability, file, (p) => progress.push(p), abort.signal), /paused/);
  assert.equal(fetch.mock.callCount(), 2);
  assert.deepEqual(progress, [0]);
});

test('an already aborted upload performs no provider requests', async (t) => {
  const abort = new AbortController();
  abort.abort();
  const fetch = t.mock.method(globalThis, 'fetch', () => { throw new Error('unexpected fetch'); });
  await assert.rejects(
    uploadVideoWithTus(capability, new File(['video'], 'mock.mp4'), () => {}, abort.signal),
    /paused/
  );
  assert.equal(fetch.mock.callCount(), 0);
});

test('a processing response received after cancellation cannot cause another poll', async (t) => {
  const abort = new AbortController();
  let requests = 0;
  globalThis.mobileApiFixture = async (path, options) => {
    requests++;
    assert.match(path, /\/uploads\/mock-asset\/refresh$/);
    assert.equal(options.signal, abort.signal);
    abort.abort();
    return { upload_status: 'processing' };
  };
  t.after(() => { delete globalThis.mobileApiFixture; });
  const onProgress = t.mock.fn();
  await assert.rejects(waitForCreatorVideoProcessing('mock-asset', onProgress, abort.signal), /paused/);
  assert.equal(requests, 1);
  assert.equal(onProgress.mock.callCount(), 0);
});

test('a missing TUS offset is rejected before writing video bytes', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => new Response(null));
  await assert.rejects(
    uploadVideoWithTus(capability, new File(['video'], 'mock.mp4'), () => {}),
    /invalid resume position/
  );
  assert.equal(fetch.mock.callCount(), 1);
});
