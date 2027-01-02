import { copyFile, mkdir, readFile, writeFile } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { loadEnv } from 'vite'
import ts from 'typescript'
import { instagramPosts, instagramRedirects } from './instagram-gallery.mjs'
import { tiktokPosts } from './tiktok-gallery.mjs'
import { socialGallery, galleryLinkHandler } from './social-gallery.mjs'

const INDEX_ROBOTS = 'index,follow,max-image-preview:large,max-snippet:-1,max-video-preview:-1'
const NOINDEX_ROBOTS = 'noindex,nofollow'
const DEFAULT_TITLE = 'WeThePeople - Civic Feed, Public Data, and Action'
const DEFAULT_DESCRIPTION = 'Follow the civic feed, explore public data, track representatives and promises, and turn evidence into action.'

const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const repositoryRoot = path.resolve(frontendRoot, '..')
const distRoot = path.join(frontendRoot, 'dist')
const identities = JSON.parse(await readFile(path.join(frontendRoot, 'site-identities.json'), 'utf8'))
const env = loadEnv('production', frontendRoot, 'VITE_')
const site = env.VITE_SITE_IDENTITY === 'politicsgram' ? identities.politicsgram : identities.wethepeople
const ORIGIN = site.origin
const indexHtml = await readFile(path.join(distRoot, 'index.html'), 'utf8')
const fixture = JSON.parse(await readFile(path.join(repositoryRoot, 'data', 'watch_housing_rent.json'), 'utf8'))
const agenda = JSON.parse(await readFile(path.join(repositoryRoot, 'data', 'agenda_2026_apnorc.json'), 'utf8'))
const promiseQueue = JSON.parse(await readFile(path.join(repositoryRoot, 'data', 'promise_backfill_queue_2026-12-08.json'), 'utf8'))

const escapeHtml = (value) => String(value)
  .replaceAll('&', '&amp;')
  .replaceAll('"', '&quot;')
  .replaceAll('<', '&lt;')
  .replaceAll('>', '&gt;')

const humanize = (value) => String(value)
  .replaceAll('-', ' ')
  .replaceAll('_', ' ')
  .replace(/\b\w/g, (letter) => letter.toUpperCase())

const route = (pathname, title, description, options = {}) => ({
  pathname,
  title: title.replaceAll('WeThePeople', site.name),
  description: description.replaceAll('WeThePeople', site.name),
  changefreq: options.changefreq ?? 'weekly',
  priority: options.priority ?? '0.6',
  index: options.index ?? true,
  canonicalPath: options.canonicalPath ?? pathname,
})

const staticRoutes = [
  route('/', DEFAULT_TITLE, DEFAULT_DESCRIPTION, { changefreq: 'daily', priority: '1.0' }),
  route('/about', "About WeThePeople - Let's Fix America", 'Learn how WeThePeople connects nonpartisan public evidence, community discussion, representatives, promises, and action.'),
  route('/agenda', "The People's Agenda | WeThePeople", 'Explore national and community priorities connected to evidence, representatives, laws, elections, and action.', { changefreq: 'daily', priority: '0.9' }),
  route('/promises', 'Candidate Promises & Commitments | WeThePeople', 'Search candidates and follow sourced promises, policy commitments, evidence, and public outcomes.', { changefreq: 'daily', priority: '0.9' }),
  route('/politics', 'Politics Dashboard | WeThePeople', 'Explore representatives, legislation, committees, votes, activity, and public accountability records.', { changefreq: 'daily', priority: '0.9' }),
  route('/politics/people', 'Representatives & Public Officials | WeThePeople', 'Search public officials and review their legislation, votes, donors, trades, promises, and activity.', { changefreq: 'daily', priority: '0.9' }),
  route('/politics/legislation', 'Federal Legislation Tracker | WeThePeople', 'Track bills, official actions, sponsors, plain-language summaries, and ways to contact your representatives.', { changefreq: 'daily', priority: '0.9' }),
  route('/politics/committees', 'Congressional Committees | WeThePeople', 'Explore congressional committees, memberships, jurisdiction, legislation, and influence.'),
  route('/politics/activity', 'Government Activity | WeThePeople', 'Follow recent legislative activity, votes, public records, and official actions.', { changefreq: 'daily' }),
  route('/politics/trades', 'Congressional Trades | WeThePeople', 'Review congressional financial disclosures and trace reported stock trades to public officials.', { changefreq: 'daily' }),
  route('/politics/find-rep', 'Find Your Representatives | WeThePeople', 'Use your ZIP code to find your House representative and U.S. senators.'),
  route('/politics/states', 'Politics by State | WeThePeople', 'Explore state-level representatives, legislation, elections, and public records.'),
  route('/jobs', 'Federal Jobs | WeThePeople', 'Search current federal jobs and connect public-service opportunities to the issues you care about.', { changefreq: 'daily' }),
  route('/act', 'Take Civic Action | WeThePeople', 'Contact representatives, follow legislation, prepare to vote, and choose a specific civic action.'),
  route('/act/petitions', 'Community Petitions | WeThePeople', 'Propose, sign, organize, deliver, and track community petitions.'),
  route('/act/petitions/new', 'Start a Petition | WeThePeople', 'Propose a focused civic petition for community review.', { index: false }),
  route('/run-for-office', 'How to Run for Office | WeThePeople', 'Choose an office and follow a practical, state-aware path to becoming a candidate.'),
  route('/discuss', 'Civic Discussions | WeThePeople', 'Join evidence-linked civic conversations with transparent moderation and source context.', { changefreq: 'daily' }),
  route('/forecasts', 'Community Forecasts | WeThePeople', 'Make non-monetary civic forecasts with transparent resolution rules and public evidence.', { changefreq: 'daily' }),
  route('/sectors', 'Public Data by Sector | WeThePeople', 'Explore public records across finance, health, technology, energy, defense, transportation, agriculture, and more.'),
  route('/influence', 'Follow the Money in Politics | WeThePeople', 'Trace lobbying, donations, contracts, enforcement, trades, and political influence.', { changefreq: 'daily', priority: '0.8' }),
  route('/influence/closed-loops', 'Influence Loops | WeThePeople', 'Review evidence-linked relationships among lobbying, donations, committees, legislation, and contracts.', { changefreq: 'daily' }),
  route('/influence/network', 'Political Influence Network | WeThePeople', 'Explore relationships among public officials, companies, donations, lobbying, contracts, and legislation.'),
  route('/influence/money-flow', 'Political Money Flow | WeThePeople', 'Trace money flows among companies, lobbying, campaign donations, and public officials.'),
  route('/influence/timeline', 'Influence Timeline | WeThePeople', 'Review lobbying, donations, contracts, enforcement, and political activity over time.'),
  route('/influence/anomalies', 'Public-Record Anomalies | WeThePeople', 'Review unusual patterns detected across public lobbying, trade, contract, donation, and enforcement records.'),
  route('/government', 'Government Data | WeThePeople', 'Explore public institutions, civic records, and evidence about how government works.'),
  route('/courts', 'Court Cases & Judicial Records | WeThePeople', 'Explore court cases and public judicial records connected to civic issues.'),
  route('/finance', 'Finance & Political Influence | WeThePeople', 'Explore finance-sector lobbying, contracts, enforcement, institutions, and political influence.', { changefreq: 'daily', priority: '0.8' }),
  route('/health', 'Health Industry & Government | WeThePeople', 'Explore health-sector companies, lobbying, contracts, enforcement, policy, and public data.', { changefreq: 'daily', priority: '0.8' }),
  route('/technology', 'Technology Industry & Government | WeThePeople', 'Explore technology companies, lobbying, contracts, enforcement, patents, and political influence.', { changefreq: 'daily', priority: '0.8' }),
  route('/energy', 'Energy Industry & Government | WeThePeople', 'Explore energy companies, lobbying, contracts, enforcement, policy, and political influence.', { changefreq: 'daily', priority: '0.8' }),
  route('/defense', 'Defense Industry & Government | WeThePeople', 'Explore defense contractors, federal contracts, lobbying, enforcement, and political influence.', { changefreq: 'daily', priority: '0.8' }),
  route('/transportation', 'Transportation Industry & Government | WeThePeople', 'Explore transportation companies, contracts, lobbying, enforcement, and public policy.', { changefreq: 'daily', priority: '0.8' }),
  route('/agriculture', 'Agriculture Industry & Government | WeThePeople', 'Explore agriculture companies, subsidies, contracts, lobbying, enforcement, and public policy.', { changefreq: 'daily', priority: '0.8' }),
  route('/chemicals', 'Chemical Industry & Government | WeThePeople', 'Explore chemical companies, lobbying, contracts, enforcement, and environmental records.', { changefreq: 'daily', priority: '0.8' }),
  route('/telecom', 'Telecommunications & Government | WeThePeople', 'Explore telecom companies, lobbying, contracts, enforcement, and communications policy.', { changefreq: 'daily', priority: '0.8' }),
  route('/education', 'Education Industry & Government | WeThePeople', 'Explore education institutions, companies, lobbying, contracts, enforcement, and public policy.', { changefreq: 'daily', priority: '0.8' }),
  route('/methodology', 'Methodology & Data Sources | WeThePeople', 'Review WeThePeople data sources, methods, limitations, and evidence standards.'),
  route('/cite', 'How to Cite WeThePeople', 'Use recommended citations and source attribution for WeThePeople data and public records.'),
  route('/privacy', 'Privacy Policy | WeThePeople', 'Read the WeThePeople privacy policy.', { priority: '0.3' }),
  route('/terms', 'Terms of Use | WeThePeople', 'Read the WeThePeople terms of use.', { priority: '0.3' }),
  route('/disclaimer', 'Data Disclaimer | WeThePeople', 'Review important limitations and disclaimers for public data displayed by WeThePeople.', { priority: '0.3' }),
  route('/api', 'Public Data API | WeThePeople', 'Review access options for WeThePeople public-data APIs.'),
  route('/api/docs', 'API Documentation | WeThePeople', 'Browse WeThePeople public-data API documentation.'),
  route('/pricing', 'Plans & Access | WeThePeople', 'Review WeThePeople plans and data-access options.'),
]

const noindexRoutes = [
  route('/login', 'Log In | WeThePeople', 'Log in to your WeThePeople account.', { index: false }),
  route('/signup', 'Create an Account | WeThePeople', 'Create a WeThePeople account.', { index: false }),
  route('/forgot-password', 'Reset Your Password | WeThePeople', 'Request a WeThePeople password reset.', { index: false }),
  route('/reset-password', 'Choose a New Password | WeThePeople', 'Complete a WeThePeople password reset.', { index: false }),
  route('/account', 'Your Account | WeThePeople', 'Manage your WeThePeople account.', { index: false }),
  route('/saved', 'Saved Items | WeThePeople', 'Review your saved WeThePeople items.', { index: false }),
  route('/search', 'Search | WeThePeople', 'Search WeThePeople.', { index: false }),
  route('/act/moderation', 'Action Moderation | WeThePeople', 'Review civic action submissions.', { index: false }),
  route('/admin/community-posts', 'Community Posts | WeThePeople', 'Review community posts.', { index: false }),
]

const legacyRoutes = [
  route('/watch', DEFAULT_TITLE, DEFAULT_DESCRIPTION, { index: false, canonicalPath: '/' }),
  route('/videos', DEFAULT_TITLE, DEFAULT_DESCRIPTION, { index: false, canonicalPath: '/' }),
  route('/civic', "The People's Agenda | WeThePeople", 'Explore national and community priorities.', { index: false, canonicalPath: '/agenda' }),
  route('/citation', 'How to Cite WeThePeople', 'Use recommended citations and source attribution.', { index: false, canonicalPath: '/cite' }),
  route('/how-to-cite', 'How to Cite WeThePeople', 'Use recommended citations and source attribution.', { index: false, canonicalPath: '/cite' }),
  route('/plans', 'Plans & Access | WeThePeople', 'Review WeThePeople plans and data-access options.', { index: false, canonicalPath: '/pricing' }),
]

const communityIssues = [
  { slug: 'hemp-cannabis', title: 'Hemp & Cannabis', summary: 'Federal and state policy on hemp, cannabis legalization, medical access, banking, taxation, public health, criminal justice, and regulation.' },
  { slug: 'police-conduct', title: 'Police Conduct', summary: 'Police accountability, training, use of force, oversight, public safety, and community trust.' },
  { slug: 'ai-safety', title: 'AI Safety', summary: 'Artificial-intelligence safety, accountability, transparency, labor effects, civil rights, and public oversight.' },
  { slug: 'wars', title: 'Wars', summary: 'War powers, national defense, military commitments, diplomacy, civilian protection, and public accountability.' },
  { slug: 'food-quality', title: 'Food Quality', summary: 'Explore civic evidence and community priorities around the quality of our food.' },
  { slug: 'mental-health', title: 'Mental Health', summary: 'Explore civic evidence, policy, and community priorities around mental health.' },
  { slug: 'privacy', title: 'Privacy', summary: 'Explore civic evidence, policy, and community priorities around privacy.' },
  { slug: 'quality-of-life', title: 'Quality of Life', summary: 'Explore civic evidence and community priorities around quality of life.' },
  { slug: 'retirement', title: 'Retirement', summary: 'Explore civic evidence, policy, and community priorities around retirement.' },
]

const candidateRoutes = (promiseQueue.candidates ?? []).flatMap((candidate) => {
  if (!/^[a-z0-9_]{1,100}$/.test(candidate.person_id)) throw new Error(`Unsafe candidate route identity: ${candidate.person_id}`)
  const name = candidate.display_name || humanize(candidate.person_id)
  return [
    route(`/politics/people/${candidate.person_id}`, `${name} - Public Record | WeThePeople`, `Review legislation, votes, committees, donors, trades, promises, and public activity for ${name}.`, { changefreq: 'weekly', priority: '0.6' }),
    route(`/promises/${candidate.person_id}`, `${name} Promises & Commitments | WeThePeople`, `Review sourced promises, policy commitments, evidence, and public outcomes for ${name}.`, { changefreq: 'weekly', priority: '0.7' }),
  ]
})

const issueRoutes = [...(agenda.items ?? []), ...communityIssues].map((issue) => {
  if (!/^[a-z0-9-]{1,100}$/.test(issue.slug)) throw new Error(`Unsafe issue route identity: ${issue.slug}`)
  return route(`/issues/${issue.slug}`, `${issue.title} Issue Hub | WeThePeople`, issue.summary, { changefreq: 'daily', priority: '0.8' })
})

const videoRoutes = (fixture.videos ?? []).map((video) => {
  if (!/^[A-Za-z0-9_-]{1,100}$/.test(video.video_id)) throw new Error(`Unsafe Watch route identity: ${video.video_id}`)
  return route(`/watch/${video.video_id}`, `${video.caption} | WeThePeople`, `${video.creator_label} � Source: ${video.source.publisher}`, { changefreq: 'weekly', priority: '0.6' })
})

async function writeRoute(pathname, html) {
  const normalizedPathname = Array.isArray(pathname) ? `/${pathname.join('/')}` : pathname
  if (normalizedPathname === '/') {
    await writeFile(path.join(distRoot, 'index.html'), html, 'utf8')
    return
  }
  const segments = normalizedPathname.split('/').filter(Boolean)
  const directory = path.join(distRoot, ...segments)
  await mkdir(directory, { recursive: true })
  await writeFile(path.join(directory, 'index.html'), html, 'utf8')
}

function replaceOrInsert(html, pattern, replacement) {
  if (pattern.test(html)) return html.replace(pattern, replacement)
  return html.replace('</head>', `    ${replacement}\n  </head>`)
}

function withMetadata(html, item) {
  const canonicalUrl = `${ORIGIN}${item.canonicalPath === '/' ? '/' : item.canonicalPath}`
  const robots = item.index ? INDEX_ROBOTS : NOINDEX_ROBOTS
  let output = html.replace(/<title>.*?<\/title>/s, `<title>${escapeHtml(item.title)}</title>`)
  output = replaceOrInsert(output, /<meta name="description" content="[^"]*" \/>/, `<meta name="description" content="${escapeHtml(item.description)}" />`)
  output = replaceOrInsert(output, /<meta name="robots" content="[^"]*" \/>/, `<meta name="robots" content="${robots}" />`)
  output = replaceOrInsert(output, /<link rel="canonical" href="[^"]*" \/>/, `<link rel="canonical" href="${escapeHtml(canonicalUrl)}" />`)
  output = replaceOrInsert(output, /<meta property="og:url" content="[^"]*" \/>/, `<meta property="og:url" content="${escapeHtml(canonicalUrl)}" />`)
  output = replaceOrInsert(output, /<meta property="og:title" content="[^"]*" \/>/, `<meta property="og:title" content="${escapeHtml(item.title)}" />`)
  output = replaceOrInsert(output, /<meta property="og:description" content="[^"]*" \/>/, `<meta property="og:description" content="${escapeHtml(item.description)}" />`)
  output = replaceOrInsert(output, /<meta name="twitter:title" content="[^"]*" \/>/, `<meta name="twitter:title" content="${escapeHtml(item.title)}" />`)
  output = replaceOrInsert(output, /<meta name="twitter:description" content="[^"]*" \/>/, `<meta name="twitter:description" content="${escapeHtml(item.description)}" />`)
  return output
}

const allRoutes = [...staticRoutes, ...noindexRoutes, ...legacyRoutes, ...issueRoutes, ...candidateRoutes, ...videoRoutes]
const uniqueRoutes = new Map(allRoutes.map((item) => [item.pathname, item]))

// Preserve the launch contracts for these direct-delivery routes. The
// metadata-aware loop below immediately replaces these files with their
// route-specific versions.
await writeRoute(['act'], indexHtml)
await writeRoute(['act', 'moderation'], indexHtml)
await writeRoute(['act', 'petitions'], indexHtml)
await writeRoute(['act', 'petitions', 'new'], indexHtml)

for (const item of uniqueRoutes.values()) {
  await writeRoute(item.pathname, withMetadata(indexHtml, item))
}

// A shared shell cannot identify a specific page. SeoRouteMetadata sets
// both URLs from the normalized pathname once React loads.
const fallbackHtml = indexHtml
  .replace(/\s*<link rel="canonical" href="[^"]*" \/>/, '')
  .replace(/\s*<meta property="og:url" content="[^"]*" \/>/, '')
if (site === identities.politicsgram) {
  const appSource = await readFile(path.join(frontendRoot, 'src', 'App.tsx'), 'utf8')
  const app = ts.createSourceFile('App.tsx', appSource, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
  const pagePaths = []
  function collectRoutes(node) {
    if (ts.isJsxSelfClosingElement(node) && node.tagName.getText(app) === 'Route') {
      const attribute = node.attributes.properties.find(
        (property) => ts.isJsxAttribute(property) && property.name.getText(app) === 'path',
      )
      if (attribute) {
        if (!attribute.initializer || !ts.isStringLiteral(attribute.initializer)) {
          throw new Error('Expected a literal path for a direct-delivery React route')
        }
        pagePaths.push(attribute.initializer.text)
      }
    }
    ts.forEachChild(node, collectRoutes)
  }
  collectRoutes(app)

  const config = JSON.parse(await readFile(path.join(frontendRoot, 'vercel.json'), 'utf8'))
  const validatedPages = new Map([
    ['/discuss/:postId', '/api/politicsgram-page-status?kind=community-post&slug=:postId'],
    ['/issues/:slug', '/api/politicsgram-page-status?kind=issue&slug=:slug'],
    ['/politics/people/:person_id', '/api/politicsgram-page-status?kind=person&slug=:person_id'],
  ])
  if (pagePaths.length === 0 || [...validatedPages.keys()].some((route) => !pagePaths.includes(route))) {
    throw new Error('Missing expected React routes for PoliticsGram delivery')
  }
  const previews = []
  const emitted = new Set()
  const emitPreview = (url, data) => {
    if (emitted.has(url)) return
    emitted.add(url)
    previews.push(writeFile(path.join(distRoot, url), data))
  }
  const gallery = socialGallery(site, escapeHtml, emitPreview, 'Instagram', instagramPosts)
  const tiktok = socialGallery(site, escapeHtml, emitPreview, 'TikTok', tiktokPosts)
  await Promise.all(previews)
  await writeFile(path.join(distRoot, 'tiktok.html'), tiktok, 'utf8')
  await writeFile(path.join(distRoot, 'instagram.html'), gallery, 'utf8')
  config.rewrites = [
    { source: '/tiktok', destination: '/tiktok.html' },
    { source: '/t/:slug', destination: '/api/tiktok-link?slug=:slug' },
    { source: '/instagram', destination: '/instagram.html' },
    { source: '/instagram/:slug', destination: '/api/instagram-link?slug=:slug' },
    { source: '/api', destination: '/api-access.html' },
    { source: '/share/government/:eventId/image.png', destination: '/api/politicsgram-government-share?eventId=:eventId&format=image' },
    { source: '/share/government/:eventId', destination: '/api/politicsgram-government-share?eventId=:eventId&format=preview' },
    { source: '/share/community/:postId([1-9][0-9]*)/image.jpg', destination: site.apiOrigin + '/videos/community/:postId/share.jpg' },
    {
      source: '/watch/:videoId(community-[1-9][0-9]*)',
      destination: '/api/politicsgram-page-status?kind=community-video&slug=:videoId',
    },
    ...config.rewrites.slice(0, -1).map((rewrite) => ({
      ...rewrite,
      destination: rewrite.source === '/api/docs'
        ? '/api-docs.html'
        : rewrite.destination.replace(identities.wethepeople.apiOrigin, site.apiOrigin),
    })),
    ...pagePaths.filter((route) => !['*', '/', '/api', '/api/docs', '/watch/:videoId'].includes(route))
      .map((source) => ({
        source,
        destination: validatedPages.get(source) ?? (source.includes(':') ? '/dynamic.html' : '/index.html'),
      })),
  ]
  config.headers = config.headers.map((rule) => rule.source === '/((?!api/|assets/|watch/).*)'
    ? { ...rule, source: '/((?!api/|assets/|watch/|share/government/).*)' }
    : rule)
  // Only the canonical production host may be indexed.
  const excluded = [{ key: 'X-Robots-Tag', value: 'noindex, nofollow' }]
  config.headers.push({
    source: '/(.*)',
    missing: [{ type: 'host', value: 'politicsgram.com' }],
    headers: excluded,
  })
  const excludedPaths = [
    '/account/:path*',
    '/admin/:path*',
    '/messages/:path*',
    '/login/:path*',
    '/signup/:path*',
    '/saved/:path*',
    '/search/:path*',
    '/forgot-password/:path*',
    '/reset-password/:path*',
    '/act/moderation/:path*',
    '/forecasts/moderation/:path*',
    '/act/petitions/new/:path*',
    '/civic/verify/:path*',
    '/auth/:path*',
    '/settings/:path*',
    '/assets/:path*',
    '/watch',
    '/watch/',
    '/api/((?!docs/?$).*)',
    '/spa.html',
    '/dynamic.html',
    '/404.html'
  ]
  for (const source of excludedPaths) {
    config.headers.push({ source, headers: excluded })
  }
  config.redirects = [
    {
      source: '/videos',
      has: [{ type: 'query', key: 'post', value: '(?<postId>[1-9][0-9]*)' }],
      missing: [{ type: 'query', key: 'comment' }, { type: 'query', key: 'comments' }],
      destination: '/discuss/:postId',
      permanent: false,
    },
    ...(config.redirects ?? []),
    ...instagramRedirects(),
    { source: '/issues/government-reform', destination: '/issues/government-corruption', permanent: true },
  ]
  config.functions = { 'api/politicsgram-page-status.js': { includeFiles: '{404.html,spa.html}' } }
  await mkdir(path.join(distRoot, 'api'), { recursive: true })
  await writeFile(path.join(distRoot, 'api', 'instagram-link.js'), galleryLinkHandler(instagramPosts), 'utf8')
  await writeFile(path.join(distRoot, 'api', 'tiktok-link.js'), galleryLinkHandler(tiktokPosts), 'utf8')
  // Vercel reserves /api for functions when this output contains a Node function.
  await copyFile(path.join(distRoot, 'api', 'index.html'), path.join(distRoot, 'api-access.html'))
  await copyFile(path.join(distRoot, 'api', 'docs', 'index.html'), path.join(distRoot, 'api-docs.html'))
  await copyFile(path.join(frontendRoot, 'scripts', 'page-status.cjs'), path.join(distRoot, 'api', 'politicsgram-page-status.js'))
  await copyFile(path.join(frontendRoot, 'scripts', 'government-share.cjs'), path.join(distRoot, 'api', 'politicsgram-government-share.js'))
  await writeFile(path.join(distRoot, 'vercel.json'), JSON.stringify(config, null, 2), 'utf8')
  // Only direct requests to the shell get the noindex header. Public routes
  // need indexable HTML, unlike the separate page-status fallback below.
  await writeFile(path.join(distRoot, 'dynamic.html'), fallbackHtml, 'utf8')
  await writeFile(path.join(distRoot, 'spa.html'), fallbackHtml.replace(INDEX_ROBOTS, NOINDEX_ROBOTS), 'utf8')
  await writeFile(path.join(distRoot, '404.html'), `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, nofollow">
  <title>Page not found | ${escapeHtml(site.name)}</title>
</head>
<body>
  <main>
    <h1>Page not found</h1>
    <p>This page may have moved or been removed.</p>
    <a href="/">Back to the feed</a>
  </main>
</body>
</html>
`, 'utf8')
} else {
  await writeFile(path.join(distRoot, '404.html'), fallbackHtml, 'utf8')
}

const sitemapRoutes = [...uniqueRoutes.values()]
  .filter((item) => item.index && item.canonicalPath === item.pathname)
  .sort((a, b) => a.pathname.localeCompare(b.pathname))

const sitemap = [
  '<?xml version="1.0" encoding="UTF-8"?>',
  '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
  ...sitemapRoutes.map((item) => {
    const loc = `${ORIGIN}${item.pathname === '/' ? '/' : item.pathname}`
    return `  <url><loc>${escapeHtml(loc)}</loc><changefreq>${item.changefreq}</changefreq><priority>${item.priority}</priority></url>`
  }),
  '</urlset>',
  '',
].join('\n')
await writeFile(path.join(distRoot, 'sitemap.xml'), sitemap, 'utf8')
await writeFile(path.join(distRoot, 'robots.txt'), `User-agent: *\nAllow: /\n\nSitemap: ${ORIGIN}/sitemap.xml\n`, 'utf8')

// Fail the build if the launch-critical SEO contracts regress.
const requiredRoutes = ['/', '/agenda', '/promises', '/politics/people', '/issues/hemp-cannabis']
for (const pathname of requiredRoutes) {
  if (!uniqueRoutes.has(pathname)) throw new Error(`Missing required SEO route: ${pathname}`)
}
if (!sitemap.includes(`${ORIGIN}/issues/hemp-cannabis`)) throw new Error('Community agenda missing from sitemap')
if (fallbackHtml.includes('<link rel="canonical"')) throw new Error('SPA fallback must not publish a false homepage canonical')
console.log(`Generated ${uniqueRoutes.size} route documents and ${sitemapRoutes.length} sitemap URLs.`)

