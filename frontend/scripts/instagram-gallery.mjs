// After publication, run instagram-thumbnails.py with the post ID and original JPEG.
// Add the confirmed post here, newest first.
export const instagramPosts = [
  {
    slug: 'create-ai',
    event: 'bill-action:309c32e64b0608bca7f222998573c3b3a0fd1ae13389fb9adfcb873f0d15a063',
    title: 'CREATE AI Act',
    action: 'Read the bill update',
    alt: 'H.R. 2385 passed the House and went to the Senate Commerce Committee.',
    post: 'DhhYag7vsk2',
  },
  {
    slug: 'farm-bill',
    event: 'roll-call:119:2:senate:317',
    title: 'Farm bill vote',
    action: 'See how senators voted',
    alt: 'The Senate passed H.R. 11270 with 88 yeas, 9 nays and 3 not voting.',
    post: 'DhhP6RVvV_R',
  },
]

// The profile URL can identify a bio visit, but does not carry a post ID.
// Never replace a direct link to a specific feed item with the gallery.
export function instagramRedirects() {
  return [
    {
      source: '/',
      has: [
        { type: 'query', key: 'utm_source', value: 'ig' },
        { type: 'query', key: 'utm_content', value: 'link_in_bio' },
      ],
      missing: ['system', 'post', 'video', 'code', 'token'].map(key => ({ type: 'query', key })),
      destination: '/instagram',
      permanent: false,
    },
  ]
}
