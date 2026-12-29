import { expect, it } from 'vitest'
import { instagramGallery, instagramPosts, instagramRedirects } from '../scripts/instagram-gallery.mjs'
import identities from '../site-identities.json'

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
    expect(instagramRedirects().find(rule => rule.source === '/instagram/' + post.slug).destination).toBe(target)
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
