(async () => {
  const grid = document.querySelector('.grid')
  const platform = grid.dataset.platform
  const ig = platform === 'instagram'
  const base = 'https://api.politicsgram.com/social-gallery/' + platform
  const response = await fetch(base + '.json', { credentials: 'omit' })
  if (!response.ok) return
  const rows = await response.json()
  const template = grid.querySelector('article')
  const seen = new Set([...grid.querySelectorAll('.card')].map(a => a.getAttribute('href')))
  const cards = document.createDocumentFragment()
  for (const { event, code, url, title } of rows) {
    const href = '/?system=' + encodeURIComponent(event)
    const pattern = ig
      ? /^https:\/\/(?:www\.)?instagram\.com\/(?:politicsgramapp\/)?p\/([\w-]+)\/?$/
      : /^https:\/\/(?:www\.)?tiktok\.com\/@politicsgram\/(?:photo|video)\/(\d+)\/?$/
    if (!event || !code || !title || seen.has(href) || pattern.exec(url)?.[1] !== code) continue
    seen.add(href)
    const card = template.cloneNode(true)
    card.querySelector('.card').href = href
    card.querySelector('h2').textContent = title
    card.querySelector('.caption p')?.remove()
    card.querySelector('.caption span').firstChild.textContent = 'Read the update '
    const original = card.querySelector('.original')
    original.href = url
    original.setAttribute('aria-label', 'View ' + title + ' on ' + (ig ? 'Instagram' : 'TikTok'))
    const img = card.querySelector('img')
    const widths = ig ? [400, 600, 800] : [360, 540, 720]
    const source = width => base + '-' + code + '-' + width + '.webp'
    img.alt = title
    if (cards.childElementCount >= 2) {
      img.removeAttribute('fetchpriority')
      img.loading = 'lazy'
    }
    img.srcset = widths.map(w => source(w) + ' ' + w + 'w').join(', ')
    img.src = source(widths[0])
    cards.append(card)
  }
  grid.prepend(cards)
})().catch(() => { /* Keep the static pilot posts usable offline. */ })
