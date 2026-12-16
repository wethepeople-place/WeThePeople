import { render, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import XPostEmbed, { getXStatusId } from '../components/XPostEmbed';

describe('XPostEmbed', () => {
  afterEach(() => { delete window.twttr; });

  it('accepts direct X and legacy Twitter status URLs only', () => {
    expect(getXStatusId('https://x.com/bennyjohnson/status/2131205179735515298?a=test')).toBe('2131205179735515298');
    expect(getXStatusId('https://twitter.com/OpenWeThePeople/status/1234567890')).toBe('1234567890');
    expect(getXStatusId('https://evil.example/bennyjohnson/status/2131205179735515298')).toBeNull();
    expect(getXStatusId('javascript:alert(1)')).toBeNull();
  });

  it('renders the official widget and permits provider-controlled autoplay', async () => {
    const createTweet = vi.fn(async (_id: string, host: HTMLElement) => {
      const iframe = document.createElement('iframe');
      host.appendChild(iframe);
      return iframe;
    });
    window.twttr = { widgets: { createTweet } };

    const { getByRole, getByLabelText, container } = render(<XPostEmbed
      canonicalUrl="https://x.com/bennyjohnson/status/2131205179735515298?a=test"
      title="X post shared by Civic neighbor"
    />);

    expect(getByLabelText('X post shared by Civic neighbor').getAttribute('aria-busy')).toBe('true');
    expect(getByLabelText('X post shared by Civic neighbor').className).toContain('min-h-[18rem]');
    await waitFor(() => expect(createTweet).toHaveBeenCalledWith('2131205179735515298', expect.any(HTMLElement), {
      align: 'center', conversation: 'none', dnt: true, theme: 'light',
    }));
    await waitFor(() => expect(getByLabelText('X post shared by Civic neighbor').getAttribute('aria-busy')).toBe('false'));
    expect(getByLabelText('X post shared by Civic neighbor').className).not.toContain('min-h-');
    const iframe = container.querySelector('iframe');
    expect(iframe?.getAttribute('allow')).toContain('autoplay');
    expect(iframe?.getAttribute('title')).toBe('X post shared by Civic neighbor');
    expect(getByRole('link', { name: /Open the shared post on X/ }).getAttribute('href')).toContain('x.com/bennyjohnson/status/2131205179735515298');
  });
});

