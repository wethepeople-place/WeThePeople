import { describe, expect, it } from 'vitest'

import { getOfficialEmbedUrl, getValidatedProvider, usesPortraitVideoFrame } from './providers'

describe('Watch provider adapters', () => {
  it.each([
    ['youtube', 'M7lc1UVf-VE', 'https://www.youtube.com/watch?v=M7lc1UVf-VE', 'youtube-nocookie.com/embed/M7lc1UVf-VE'],
    ['tiktok', '6718335390845095173', 'https://www.tiktok.com/@scout2015/video/6718335390845095173', 'tiktok.com/player/v1/6718335390845095173'],
    ['facebook', '1160066519498071', 'https://www.facebook.com/uscensusbureau/videos/1160066519498071/', 'facebook.com/plugins/video.php'],
    ['facebook', '1ALhfU2adW', 'https://www.facebook.com/share/r/1ALhfU2adW/', 'facebook.com/plugins/video.php'],
  ])('builds a supported %s autoplay embed from validated record fields', (provider, provider_video_id, canonical_url, expected) => {
    const delivery = { provider, provider_video_id, canonical_url }
    expect(getValidatedProvider(delivery)).toBe(provider)
    expect(getOfficialEmbedUrl(delivery)).toContain(expected)
    expect(getOfficialEmbedUrl(delivery)).toContain(provider === 'facebook' ? 'autoplay=true' : 'autoplay=1')
  })

  it.each([
    ['youtube', 'M7lc1UVf-VE', 'https://www.youtube.com/watch?v=M7lc1UVf-VE'],
    ['tiktok', '6718335390845095173', 'https://www.tiktok.com/@scout2015/video/6718335390845095173'],
    ['facebook', '1160066519498071', 'https://www.facebook.com/uscensusbureau/videos/1160066519498071/'],
  ])('can build a paused %s preview with the same provider adapter', (provider, provider_video_id, canonical_url) => {
    const url = getOfficialEmbedUrl({ provider, provider_video_id, canonical_url }, false)
    expect(url).toContain(provider === 'facebook' ? 'autoplay=false' : 'autoplay=0')
  })

  it('starts TikTok muted so browsers permit autoplay', () => {
    const url = getOfficialEmbedUrl({
      provider: 'tiktok',
      provider_video_id: '6718335390845095173',
      canonical_url: 'https://www.tiktok.com/@scout2015/video/6718335390845095173',
    })
    expect(url).toContain('muted=1')
    expect(url).not.toContain('mute=1')
  })

  it.each([
    ['https://www.facebook.com/reel/1381393410775584', true],
    ['https://www.facebook.com/share/r/1ALhfU2adW/', true],
    ['https://www.facebook.com/share/v/1FaBaUwmUD/', true],
    ['https://www.facebook.com/watch/?v=9988776655443322', false],
  ])('classifies the responsive frame for Facebook URL %s', (canonical_url, expected) => {
    expect(usesPortraitVideoFrame({
      provider: 'facebook',
      provider_video_id: '1FaBaUwmUD',
      canonical_url,
    })).toBe(expected)
  })

  it('preserves a portrait frame after a Facebook share video resolves to a watch URL', () => {
    expect(usesPortraitVideoFrame({
      provider: 'facebook',
      provider_video_id: '1197674469801264',
      canonical_url: 'https://www.facebook.com/watch/?v=1197674469801264',
      frame_aspect: 'portrait',
    })).toBe(true)
  })

  it.each([
    { provider: 'youtube', provider_video_id: '<script>', canonical_url: 'https://www.youtube.com/watch?v=x' },
    { provider: 'tiktok', provider_video_id: '6718335390845095173', canonical_url: 'https://evil.example/video/6718335390845095173' },
    { provider: 'facebook', provider_video_id: '1160066519498071', canonical_url: 'javascript:alert(1)' },
    { provider: 'unknown', provider_video_id: '123456789012345', canonical_url: 'https://example.com/video' },
  ])('fails closed for unsafe or unsupported metadata', (delivery) => {
    expect(getValidatedProvider(delivery)).toBeNull()
    expect(getOfficialEmbedUrl(delivery)).toBeNull()
  })
})
