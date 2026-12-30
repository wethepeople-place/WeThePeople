// Run against a fresh VITE_SITE_IDENTITY=politicsgram production build.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const read = file => readFileSync(new URL('../dist/' + file, import.meta.url), 'utf8')
const origin = 'https://politicsgram.com'
const paths = [...read('sitemap.xml').matchAll(/<loc>([^<]+)<\/loc>/g)].map(([, url]) => {
  assert.equal(new URL(url).origin, origin)
  return new URL(url).pathname
})
const restricted = [
  'account', 'admin', 'messages', 'login', 'signup', 'saved', 'search',
  'forgot-password', 'reset-password', 'act/moderation', 'forecasts/moderation',
  'act/petitions/new', 'civic/verify', 'auth', 'settings', 'assets',
]

test('only non-production hosts receive the blanket indexing block', () => {
  const { headers } = JSON.parse(read('vercel.json'))
  const rules = headers.filter(rule => rule.headers.some(h => h.key.toLowerCase() === 'x-robots-tag'))
  const block = [{ key: 'X-Robots-Tag', value: 'noindex, nofollow' }]
  const blanket = rules.filter(rule => rule.source === '/(.*)')
  assert.deepEqual(blanket, [{
    source: '/(.*)', missing: [{ type: 'host', value: 'politicsgram.com' }], headers: block,
  }])
  const expected = [
    ...restricted.map(path => '/' + path + '/:path*'),
    '/watch', '/watch/', '/api/((?!docs/?$).*)', '/spa.html', '/404.html',
  ]
  const scoped = rules.filter(rule => rule.source !== '/(.*)')
  assert.deepEqual(scoped.map(rule => rule.source).sort(), expected.sort())
  for (const rule of scoped) assert.deepEqual(rule, { source: rule.source, headers: block })
})

test('sitemap pages are public, self-canonical and indexable', () => {
  assert.equal(read('robots.txt').trim(), 'User-agent: *\nAllow: /\n\nSitemap: ' + origin + '/sitemap.xml')
  assert.equal(new Set(paths).size, paths.length)
  for (const path of ['/', '/about', '/api/docs', '/politics/people']) assert.ok(paths.includes(path), path)
  assert.ok(paths.some(path => path.startsWith('/watch/')))
  for (const path of paths) {
    assert.ok(!restricted.some(p => path === '/' + p || path.startsWith('/' + p + '/')), path)
    assert.doesNotMatch(path, /^\/(?:watch\/?$|api\/(?!docs\/?$)|(?:spa|404)\.html$)/)
    const page = read(path === '/' ? 'index.html' : path.slice(1) + '/index.html')
    assert.ok(page.includes('<link rel="canonical" href="' + origin + path + '"'), path)
    assert.ok(page.includes('<meta name="robots" content="index,follow'), path)
    assert.ok(!/<meta[^>]+(?:robots|googlebot)[^>]+(?:noindex|nofollow|none)/i.test(page), path)
  }
})
