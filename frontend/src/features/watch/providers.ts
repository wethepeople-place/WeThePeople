export type WatchProvider = 'youtube' | 'tiktok' | 'facebook'

export type ProviderDelivery = {
  provider: string | null
  provider_video_id: string | null
  canonical_url: string
  frame_aspect?: 'landscape' | 'portrait' | null
  frame_ratio?: number | null
}

const PROVIDER_IDS: Record<WatchProvider, RegExp> = {
  youtube: /^[A-Za-z0-9_-]{11}$/,
  tiktok: /^\d{15,25}$/,
  // Facebook share URLs use opaque alphanumeric tokens (for example /share/r/1ALhfU2adW/).
  // Keep this in sync with the backend's validated Facebook ID format.
  facebook: /^[A-Za-z0-9_-]{5,100}$/,
}

const CANONICAL_HOSTS: Record<WatchProvider, Set<string>> = {
  youtube: new Set(['youtube.com', 'www.youtube.com', 'youtu.be']),
  tiktok: new Set(['tiktok.com', 'www.tiktok.com']),
  facebook: new Set(['facebook.com', 'www.facebook.com', 'fb.watch']),
}

export function getValidatedProvider(delivery: ProviderDelivery): WatchProvider | null {
  const provider = delivery.provider?.toLowerCase()
  if (provider !== 'youtube' && provider !== 'tiktok' && provider !== 'facebook') return null
  if (!delivery.provider_video_id || !PROVIDER_IDS[provider].test(delivery.provider_video_id)) return null
  try {
    const url = new URL(delivery.canonical_url)
    if (url.protocol !== 'https:' || !CANONICAL_HOSTS[provider].has(url.hostname.toLowerCase())) return null
  } catch {
    return null
  }
  return provider
}

export function getOfficialEmbedUrl(delivery: ProviderDelivery, autoplay = true): string | null {
  const provider = getValidatedProvider(delivery)
  if (!provider) return null
  const id = delivery.provider_video_id as string
  const numericAutoplay = autoplay ? '1' : '0'
  if (provider === 'youtube') {
    return `https://www.youtube-nocookie.com/embed/${id}?autoplay=${numericAutoplay}&mute=1&playsinline=1&controls=1&cc_load_policy=1`
  }
  if (provider === 'tiktok') {
    return `https://www.tiktok.com/player/v1/${id}?autoplay=${numericAutoplay}&muted=1&controls=1&progress_bar=1&play_button=1&volume_control=1&fullscreen_button=1`
  }
  return `https://www.facebook.com/plugins/video.php?href=${encodeURIComponent(delivery.canonical_url)}&show_text=false&autoplay=${autoplay ? 'true' : 'false'}`
}

export function getReportedVideoFrameRatio(delivery: ProviderDelivery): number | undefined {
  const ratio = delivery.frame_ratio
  return delivery.provider?.toLowerCase() === 'facebook' && typeof ratio === 'number' && ratio >= 0.25 && ratio <= 4
    ? ratio
    : undefined
}

export function usesPortraitVideoFrame(delivery: ProviderDelivery): boolean {
  const ratio = getReportedVideoFrameRatio(delivery)
  if (ratio !== undefined) return ratio < 1
  if (delivery.frame_aspect === 'portrait') return true
  const provider = delivery.provider?.toLowerCase()
  if (provider === 'tiktok') return true
  if (provider !== 'facebook') return false
  try {
    const parts = new URL(delivery.canonical_url).pathname.split('/').filter(Boolean)
    return parts.includes('reel')
      || (parts[0] === 'share' && (parts[1] === 'r' || parts[1] === 'v'))
  } catch {
    return false
  }
}

export function getProviderPrivacyUrl(provider: WatchProvider): string {
  if (provider === 'youtube') return 'https://policies.google.com/privacy'
  if (provider === 'tiktok') return 'https://www.tiktok.com/legal/page/us/privacy-policy/en'
  return 'https://www.facebook.com/privacy/policy/'
}

export function getProviderLabel(provider: WatchProvider): string {
  if (provider === 'youtube') return 'YouTube'
  if (provider === 'tiktok') return 'TikTok'
  return 'Facebook'
}
