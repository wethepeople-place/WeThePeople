const { createHash } = require('node:crypto');

const webOrigin = 'https://politicsgram.com';
const apiOrigin = 'https://api.politicsgram.com';

module.exports = async function governmentShare(req, res) {
  res.setHeader('X-Robots-Tag', 'noindex, nofollow');
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('Cache-Control', 'no-store');
  if (req.method !== 'GET' && req.method !== 'HEAD') {
    res.setHeader('Allow', 'GET, HEAD');
    return res.status(405).end();
  }

  const { eventId, format } = req.query;
  const id = typeof eventId === 'string' ? eventId.replace(/%3a/gi, ':') : '';
  if (!/^[a-z][a-z0-9-]*:[a-zA-Z0-9_:-]+$/.test(id) || id.length > 200 ||
      (format !== 'preview' && format !== 'image')) {
    return res.status(404).end();
  }

  const encodedId = encodeURIComponent(id);
  const apiPath = apiOrigin + '/feed/government/' + encodedId;
  const sharePath = webOrigin + '/share/government/' + encodedId;
  const image = format === 'image';
  try {
    const upstream = await fetch(apiPath + (image ? '/image.png' : '/preview'), {
      redirect: 'error',
      signal: AbortSignal.timeout(8000),
    });
    if (!upstream.ok) {
      await upstream.body?.cancel();
      return res.status(upstream.status === 404 ? 404 : 502).end();
    }

    if (image) {
      if (upstream.headers.get('content-type') !== 'image/png') {
        await upstream.body?.cancel();
        return res.status(502).end();
      }
      const body = Buffer.from(await upstream.arrayBuffer());
      res.setHeader('Content-Type', 'image/png');
      res.setHeader('Content-Length', body.length);
      res.setHeader('Cache-Control', 'public, max-age=3600');
      return res.status(200).end(req.method === 'HEAD' ? undefined : body);
    }

    const body = (await upstream.text())
      .replaceAll(apiPath + '/preview', sharePath)
      .replaceAll(apiPath + '/image.png', sharePath + '/image.png');
    const destination = webOrigin + '/?system=' + encodedId;
    const redirectScript = 'window.location.replace(' + JSON.stringify(destination) + ');';
    const scriptHash = createHash('sha256').update(redirectScript).digest('base64');
    const html = body.replace(/<script>window\.location\.replace\([^<]*\);<\/script>/,
      '<script>' + redirectScript + '</script>');
    res.setHeader('Content-Type', 'text/html; charset=utf-8');
    res.setHeader('Content-Security-Policy',
      "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; script-src 'sha256-" + scriptHash + "'");
    res.setHeader('Cache-Control', 'public, max-age=300');
    return res.status(200).end(req.method === 'HEAD' ? undefined : html);
  } catch {
    return res.status(502).end();
  }
};
