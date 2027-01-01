const fs = require('node:fs/promises');
const path = require('node:path');

const API_ORIGIN = 'https://api.politicsgram.com';
const lookupPaths = new Map([
  ['issue', '/issues/'],
  ['person', '/people/'],
  ['community-video', '/videos/'],
]);

function escapeHtml(text) {
  return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
}

function videoPreview(html, video, slug, freshShare) {
  const caption = typeof video.caption === 'string' ? video.caption.trim().replace(/\s+/g, ' ') : '';
  const description = escapeHtml(Array.from(caption).slice(0, 300).join('') || 'Watch this community video on PoliticsGram.');
  const headline = caption.split(/\s+#/)[0].split(/(?<=[.!?])\s/)[0];
  const shortTitle = Array.from(headline).length > 110
    ? Array.from(headline).slice(0, 109).join('').replace(/\s+\S*$/, '') + '…'
    : headline;
  const title = escapeHtml((shortTitle || 'Community video') + ' | PoliticsGram');
  const url = 'https://politicsgram.com/watch/' + slug + (freshShare ? '?share=2' : '');
  const fields = new Map([
    ['description', description], ['og:description', description], ['twitter:description', description],
    ['og:title', title], ['twitter:title', title],
  ]);
  const poster = '/videos/community/' + slug.slice('community-'.length) + '/poster';
  if (video.delivery?.poster_url === poster) {
    fields.set('og:image', API_ORIGIN + poster);
    fields.set('twitter:image', API_ORIGIN + poster);
    fields.set('og:image:width', '640');
    fields.set('og:image:height', '360');
  }
  return html.replace(/<title>.*?<\/title>/, () => '<title>' + title + '</title>\n    <meta property="og:url" content="' + url + '" />')
    .replace(/(<meta (?:property|name)="([^"]+)" content=")[^"]*"/g,
      (tag, prefix, key) => fields.has(key) ? prefix + fields.get(key) + '"' : tag);
}

module.exports = async function pageStatus(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  res.setHeader('X-Robots-Tag', 'noindex, nofollow');
  if (req.method !== 'GET' && req.method !== 'HEAD') {
    res.statusCode = 405;
    res.setHeader('Allow', 'GET, HEAD');
    return res.end();
  }

  const { kind, slug } = req.query;
  const lookup = lookupPaths.get(kind);
  let status = 404;
  let video;

  const validSlug = kind === 'community-video' ? /^community-[1-9][0-9]{0,18}$/ : /^[a-z0-9_-]{1,100}$/i;
  if (lookup && typeof slug === 'string' && validSlug.test(slug)) {
    try {
      const result = await fetch(API_ORIGIN + lookup + encodeURIComponent(slug), {
        redirect: 'error',
        signal: AbortSignal.timeout(2500),
      });
      status = result.status === 404 ? 404 : 200;
      if (result.ok && kind === 'community-video' && req.method === 'GET') {
        video = await result.json();
      } else {
        await result.body?.cancel().catch(() => {});
      }
    } catch {
      // Let the app retry. An unavailable API does not establish that a record is missing.
      status = 200;
    }
  }

  res.statusCode = status;
  res.setHeader('Content-Type', 'text/html; charset=utf-8');
  if (req.method === 'HEAD') return res.end();
  const filename = status === 404 ? '404.html' : 'spa.html';
  const html = await fs.readFile(path.join(process.cwd(), filename), 'utf8');
  res.end(video && video.video_id === slug ? videoPreview(html, video, slug, req.query.share === '2') : html);
};
