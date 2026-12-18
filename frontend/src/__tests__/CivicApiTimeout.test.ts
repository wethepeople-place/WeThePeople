import { afterEach, expect, it, vi } from 'vitest';

import { createAgendaProposal } from '../api/civic';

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
