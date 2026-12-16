import { useEffect, useRef, useState } from 'react';
import { ExternalLink } from 'lucide-react';

type XWidgetOptions = {
  align: 'center';
  conversation: 'none';
  dnt: true;
  theme: 'dark' | 'light';
};

type XWidgets = {
  createTweet: (statusId: string, host: HTMLElement, options: XWidgetOptions) => Promise<HTMLElement | undefined>;
};

declare global {
  interface Window {
    twttr?: { widgets?: XWidgets };
  }
}

const SCRIPT_ID = 'x-widgets-script';
let widgetsPromise: Promise<XWidgets> | null = null;

function loadXWidgets(): Promise<XWidgets> {
  if (window.twttr?.widgets) return Promise.resolve(window.twttr.widgets);
  if (widgetsPromise) return widgetsPromise;

  widgetsPromise = new Promise((resolve, reject) => {
    const finish = () => window.twttr?.widgets
      ? resolve(window.twttr.widgets)
      : reject(new Error('X embed API unavailable'));
    const fail = () => reject(new Error('X embed API failed to load'));
    const existing = document.getElementById(SCRIPT_ID) as HTMLScriptElement | null;
    if (existing) {
      existing.addEventListener('load', finish, { once: true });
      existing.addEventListener('error', fail, { once: true });
      return;
    }

    const script = document.createElement('script');
    script.id = SCRIPT_ID;
    script.async = true;
    script.src = 'https://platform.twitter.com/widgets.js';
    script.addEventListener('load', finish, { once: true });
    script.addEventListener('error', fail, { once: true });
    document.body.appendChild(script);
  });
  const pending = widgetsPromise;
  void pending.catch(() => { if (widgetsPromise === pending) widgetsPromise = null; });
  return widgetsPromise;
}

export function getXStatusId(rawUrl: string): string | null {
  try {
    const url = new URL(rawUrl);
    const host = url.hostname.toLowerCase();
    const parts = url.pathname.split('/').filter(Boolean);
    if (url.protocol !== 'https:' || !['x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'].includes(host)) return null;
    if (parts.length !== 3 || parts[1].toLowerCase() !== 'status' || !/^[A-Za-z0-9_]{1,15}$/.test(parts[0])) return null;
    return /^[0-9]{5,30}$/.test(parts[2]) ? parts[2] : null;
  } catch {
    return null;
  }
}

export default function XPostEmbed({ canonicalUrl, title }: { canonicalUrl: string; title: string }) {
  const hostRef = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const statusId = getXStatusId(canonicalUrl);

  useEffect(() => {
    if (!statusId || !hostRef.current) {
      setFailed(true);
      return;
    }
    let cancelled = false;
    const host = hostRef.current;
    host.replaceChildren();
    setFailed(false);
    setLoaded(false);

    void loadXWidgets().then((widgets) => widgets.createTweet(statusId, host, {
      align: 'center',
      conversation: 'none',
      dnt: true,
      theme: document.documentElement.classList.contains('dark') ? 'dark' : 'light',
    })).then((embed) => {
      if (cancelled) return;
      if (!embed) throw new Error('X post unavailable');
      const frame = host.querySelector('iframe');
      if (frame) {
        frame.setAttribute('allow', 'autoplay; encrypted-media; picture-in-picture; web-share');
        frame.setAttribute('title', title);
      }
      setLoaded(true);
    }).catch(() => {
      if (!cancelled) {
        setLoaded(false);
        setFailed(true);
      }
    });

    return () => {
      cancelled = true;
      host.replaceChildren();
    };
  }, [statusId, title]);

  return <div className="mt-4 overflow-hidden rounded-card border border-border bg-surface">
    <div className={`relative mx-auto max-w-[550px] [overflow-anchor:none] ${!loaded && !failed ? 'min-h-[18rem]' : ''}`}>
      <div ref={hostRef} className={failed ? 'hidden' : !loaded ? 'min-h-[18rem]' : ''} aria-label={title} aria-busy={!loaded && !failed} />
      {!loaded && !failed && <div className="pointer-events-none absolute inset-0 grid place-items-center bg-surface px-5 text-center text-sm font-semibold text-text-2" aria-hidden="true">
        Loading X post.
      </div>}
    </div>
    {failed && <div className="px-5 pt-5 text-sm text-text-2">This X post could not be loaded here.</div>}
    <a className="flex min-h-12 items-center justify-center gap-2 border-t border-border px-4 text-sm font-semibold text-accent-text hover:underline" href={canonicalUrl} target="_blank" rel="noopener noreferrer">
      Open the shared post on X <ExternalLink className="h-4 w-4" aria-hidden="true" />
    </a>
  </div>;
}

