import { runInNewContext } from 'node:vm'
import { expect, it } from 'vitest'
import { instagramGallery, instagramPosts, instagramRedirects, instagramLinkHandler } from '../scripts/instagram-gallery.mjs'
import identities from '../site-identities.json'

function resolveSlug(slug) {
  const mod = {}
  runInNewContext(instagramLinkHandler(), { module: mod })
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
  const page = new DOMParser().parseFromString(instagramGallery(identities.politicsgram, String), 'text/html')
  expect(page.querySelector('meta[name="robots"]').content).toBe('noindex,nofollow')
  expect(page.querySelectorAll('article')).toHaveLength(instagramPosts.length)
  expect(new Set(instagramPosts.map(item => item.slug)).size).toBe(instagramPosts.length)
  for (const post of instagramPosts) {
    const article = page.querySelector(`a[href="https://www.instagram.com/p/${post.post}/"]`).closest('article')
    const target = '/?system=' + encodeURIComponent(post.event)
    expect(article.querySelector('.card').getAttribute('href')).toBe(target)
    expect(article.querySelector('img').src).toBe('https://api.politicsgram.com/feed/government/' + encodeURIComponent(post.event) + '/instagram.jpg')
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
