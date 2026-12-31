import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { Link, MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import SeoRouteMetadata from '../components/SeoRouteMetadata';

afterEach(() => {
  vi.unstubAllEnvs();
  cleanup();
  document.title = '';
  document.head.querySelectorAll('meta[name="description"], meta[name="robots"], meta[property^="og:"], meta[name^="twitter:"], link[rel="canonical"]')
    .forEach((element) => element.remove());
});

function renderAt(pathname: string) {
  render(<MemoryRouter initialEntries={[pathname]}><SeoRouteMetadata /></MemoryRouter>);
}

describe('SeoRouteMetadata', () => {
  it('adds a single clean bill URL on load and updates it on navigation', () => {
    vi.stubEnv('VITE_SITE_IDENTITY', 'politicsgram');
    render(
      <MemoryRouter initialEntries={['/politics/bill/hr1-119/?source=feed#summary']}>
        <SeoRouteMetadata />
        <Link to="/politics/bill/hr1158-119?source=search">Next bill</Link>
      </MemoryRouter>,
    );
    function check(id: string) {
      const url = 'https://politicsgram.com/politics/bill/' + id
      const links = document.head.querySelectorAll('link[rel="canonical"]');
      expect(links).toHaveLength(1);
      expect(links[0].getAttribute('href')).toBe(url);
      expect(document.head.querySelector('meta[property="og:url"]')?.getAttribute('content')).toBe(url);
    }
    check('hr1-119');
    fireEvent.click(screen.getByText('Next bill'));
    check('hr1158-119');
  });

  it('uses the PoliticsGram brand and origin for client-side navigation', () => {
    vi.stubEnv('VITE_SITE_IDENTITY', 'politicsgram');
    renderAt('/issues/hemp-cannabis?source=feed');

    expect(document.title).toBe('Hemp & Cannabis Issue Hub | PoliticsGram');
    expect(document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]')?.href)
      .toBe('https://politicsgram.com/issues/hemp-cannabis');
    expect(document.head.querySelector<HTMLMetaElement>('meta[property="og:url"]')?.content)
      .toBe('https://politicsgram.com/issues/hemp-cannabis');
  });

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

