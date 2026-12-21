import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import DiscussionVideoEmbed from '../components/DiscussionVideoEmbed';

describe('DiscussionVideoEmbed', () => {
  it('uses a centered portrait frame for Facebook reels', () => {
    const { container } = render(<DiscussionVideoEmbed
      title="Facebook reel"
      video={{
        provider: 'facebook',
        provider_video_id: '1381393410775584',
        canonical_url: 'https://www.facebook.com/reel/1381393410775584',
      }}
    />);

    const player = container.querySelector('[data-video-layout="portrait"]');
    expect(player).not.toBeNull();
    expect(player?.className).toContain('aspect-[9/16]');
    expect(player?.className).toContain('max-w-[28rem]');
    expect((player as HTMLElement)?.style.maxWidth).toContain('75vh');

    fireEvent.click(screen.getByRole('button', { name: 'Play video from Facebook' }));
    const frame = screen.getByTitle('Facebook reel');
    expect(frame.getAttribute('allow')).toContain('autoplay');
  });

  it('uses a landscape frame for standard Facebook watch videos', () => {
    const { container } = render(<DiscussionVideoEmbed
      title="Facebook video"
      video={{
        provider: 'facebook',
        provider_video_id: '9988776655443322',
        canonical_url: 'https://www.facebook.com/watch/?v=9988776655443322',
      }}
    />);

    const player = container.querySelector('[data-video-layout="landscape"]');
    expect(player).not.toBeNull();
    expect(player?.className).toContain('aspect-video');
  });

  it('uses a centered portrait frame for Facebook share videos', () => {
    const { container } = render(<DiscussionVideoEmbed
      title="Facebook shared video"
      video={{
        provider: 'facebook',
        provider_video_id: '1FaBaUwmUD',
        canonical_url: 'https://www.facebook.com/share/v/1FaBaUwmUD/?mibextid=wwXIfr',
      }}
    />);

    const player = container.querySelector('[data-video-layout="portrait"]');
    expect(player).not.toBeNull();
    expect(player?.className).toContain('aspect-[9/16]');
  });

  it('keeps standard videos in a landscape frame', () => {
    const { container } = render(<DiscussionVideoEmbed
      title="YouTube video"
      video={{
        provider: 'youtube',
        provider_video_id: 'dQw4w9WgXcQ',
        canonical_url: 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
      }}
    />);

    const player = container.querySelector('[data-video-layout="landscape"]');
    expect(player).not.toBeNull();
    expect(player?.className).toContain('aspect-video');
  });

  it('renders TikTok photo posts in the official image-post player', () => {
    const url = 'https://www.tiktok.com/@al_pachinohimselff/photo/7717984928373165333';
    const { container } = render(<DiscussionVideoEmbed
      title="TikTok photo post"
      video={{ provider: 'tiktok', provider_video_id: '7717984928373165333', canonical_url: url }}
    />);

    const frame = screen.getByTitle('TikTok photo post');
    expect(frame.getAttribute('src')).toContain('/player/v1/7717984928373165333');
    expect(frame.getAttribute('src')).toContain('description=1');
    expect(container.querySelector('[data-social-post="tiktok-photo"]')).not.toBeNull();
    const link = screen.getByRole('link', { name: /Open the photo post on TikTok/ });
    expect(link.getAttribute('href')).toBe(url);
    expect(screen.queryByRole('button', { name: /Play video/ })).toBeNull();
  });
});

