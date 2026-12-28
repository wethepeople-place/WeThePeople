const { readFile } = require('node:fs/promises');
const path = require('node:path');

const API_ORIGIN = 'https://api.politicsgram.com';
const lookupPaths = new Map([
  ['issue', '/issues/'],
  ['person', '/people/'],
  ['community-video', '/videos/'],
]);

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

  const validSlug = kind === 'community-video' ? /^community-[1-9][0-9]{0,18}$/ : /^[a-z0-9_-]{1,100}$/i;
  if (lookup && typeof slug === 'string' && validSlug.test(slug)) {
    try {
      const result = await fetch(API_ORIGIN + lookup + encodeURIComponent(slug), {
        redirect: 'error',
        signal: AbortSignal.timeout(2500),
      });
      status = result.status === 404 ? 404 : 200;
      await result.body?.cancel().catch(() => {});
    } catch {
      // Let the app retry. An unavailable API does not establish that a record is missing.
      status = 200;
    }
  }

  res.statusCode = status;
  res.setHeader('Content-Type', 'text/html; charset=utf-8');
  if (req.method === 'HEAD') return res.end();
  const filename = status === 404 ? '404.html' : 'spa.html';
  res.end(await readFile(path.join(process.cwd(), filename)));
};
