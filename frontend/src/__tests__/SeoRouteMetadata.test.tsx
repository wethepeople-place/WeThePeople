import { cleanup, render } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it } from 'vitest';

import SeoRouteMetadata from '../components/SeoRouteMetadata';

afterEach(() => {
  cleanup();
  document.title = '';
  document.head.querySelectorAll('meta[name="description"], meta[name="robots"], meta[property^="og:"], meta[name^="twitter:"], link[rel="canonical"]')
    .forEach((element) => element.remove());
});

function renderAt(pathname: string) {
  render(<MemoryRouter initialEntries={[pathname]}><SeoRouteMetadata /></MemoryRouter>);
}

describe('SeoRouteMetadata', () => {
  it('publishes a route-specific canonical and metadata for issue pages', () => {
    renderAt('/issues/hemp-cannabis');

    expect(document.title).toBe('Hemp & Cannabis Issue Hub | WeThePeople');
    expect(document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]')?.href)
      .toBe('https://wethepeople.place/issues/hemp-cannabis');
    expect(document.head.querySelector<HTMLMetaElement>('meta[property="og:url"]')?.content)
      .toBe('https://wethepeople.place/issues/hemp-cannabis');
    expect(document.head.querySelector<HTMLMetaElement>('meta[name="robots"]')?.content)
      .toContain('index,follow');
  });

  it('canonicalizes legacy video routes to the public watch route', () => {
    renderAt('/videos/community-42');

    expect(document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]')?.href)
      .toBe('https://wethepeople.place/watch/community-42');
  });

  it('keeps private account and authentication pages out of search results', () => {
    renderAt('/login/');

    expect(document.title).toBe('Log In | WeThePeople');
    expect(document.head.querySelector<HTMLMetaElement>('meta[name="robots"]')?.content)
      .toBe('noindex,nofollow');
    expect(document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]')?.href)
      .toBe('https://wethepeople.place/login');
  });
});

