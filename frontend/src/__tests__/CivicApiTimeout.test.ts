import { afterEach, expect, it, vi } from 'vitest';

import { createAgendaProposal, fetchPetitions } from '../api/civic';

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  localStorage.clear();
});

it('ends a stalled agenda proposal request instead of leaving the composer spinning', async () => {
  vi.useFakeTimers();
  vi.stubGlobal('fetch', vi.fn((_url: string, init?: RequestInit) => new Promise<Response>((_resolve, reject) => {
    init?.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true });
  })));

  const request = createAgendaProposal({
    title: 'Quality of Life',
    summary: 'Community agenda topic: Quality of Life.',
    source_post_id: 42,
  });

  const rejection = expect(request).rejects.toThrow('The request timed out. Please try again.');
  await vi.advanceTimersByTimeAsync(30_000);
  await rejection;
});

it('retries a stalled petition search once within the original 30 seconds', async () => {
  vi.useFakeTimers();
  const fetchMock = vi.fn((_url: string, init?: RequestInit) => new Promise<Response>((_resolve, reject) => {
    init?.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true });
  }));
  vi.stubGlobal('fetch', fetchMock);
  const rejection = expect(fetchPetitions({ q: 'Climate & Environment' })).rejects.toThrow('timed out');
  await vi.advanceTimersByTimeAsync(10_000);
  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(fetchMock.mock.calls[1][0]).toBe(fetchMock.mock.calls[0][0]);
  await vi.advanceTimersByTimeAsync(20_000);
  await rejection;
  expect(fetchMock).toHaveBeenCalledTimes(2);
});
