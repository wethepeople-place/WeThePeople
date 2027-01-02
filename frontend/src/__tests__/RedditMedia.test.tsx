import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import RedditMedia from '../components/RedditMedia';

afterEach(cleanup);

it('advances by button and swipe and skips unavailable images', () => {
  render(<RedditMedia preview={{ images: ['one.jpg', 'two.jpg', 'three.jpg'] }} />);
  const image = () => screen.getByRole('img').getAttribute('src');
  expect(image()).toBe('one.jpg');
  fireEvent.click(screen.getByRole('button', { name: 'Next image' }));
  expect(image()).toBe('two.jpg');
  const group = screen.getByRole('group');
  fireEvent.touchStart(group, { touches: [{ clientX: 170, clientY: 80 }] });
  fireEvent.touchEnd(group, { changedTouches: [{ clientX: 50, clientY: 85 }] });
  expect(image()).toBe('three.jpg');
  fireEvent.error(screen.getByRole('img'));
  expect(image()).toBe('two.jpg');
  fireEvent.click(screen.getByRole('button', { name: 'Previous image' }));
  expect(image()).toBe('one.jpg');
});

it('waits for a click, then offers the official embed after playback fails', () => {
  const { container } = render(<RedditMedia preview={{ video: true, mp4: 'https://v.redd.it/test/clip.mp4', embedPath: '/r/test/comments/abc/title/' }} />);
  expect(container.querySelector('video,iframe')).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Play video' }));
  expect(container.querySelector('video')?.controls).toBe(true);
  fireEvent.error(container.querySelector('video')!);
  fireEvent.click(screen.getByRole('button', { name: 'Load Reddit preview' }));
  expect(container.querySelector('iframe')?.src).toContain('https://embed.reddit.com/r/test/comments/abc/title/');
  fireEvent.click(screen.getByRole('button', { name: 'Close Reddit preview' }));
  expect(container.querySelector('iframe')).toBeNull();
});
