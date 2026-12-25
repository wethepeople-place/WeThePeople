import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { test } from 'node:test';

const stubs = new Map([
  ['dayjs', 'export default () => ({ add: () => ({ unix: () => 100 }), unix: () => 0 });'],
  ['@gitroom/helpers/auth/auth.service', 'export const AuthService = { fixedDecryption: (value) => value };'],
  ['@gitroom/nestjs-libraries/dtos/posts/providers-settings/politicsgram.dto', 'export class PoliticsGramDto {}'],
  ['@gitroom/nestjs-libraries/integrations/social.abstract', `
    export class SocialAbstract {}
    export class BadBody extends Error {
      constructor(identifier, json, body, message) {
        super(message);
        this.details = [{ identifier, json, body }];
      }
    }
  `],
  ['@gitroom/nestjs-libraries/services/make.secure.id', 'export const makeSecureId = () => "test-state";'],
  ['@gitroom/nestjs-libraries/dtos/webhooks/ssrf.safe.dispatcher', 'export const ssrfSafeDispatcher = { fixture: true };'],
]);
const hooks = registerHooks({
  resolve(specifier, context, nextResolve) {
    const code = stubs.get(specifier);
    return code
      ? { url: `data:text/javascript,${encodeURIComponent(code)}`, shortCircuit: true }
      : nextResolve(specifier, context);
  },
});
const { PoliticsGramProvider } = await import('../politicsgram.provider.ts');
hooks.deregister();

const connection = {
  apiUrl: 'https://api.example.test',
  apiKey: 'synthetic-creator-secret',
  postUrlTemplate: 'https://web.example.test/posts/{upload_id}',
};
const integration = { customInstanceDetails: JSON.stringify(connection) };
const signedUrl = 'https://media.example.test/video.mp4?token=synthetic-media-secret';
const post = {
  id: 'post-test-42',
  message: 'A test caption',
  settings: { issueSlug: 'economy', rightsConfirmed: true },
  media: [{ type: 'video', path: signedUrl }],
};
const provider = new PoliticsGramProvider();
const importPost = () => provider.postPending('creator', '', [post], integration);

function checkRedaction(error, pattern) {
  assert.match(error.message, pattern);
  const exposed = [error.stack, JSON.stringify(error)].join('\n');
  for (const sensitive of [connection.apiKey, signedUrl, 'synthetic-media-secret', post.message]) {
    assert.ok(!exposed.includes(sensitive));
  }
  assert.equal(error.cause, undefined);
  return true;
}

test('sends one JSON import to the configured origin and returns only workflow identifiers', async (t) => {
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, 'https://api.example.test/v1/creator/videos/imports');
    assert.equal(options.redirect, 'manual');
    assert.equal(options.dispatcher.fixture, true);
    assert.ok(options.signal instanceof AbortSignal);
    assert.equal(options.headers['X-WTP-API-KEY'], connection.apiKey);
    assert.deepEqual(JSON.parse(options.body), {
      client_upload_id: 'postiz:post-test-42',
      media_url: signedUrl,
      caption: post.message,
      issue_slug: 'economy',
      rights_confirmed: true,
      scheduled_for: null,
    });
    return Response.json({ id: 'upload-42' }, { status: 201 });
  });
  const [result] = await importPost();
  assert.deepEqual(result.pendingData, {
    uploadId: 'upload-42',
    postDbId: 'post-test-42',
    submitted: false,
  });
});

test('rejects redirects without following Location or leaking request details', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async () =>
    new Response(signedUrl, { status: 307, headers: { Location: signedUrl } })
  );
  await assert.rejects(importPost, (error) => checkRedaction(error, /redirected/));
  assert.equal(fetch.mock.callCount(), 1);
});

test('maps denied access, validation, conflicts, rate limits, and outages to redacted failures', async (t) => {
  let status;
  t.mock.method(globalThis, 'fetch', async () =>
    Response.json({ detail: `${signedUrl} ${connection.apiKey} ${post.message}` }, { status })
  );
  for (const [code, pattern, errorType] of [
    [401, /access was denied/, 'BadBody'],
    [403, /access was denied/, 'BadBody'],
    [422, /HTTP 422/, 'BadBody'],
    [409, /conflicts/, 'BadBody'],
    [429, /temporarily unavailable/, 'Error'],
    [503, /temporarily unavailable/, 'Error'],
  ]) {
    status = code;
    await assert.rejects(importPost, (error) => {
      assert.equal(error.constructor.name, errorType);
      return checkRedaction(error, pattern);
    });
  }
});

test('redacts network exceptions and invalid JSON responses', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => {
    throw new Error(signedUrl, { cause: new Error(connection.apiKey) });
  });
  await assert.rejects(importPost, (error) => checkRedaction(error, /could not be reached/));
  fetch.mock.mockImplementation(async () => new Response(signedUrl));
  await assert.rejects(importPost, (error) => checkRedaction(error, /invalid response/));
});

test('rejects URL credentials in stored settings without attempting a request', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => {
    throw new Error('unexpected request');
  });
  for (const settings of [
    { apiUrl: 'https://user:synthetic-creator-secret@api.example.test' },
    { postUrlTemplate: 'https://user:synthetic-creator-secret@web.example.test/posts/{upload_id}' },
  ]) {
    const invalid = { customInstanceDetails: JSON.stringify({ ...connection, ...settings }) };
    await assert.rejects(
      provider.postPending('creator', '', [post], invalid),
      (error) => checkRedaction(error, /Reconnect/)
    );
  }
  assert.equal(fetch.mock.callCount(), 0);
});

test('rechecks upload state before retrying a submit whose response was lost', async (t) => {
  let publication = 'draft';
  const submitPaths = [];
  t.mock.method(globalThis, 'fetch', async (url, request) => {
    if (request.method === 'GET') {
      return Response.json({ id: 'upload-42', publication_status: publication });
    }
    submitPaths.push(url);
    publication = 'pending_review';
    throw new Error(signedUrl);
  });
  const pendingData = { uploadId: 'upload-42', postDbId: 'post-test-42', submitted: false };
  await assert.rejects(
    provider.finalizePost('', pendingData, integration),
    (error) => checkRedaction(error, /could not be reached/)
  );
  assert.deepEqual(await provider.finalizePost('', pendingData, integration), {
    status: 'pending',
    pendingData: { ...pendingData, submitted: true },
  });
  assert.deepEqual(submitPaths, ['https://api.example.test/v1/creator/videos/uploads/upload-42/submit']);
});
