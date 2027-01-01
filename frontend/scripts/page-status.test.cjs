const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');
const pageStatus = require('./page-status.cjs');

test('community links render public metadata in the feed shell', async t => {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'page-status-'));
  t.after(() => fs.rm(dir, { recursive: true, force: true }));
  const shell = (await fs.readFile(path.join(__dirname, '../index.html'), 'utf8'))
    .replace(/<link rel="canonical"[^>]*>|<meta property="og:url"[^>]*>/g, '');
  await fs.writeFile(path.join(dir, 'spa.html'), shell);
  await fs.writeFile(path.join(dir, '404.html'), 'missing');
  t.mock.method(process, 'cwd', () => dir);
  const fetch = t.mock.method(global, 'fetch');
  async function render(kind, slug, item, status = 200) {
    fetch.mock.mockImplementation(() => Promise.resolve(Response.json(item, { status })));
    const res = { setHeader() {}, end(html) { this.html = html; } };
    await pageStatus({ method: 'GET', query: { kind, slug } }, res);
    return res;
  }
  const video = await render('community-video', 'community-1477', {
    video_id: 'community-1477', content_origin: 'community', creator_label: 'ilusha42',
    caption: 'Facebook video about Quality of Life',
  });
  assert.equal(video.statusCode, 200);
  assert.ok(video.html.includes('property="og:url" content="https://politicsgram.com/watch/community-1477"'));
  assert.ok(video.html.includes('property="og:title" content="Facebook video about Quality of Life"'));
  assert.ok(video.html.includes('name="twitter:description" content="ilusha42 on PoliticsGram"'));
  assert.equal(video.html.split('https://politicsgram.com/share/community/1477/image.jpg').length, 3);
  const post = await render('community-post', '8', {
    id: 8, moderation_status: 'published', author: { display_name: 'A & B' }, body: '"><script>$&',
  });
  assert.ok(post.html.includes('href="https://politicsgram.com/discuss/8"'));
  assert.ok(post.html.includes('content="&quot;&gt;&lt;script&gt;$&amp;"'));
  assert.ok(post.html.includes('A &amp; B on PoliticsGram'));
  assert.equal((await render('community-post', '8', { id: 8, moderation_status: 'pending', body: 'secret' })).html, shell);
  assert.equal((await render('community-video', 'community-1477', {}, 404)).statusCode, 404);
  assert.equal((await render('community-post', '8', {}, 503)).html, shell);
});
