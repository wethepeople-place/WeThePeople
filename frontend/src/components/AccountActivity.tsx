import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { getApiBaseUrl } from '../api/client';
import { useAuth } from '../contexts/AuthContext';

interface Activity {
  source: string;
  id: number;
  action: string;
  target: string;
  label: string;
  section: 'videos' | 'discuss' | 'forecasts' | 'follows' | 'promises';
  occurred_at: string;
  detail: string | null;
}

function activityUrl(item: Activity): string {
  const target = encodeURIComponent(item.target);
  switch (item.section) {
    case 'videos': return '/videos/' + target;
    case 'discuss': return '/discuss/' + target;
    case 'promises': return '/promises/' + target;
    case 'forecasts': return '/forecasts';
    case 'follows': return '/account?tab=follows';
  }
}

export default function AccountActivity() {
  const { authedFetch } = useAuth();
  const [items, setItems] = useState<Activity[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [offset, setOffset] = useState(0);
  const [retry, setRetry] = useState(0);
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading');

  useEffect(() => {
    const controller = new AbortController();
    async function loadActivity() {
      try {
        const response = await authedFetch(
          getApiBaseUrl() + '/auth/activity?offset=' + offset,
          { signal: controller.signal },
        );
        if (!response.ok) throw new Error('Activity request failed');
        const page: { items: Activity[]; has_more: boolean } = await response.json();
        if (controller.signal.aborted) return;
        setItems(previous => offset === 0 ? page.items : [...previous, ...page.items]);
        setHasMore(page.has_more);
        setStatus('ready');
      } catch {
        if (!controller.signal.aborted) setStatus('error');
      }
    }
    void loadActivity();
    return () => controller.abort();
  }, [authedFetch, offset, retry]);

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-bold">My activity</h2>
        <Link to="/saved" className="underline">Saved videos</Link>
      </div>
      <p className="mb-4 text-sm text-[var(--color-text-2)]">Only you can see this list of your recorded activity.</p>
      <ul className="divide-y divide-[var(--color-border)]">
        {items.map(item => (
          <li key={item.source + ':' + item.id} className="py-3">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <span className="font-semibold">{item.action}</span>
              <time dateTime={item.occurred_at} className="text-xs text-[var(--color-text-2)]">
                {new Date(item.occurred_at).toLocaleDateString()}
              </time>
            </div>
            <Link to={activityUrl(item)} className="break-words underline">{item.label}</Link>
            {item.detail && <span className="ml-2 text-sm">{item.detail}</span>}
          </li>
        ))}
      </ul>
      {status === 'loading' && <p role="status">Loading activity…</p>}
      {status === 'ready' && items.length === 0 && <p>No recorded activity yet.</p>}
      {status === 'error' && (
        <div role="alert">
          <p>Unable to load activity.</p>
          <button type="button" className="underline" onClick={() => {
            setStatus('loading');
            setRetry(value => value + 1);
          }}>Try again</button>
        </div>
      )}
      {status === 'ready' && hasMore && (
        <button type="button" className="mt-4 underline" onClick={() => {
          setStatus('loading');
          setOffset(items.length);
        }}>View more</button>
      )}
    </>
  );
}
