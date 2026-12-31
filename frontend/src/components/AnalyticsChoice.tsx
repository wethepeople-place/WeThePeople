import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'

const id = 'G-K7NRHTG2FQ'
const key = 'pg.analytics.v1'
const disabled = 'ga-disable-G-K7NRHTG2FQ'
const host = window as Window & { dataLayer?: unknown[]; [disabled]?: boolean }
const sections = new Set(['politics','issues','government','jobs','courts','discuss','watch','search','elections','proposals','agenda','act','promises','forecasts','influence','sectors','about','privacy','terms','health','finance','energy','defense','tech'])

function choice() {
  try {
    const value = localStorage.getItem(key)
    if (value === 'yes' || value === 'no') return value
  } catch { return 'no' }
  return null
}

function tag(..._args: unknown[]) {
  ;(host.dataLayer ??= []).push(arguments)
}

function stop() {
  host[disabled] = true
  for (const part of document.cookie.split(';')) {
    const name = part.trim().split('=')[0]
    if (name === '_ga' || name === '_ga_K7NRHTG2FQ') {
      for (const domain of ['', '; Domain=politicsgram.com']) {
        document.cookie = name + '=; Max-Age=0; Path=/' + domain
      }
    }
  }
}

function measure(path: string) {
  const section = path.split('/')[1]
  if (section && !sections.has(section)) return
  const page = {
    page_location: 'https://politicsgram.com/' + section,
    page_title: section || 'Feed',
    page_referrer: /^https?:/.test(document.referrer) ? new URL(document.referrer).origin + '/' : '',
  }
  host[disabled] = false
  if (!document.getElementById('pg-ga')) {
    tag('consent', 'default', { analytics_storage: 'granted', ad_storage: 'denied',
      ad_user_data: 'denied', ad_personalization: 'denied' })
    // The Google container also configures this destination on gtm.js.
    // Set defaults and configure it before that trigger to avoid a raw automatic view.
    const defaults = { ...page, send_page_view: false, allow_google_signals: false,
      allow_ad_personalization_signals: false, cookie_expires: 60 * 60 * 24 * 90 }
    tag('set', defaults)
    tag('config', id, defaults)
    tag('js', new Date())
    const script = document.createElement('script')
    script.id = 'pg-ga'
    script.async = true
    script.referrerPolicy = 'no-referrer'
    script.src = 'https://www.googletagmanager.com/gtag/js?id=' + id
    document.head.append(script)
  }
  tag('set', page)
  tag('event', 'page_view', page)
}

export default function AnalyticsChoice() {
  const { pathname, search } = useLocation()
  const [value, setValue] = useState(choice)
  const [failed, setFailed] = useState(false)
  const privacy = pathname === '/privacy' || pathname === '/privacy/'
  const active = import.meta.env.VITE_SITE_IDENTITY === 'politicsgram'
    && ['politicsgram.com','www.politicsgram.com'].includes(location.hostname)
    && window.top === window && new URLSearchParams(search).get('embed') !== '1'

  useEffect(() => {
    if (!active) return
    function sync() {
      const next = choice()
      if (next !== 'yes') stop()
      setValue(next)
    }
    window.addEventListener('storage', sync)
    window.addEventListener('pageshow', sync)
    return () => {
      window.removeEventListener('storage', sync)
      window.removeEventListener('pageshow', sync)
    }
  }, [active])

  useEffect(() => {
    if (!active || value !== 'yes') return
    // Cancel the first effect on StrictMode remounts and immediate redirects.
    const timer = setTimeout(() => { if (choice() === 'yes') measure(pathname) }, 0)
    return () => clearTimeout(timer)
  }, [active, value, pathname])

  function choose(next: 'yes' | 'no') {
    if (next === 'no') stop()
    try { localStorage.setItem(key, next) }
    catch { setFailed(true); return }
    setValue(next)
    setOpened(false)
    if (value === 'yes' && next === 'no') location.reload()
  }

  const [opened, setOpened] = useState(false)
  useEffect(() => {
    setOpened(false)
    const show = () => setOpened(true)
    window.addEventListener('pg:analytics-settings', show)
    return () => window.removeEventListener('pg:analytics-settings', show)
  }, [pathname])
  if (!active || (privacy ? !opened : value !== null)) return null
  return (
    <aside aria-label="Analytics preferences" className="fixed bottom-24 left-4 right-4 z-[100] max-w-sm rounded-2xl border border-slate-200 bg-white p-4 text-sm text-slate-900 shadow-xl sm:bottom-5 sm:left-auto sm:right-5">
      <strong>Optional analytics{value && (value === 'yes' ? ' (on)' : ' (off)')}</strong>
      <p className="my-2">May we use Google Analytics cookies to count visitors and see which sections people use? You can change your choice in our <a className="underline" href="/privacy#cookies">privacy policy</a>.</p>
      {failed && <p role="alert">Your browser blocked saving this choice.</p>}
      <div className="flex gap-2">
        <button className="flex-1 rounded-lg bg-slate-100 py-2 font-semibold" onClick={() => choose('no')}>Decline</button>
        <button className="flex-1 rounded-lg bg-slate-100 py-2 font-semibold" onClick={() => choose('yes')}>Allow analytics</button>
        {privacy && <button className="px-2" onClick={() => setOpened(false)}>Close</button>}
      </div>
    </aside>
  )
}
