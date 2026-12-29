import { runInNewContext } from 'node:vm'
import { expect, it } from 'vitest'
import { instagramPosts, instagramRedirects } from '../scripts/instagram-gallery.mjs'
import { tiktokPosts } from '../scripts/tiktok-gallery.mjs'
import { socialGallery, galleryLinkHandler } from '../scripts/social-gallery.mjs'
import identities from '../site-identities.json'

function resolveSlug(slug, posts = instagramPosts) {
  const mod = {}
  runInNewContext(galleryLinkHandler(posts), { module: mod })
  const response = {
    setHeader(key, value) { this[key] = value },
    status(code) { this.code = code; return this },
    end() {},
  }
  mod.exports({ query: { slug } }, response)
  return response
}

it('rejects unknown destinations', () => {
  expect(resolveSlug('https://example.org').code).toBe(404)
})

it('pairs each published Instagram image and short link with the same focused update', () => {
  const assets = new Map()
  const html = socialGallery(identities.politicsgram, String, (url, data) => assets.set(url, data), 'Instagram', instagramPosts)
  const page = new DOMParser().parseFromString(html, 'text/html')
  expect(html).not.toContain('api.politicsgram.com')
  expect(page.querySelector('meta[name="robots"]').content).toBe('noindex,nofollow')
  expect(page.querySelectorAll('article')).toHaveLength(instagramPosts.length)
  expect(new Set(instagramPosts.map(item => item.slug)).size).toBe(instagramPosts.length)
  for (const post of instagramPosts) {
    const article = page.querySelector(`a[href="https://www.instagram.com/p/${post.post}/"]`).closest('article')
    const target = '/?system=' + encodeURIComponent(post.event)
    expect(article.querySelector('.card').getAttribute('href')).toBe(target)
    const image = article.querySelector('img')
    const sources = image.srcset.split(', ')
    expect(sources.map(s => s.split(' ')[1])).toEqual(['400w', '600w', '800w'])
    expect(image.getAttribute('src')).toBe(sources[0].split(' ')[0])
    for (const source of sources) {
      const [url, width] = source.split(' ')
      expect(url).toMatch(new RegExp('^/assets/ig-' + post.post + '-' + parseInt(width) + '-[a-f0-9]{16}[.]webp$'))
      const data = assets.get(url)
      expect(data.toString('ascii', 8, 12)).toBe('WEBP')
      expect(data.length).toBeLessThan(120000)
    }
    expect(resolveSlug(post.slug)).toMatchObject({ code: 302, Location: target })
  }
})

it('limits the homepage redirect to tagged profile visits without an existing destination', () => {
  const rule = instagramRedirects().find(item => item.source === '/')
  expect(rule.destination).toBe('/instagram')
  expect(rule.has).toEqual([
    { type: 'query', key: 'utm_source', value: 'ig' },
    { type: 'query', key: 'utm_content', value: 'link_in_bio' },
  ])
  expect(rule.missing).toContainEqual({ type: 'query', key: 'system' })
})

it('routes TikTok visitors to the published photo and the same vote as the printed URL', () => {
  const assets = new Map()
  const html = socialGallery(identities.politicsgram, String, (url, data) => assets.set(url, data), 'TikTok', tiktokPosts)
  const page = new DOMParser().parseFromString(html, 'text/html')
  expect(page.querySelector('meta[name="robots"]').content).toBe('noindex,nofollow')
  expect(page.querySelector('.profile').href).toBe('https://www.tiktok.com/@politicsgram')
  expect(page.querySelectorAll('article')).toHaveLength(tiktokPosts.length)
  expect(new Set(tiktokPosts.map(item => item.slug)).size).toBe(tiktokPosts.length)
  for (const item of tiktokPosts) {
    const original = page.querySelector(`a[href="https://www.tiktok.com/@politicsgram/photo/${item.post}"]`)
    const card = original.closest('article').querySelector('.card')
    const url = '/?system=' + encodeURIComponent(item.event)
    expect(card.getAttribute('href')).toBe(url)
    expect(resolveSlug(item.slug, tiktokPosts)).toMatchObject({ code: 302, Location: url })
    const image = card.querySelector('img')
    expect(image.getAttribute('height')).toBe('640')
    for (const part of image.srcset.split(', ')) {
      const data = assets.get(part.split(' ')[0])
      expect(data.toString('ascii', 8, 12)).toBe('WEBP')
      expect(data.length).toBeLessThan(120000)
    }
  }
  expect(resolveSlug('317', tiktokPosts).Location).toBe('/?system=roll-call%3A119%3A2%3Asenate%3A317')
  expect(resolveSlug('create-ai', tiktokPosts).code).toBe(404)
  expect(resolveSlug('317').code).toBe(404)
})

it.each(['Instagram', 'TikTok'])('adds only valid %s publications ahead of pilots', async platform => {
  const ig = platform === 'Instagram'
  const posts = ig ? instagramPosts : tiktokPosts
  const assets = new Map()
  const html = socialGallery(identities.politicsgram, String, (url, data) => assets.set(url, data), platform, posts)
  const page = new DOMParser().parseFromString(html, 'text/html')
  const script = assets.get(page.querySelector('script').getAttribute('src')).toString()
  const code = ig ? 'New_Post' : '1234567890123456789'
  const url = ig ? 'https://www.instagram.com/p/' + code + '/' : 'https://www.tiktok.com/@politicsgram/photo/' + code
  const row = { event: 'vote:123', code, url, title: '<b>new</b>' }
  const json = async () => [{ ...row, event: 'other', url: 'https://example.org' }, row, row]
  await runInNewContext(script, { document: page, fetch: async () => ({ ok: true, json }) })
  expect(page.querySelectorAll('article')).toHaveLength(posts.length + 1)
  expect(page.querySelector('h2').textContent).toBe(row.title)
  expect(page.querySelector('.card').getAttribute('href')).toBe('/?system=vote%3A123')
  expect(page.querySelector('.original').href).toBe(url)
  expect(page.querySelector('img').src).toContain(code + '-' + (ig ? 400 : 360) + '.webp')
})
