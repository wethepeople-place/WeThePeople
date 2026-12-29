import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'

// After publication, run instagram-thumbnails.py with the post ID and original JPEG.
// Add the confirmed post here, newest first.
export const instagramPosts = [
  {
    slug: 'create-ai',
    event: 'bill-action:309c32e64b0608bca7f222998573c3b3a0fd1ae13389fb9adfcb873f0d15a063',
    title: 'CREATE AI Act',
    action: 'Read the bill update',
    alt: 'H.R. 2385 passed the House and went to the Senate Commerce Committee.',
    post: 'DhhYag7vsk2',
  },
  {
    slug: 'farm-bill',
    event: 'roll-call:119:2:senate:317',
    title: 'Farm bill vote',
    action: 'See how senators voted',
    alt: 'The Senate passed H.R. 11270 with 88 yeas, 9 nays and 3 not voting.',
    post: 'DhhP6RVvV_R',
  },
]

const destination = ({ event }) => '/?system=' + encodeURIComponent(event)

// The profile URL can identify a bio visit, but does not carry a post ID.
// Never replace a direct link to a specific feed item with the gallery.
export function instagramRedirects() {
  return [
    {
      source: '/',
      has: [
        { type: 'query', key: 'utm_source', value: 'ig' },
        { type: 'query', key: 'utm_content', value: 'link_in_bio' },
      ],
      missing: ['system', 'post', 'video', 'code', 'token'].map(key => ({ type: 'query', key })),
      destination: '/instagram',
      permanent: false,
    },
  ]
}

// Vercel parses colons in redirect destinations as path parameters, even when
// encoded. Resolve only our published slugs and never take a URL from a visitor.
export function instagramLinkHandler() {
  const links = instagramPosts.map(post => [post.slug, destination(post)])
  return `const links = new Map(${JSON.stringify(links)})
module.exports = function instagramLink(req, res) {
  res.setHeader('X-Robots-Tag', 'noindex, nofollow')
  res.setHeader('Cache-Control', 'no-store')
  const url = links.get(req.query.slug)
  if (!url) return res.status(404).end()
  res.setHeader('Location', url)
  return res.status(302).end()
}
`
}

// The assets directory is immutable on Vercel. A changed image needs a new URL.
export function instagramThumbnails(post) {
  return [400, 600, 800].map(width => {
    const filename = post.post + '-' + width
    const data = readFileSync(new URL('./instagram-thumbnails/' + filename + '.webp', import.meta.url))
    const hash = createHash('sha256').update(data).digest('hex').slice(0, 16)
    return { width, data, url: '/assets/ig-' + filename + '-' + hash + '.webp' }
  })
}

export function instagramGallery(site, escapeHtml, emitAsset) {
  const cards = instagramPosts.map((post, index) => {
    const images = instagramThumbnails(post)
    for (const image of images) emitAsset(image.url, image.data)
    const srcset = images.map(image => image.url + ' ' + image.width + 'w').join(', ')
    return `
    <article>
      <a class="card" href="${destination(post)}">
        <img width="400" height="500" src="${images[0].url}" srcset="${srcset}"
          sizes="(max-width: 359px) calc(100vw - 32px), (max-width: 600px) calc(50vw - 23px), (max-width: 820px) calc(50vw - 36px), 374px"
          ${index < 2 ? 'fetchpriority="high"' : 'loading="lazy"'} alt="${escapeHtml(post.alt)}">
        <div class="caption">
          <h2>${escapeHtml(post.title)}</h2>
          <span>${escapeHtml(post.action)} <b aria-hidden="true">→</b></span>
        </div>
      </a>
      <a class="original" href="https://www.instagram.com/p/${post.post}/" aria-label="View ${escapeHtml(post.title)} on Instagram">Original post ↗</a>
    </article>`
  }).join('')
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>From Instagram | PoliticsGram</title>
<link rel="icon" href="${site.icon}">
<style>
*{box-sizing:border-box}
body{margin:0;border-top:6px solid #dfb33f;color:#171f2c;background:#faf8f2;font:16px/1.45 system-ui,sans-serif}
main,header{max-width:820px;margin:auto;padding:0 22px}
header,.brand,.profile{display:flex;align-items:center}
header{height:78px;justify-content:space-between}
a{color:inherit;text-decoration:none}
a:focus-visible{outline:3px solid #08756a;outline-offset:4px}
.brand{font-size:21px;font-weight:750;letter-spacing:-.7px;gap:10px}
.brand b{font:bold 19px Georgia,serif;background:#edc65d;padding:6px}
.feed,.original{font-size:14px;font-weight:550;color:#465467}
.feed:hover,.original:hover,.profile:hover{text-decoration:underline}
.intro{border-top:1px solid #dcd8ca;padding:32px 0 26px}
.profile{gap:7px;font-size:14px;color:#09675e;font-weight:650;width:fit-content}
h1,h2{font-family:Georgia,serif;font-weight:normal;letter-spacing:-.035em;line-height:1.08}
h1{font-size:clamp(36px,6vw,52px);margin:8px 0}
p{margin:0;color:#465467}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:30px 24px;padding-bottom:48px}
.card{display:block;background:white;border:1px solid #ddd8ca;box-shadow:0 4px 12px #171f2c09}
.card:hover{border-color:#09675e;box-shadow:0 5px 16px #171f2c14}
img{display:block;width:100%;height:auto;aspect-ratio:4/5;background:#f6e8b8}
.caption{padding:18px}
h2{margin:0 0 7px;font-size:28px}
.caption span{font-weight:650;color:#09675e;font-size:15px}
.original{display:inline-block;padding:12px 2px}
@media(max-width:600px){
 main,header{padding:0 15px}
 header{height:64px}.brand{font-size:18px;gap:6px}.brand b{font-size:16px}
 .intro{padding:21px 0}.grid{gap:20px 12px}
 .caption{padding:12px 9px}h2{font-size:clamp(18px,5vw,25px)}
 .caption span{display:block;font-size:13px;min-height:38px}
 .original{font-size:13px}p{font-size:15px}
}
@media(max-width:359px){.grid{grid-template-columns:1fr}.caption span{min-height:0}}
</style>
</head>
<body>
<header>
  <a class="brand" href="/"><b aria-hidden="true">PG</b> PoliticsGram</a>
  <a class="feed" href="/">Full feed →</a>
</header>
<main>
  <div class="intro">
    <a class="profile" href="https://www.instagram.com/politicsgramapp/">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r=".6"/></svg>@politicsgramapp
    </a>
    <h1>From Instagram</h1>
    <p>Tap the card you saw to open the full update.</p>
  </div>
  <div class="grid">${cards}
  </div>
</main>
</body>
</html>`
}
