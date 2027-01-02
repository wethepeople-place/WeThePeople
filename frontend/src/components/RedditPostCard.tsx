import { useEffect, useState } from 'react';
import { getApiBaseUrl } from '../api/client';
import RedditMedia, { type RedditPreview } from './RedditMedia';
import { ExternalLink } from 'lucide-react';

export function isRedditHost(host: string) {
  return ['reddit.com', 'www.reddit.com', 'old.reddit.com', 'm.reddit.com', 'redd.it', 'www.redd.it'].includes(host);
}

export function redditPostLink(body: string) {
  const candidate = body.trim().split(/\s+/).pop() || '';
  if (!candidate.startsWith('https://')) return '';
  try {
    const url = new URL(candidate);
    if (!isRedditHost(url.host) || url.username || url.password) return '';
    const valid = url.host.endsWith('redd.it')
      ? /^\/[a-z0-9]{3,16}\/?$/i
      : /^\/(?:r\/\w{1,32}\/s\/[a-z0-9]{5,64}|(?:r\/\w{1,32}\/)?comments\/[a-z0-9]{3,16}(?:\/[^/]+)?)\/?$/i;
    return valid.test(url.pathname) ? candidate : '';
  } catch { return ''; }
}



export default function RedditPostCard({ url, postId }: { url: string; postId: number }) {
  const [result, setResult] = useState<{ url: string; data: RedditPreview } | null>(null);
  const preview = result?.url === url ? result.data : null;
  const community = new URL(url).pathname.match(/^\/(r\/\w+)\//)?.[1] || preview?.community;
  useEffect(() => {
    const controller = new AbortController();
    fetch(`${getApiBaseUrl()}/discussions/${postId}/reddit-preview`, { signal: controller.signal })
      .then(response => response.ok ? response.json() : null)
      .then(data => {
        if (!controller.signal.aborted && (data?.title || data?.embedPath)) setResult({ url, data });
      })
      .catch(() => { /* The original link remains available. */ });
    return () => controller.abort();
  }, [postId, url]);

  return <div className="mt-4 block min-h-20 rounded-card border border-accent/30 bg-accent/10 p-4 [overflow-wrap:anywhere] hover:border-accent/60">
    <a href={url} target="_blank" rel="noopener noreferrer" className="block">
    <span className="flex items-center justify-between gap-2 text-sm font-bold text-accent-text">
      {community || 'Reddit post'}<ExternalLink className="h-4 w-4 shrink-0" aria-hidden="true" />
    </span>
    {preview?.title && <>
      <span className="mt-2 block text-base font-bold leading-snug text-text-1">{preview.title}</span>
      {preview.excerpt && <span className="mt-1.5 block text-sm leading-relaxed text-text-2">{preview.excerpt}</span>}
    </>}
    </a>
    {preview && <RedditMedia key={url} preview={preview} />}
    <a href={url} target="_blank" rel="noopener noreferrer" className={preview ? 'mt-3 block text-sm font-semibold text-accent-text' : 'font-semibold text-text-1'}>Open the shared post on Reddit</a>
  </div>;
}
