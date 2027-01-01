const test = require('node:test');
const assert = require('node:assert/strict');
const handler = require('./page-status.cjs');
const fs = require('node:fs/promises');

async function render(t, response, query = {}) {
  t.mock.method(global, 'fetch', async () => response);
  const template = await fs.readFile(require.resolve('../index.html'), 'utf8');
  t.mock.method(fs, 'readFile', async file => file.endsWith('404.html') ? 'missing' : template);
  const res = { setHeader() {}, end(html) { this.html = html; } };
  await handler({ method: 'GET', query: { kind: 'community-video', slug: 'community-1411', ...query } }, res);
  return res;
}

test('community watch links serve the matching poster and escape caption markup', async t => {
  const res = await render(t, Response.json({
    video_id: 'community-1411', caption: 'Trade & "tariffs" <script> $&',
    delivery: { poster_url: '/videos/community/1411/poster' },
  }));
  assert.equal(res.statusCode, 200);
  assert.match(res.html, /og:title" content="Trade &amp; &quot;tariffs&quot; &lt;script&gt; \$&amp;/);
  assert.match(res.html, /og:url" content="https:\/\/politicsgram.com\/watch\/community-1411"/);
  for (const key of ['og:image', 'twitter:image']) {
    assert.ok(res.html.includes(key + '" content="https://api.politicsgram.com/videos/community/1411/poster"'));
  }
  assert.match(res.html, /og:image:width" content="640"/);
});

test('fresh share links reject unrelated poster URLs', async t => {
  const res = await render(t, Response.json({
    video_id: 'community-1411', delivery: { poster_url: 'https://unrelated.invalid/' },
  }), { share: '2' });
  assert.match(res.html, /community-1411\?share=2"/);
  assert.doesNotMatch(res.html, /unrelated/);
});

test('missing videos still return the missing page', async t => {
  const res = await render(t, new Response(null, { status: 404 }));
  assert.equal(res.statusCode, 404);
  assert.equal(res.html, 'missing');
});
