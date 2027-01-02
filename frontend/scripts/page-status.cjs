const { readFile } = require('node:fs/promises');
const path = require('node:path');

const API_ORIGIN = 'https://api.politicsgram.com';
const lookupPaths = new Map([
  ['issue', '/issues/'],
  ['person', '/people/'],
  ['community-video', '/videos/'],
  ['community-post', '/discussions/'],
]);

function excerpt(value, limit) {
  const chars = Array.from(String(value || '').trim().replace(/\s+/g, ' '));
  return chars.length > limit ? chars.slice(0, limit - 1).join('') + '…' : chars.join('');
}

function communityHtml(html, slug, item) {
  const video = slug.startsWith('community-');
  const id = video ? slug.slice(10) : slug;
  const origin = 'https://politicsgram.com';
  const url = origin + (video ? '/watch/' : '/discuss/') + slug;
  const image = origin + '/share/community/' + id + '/image.jpg';
  const author = excerpt(video ? item.creator_label : item.author?.display_name, 60) || 'Community member';
  const body = video ? item.caption : item.body;
  const title = excerpt(body, 95) || author + ' on PoliticsGram';
  const description = excerpt(author + ' on PoliticsGram' + (body?.length > 95 ? ' · ' + body : ''), 240);
  const escape = value => value.replaceAll('&', '&amp;').replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;').replaceAll('"', '&quot;');
  const values = { title, description, image };
  return html.replace(/<title>.*?<\/title>/, () => '<title>' + escape(title) + '</title>' +
    '<link rel="canonical" href="' + url + '"><meta property="og:url" content="' + url + '">')
    .replace(/(<meta (?:name|property)="(?:og:|twitter:)?(title|description|image)" content=")[^"]*"/g,
      (_, prefix, key) => prefix + escape(values[key]) + '"');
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

  let community;
  const validSlug = kind === 'community-video' ? /^community-[1-9][0-9]{0,18}$/
    : kind === 'community-post' ? /^[1-9][0-9]{0,18}$/ : /^[a-z0-9_-]{1,100}$/i;
  if (lookup && typeof slug === 'string' && validSlug.test(slug)) {
    try {
      const query = kind === 'community-post' ? '?reply_limit=1' : '';
      const result = await fetch(API_ORIGIN + lookup + encodeURIComponent(slug) + query, {
        redirect: 'error',
        signal: AbortSignal.timeout(2500),
      });
      status = result.status === 404 ? 404 : 200;
      if (result.ok && kind.startsWith('community-') && req.method === 'GET') {
        const item = await result.json();
        if (kind === 'community-video' ? item.video_id === slug && item.content_origin === 'community'
          : String(item.id) === slug && item.moderation_status === 'published') community = item;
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
  const html = await readFile(path.join(process.cwd(), filename), 'utf8');
  res.end(community ? communityHtml(html, slug, community) : html);
};
