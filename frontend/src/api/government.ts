import { getAccessToken } from './browserSession';
import { getApiBaseUrl } from './client'

async function governmentApiFetch<T>(path: string, options?: { method?: string; body?: unknown; cache?: RequestCache }): Promise<T> {
  const base = getApiBaseUrl()
  const token = getAccessToken()
  const origin = typeof window !== 'undefined' ? window.location.origin : 'http://localhost'
  const response = await fetch(new URL(`${base}${path}`, origin).toString(), {
    method: options?.method || 'GET',
    cache: options?.cache,
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    ...(options?.body ? { body: JSON.stringify(options.body) } : {}),
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => ({ detail: response.statusText }))
    throw new Error(payload.detail || response.statusText)
  }
  return response.json() as Promise<T>
}

export type GovernmentOfficial = {
  id: string
  display_name: string
  title: string
  party: string | null
  group: 'statewide' | 'state_legislature' | 'county_city' | 'school' | 'other'
  government_level: 'state' | 'local' | 'other'
  district: { type: string; id: string | null; label: string | null; city: string | null; state: string | null }
  contacts: { phone: string | null; email: string | null; contact_url: string | null; office_url: string | null }
  photo_url: string | null
  term: { valid_from: string | null; valid_to: string | null }
  is_appointed: boolean
  source: { name: string; url: string; last_updated: string | null }
}

export type GovernmentLookup = {
  jurisdiction: { state: string; zip_code: string }
  officials: GovernmentOfficial[]
  groups: Record<GovernmentOfficial['group'], GovernmentOfficial[]>
  districts: Record<string, unknown>
  coverage: { status: 'available' | 'stale'; provider: string; notes: string[] }
  cache: { hit: boolean; stale?: boolean; expires_at: string }
  privacy: { raw_address_stored: false; raw_address_logged: false; address_hash_stored: true }
  source: { name: string; url: string }
}

export type GovernmentLookupStatus = {
  provider: string
  enabled: boolean
  configured: boolean
  daily_credit_limit: number
  paid_lookups_today: number
  remaining_today: number
  cache_days: number
  privacy: { raw_address_stored: false; address_loggable: false }
}

export function fetchGovernmentLookupStatus() {
  return governmentApiFetch<GovernmentLookupStatus>('/lookup/address/status', { cache: 'no-store' })
}

export function lookupGovernmentByAddress(address: { street: string; city: string; state: string; zip_code: string }) {
  return governmentApiFetch<GovernmentLookup>('/lookup/address', { method: 'POST', body: address, cache: 'no-store' })
}
