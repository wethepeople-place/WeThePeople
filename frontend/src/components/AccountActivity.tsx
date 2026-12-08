import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { getApiBaseUrl } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import './AccountActivity.css';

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

type ActivityFilter =
  | 'all'
  | 'posts'
  | 'forecasts'
  | 'votes'
  | 'likes'
  | 'saves'
  | 'comments'
  | 'follows';

const FILTERS: Array<{ id: ActivityFilter; label: string }> = [
  { id: 'all', label: 'All' },
  { id: 'posts', label: 'Posts' },
  { id: 'forecasts', label: 'Forecasts' },
  { id: 'votes', label: 'Votes' },
  { id: 'likes', label: 'Likes' },
  { id: 'saves', label: 'Saves' },
  { id: 'comments', label: 'Comments' },
  { id: 'follows', label: 'Follows' },
];

const FILTER_ICONS: Record<Exclude<ActivityFilter, 'all'>, string> = {
  posts: 'P',
  forecasts: '?',
  votes: 'V',
  likes: '+',
  saves: 'S',
  comments: 'C',
  follows: 'F',
};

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

function activityKind(item: Activity): Exclude<ActivityFilter, 'all'> {
  const action = item.action.toLowerCase();
  if (action.includes('voted')) return 'votes';
  if (action.includes('submitted forecast')) return 'forecasts';
  if (action.includes('comment')) return 'comments';
  if (action.includes('saved')) return 'saves';
  if (action.includes('liked') || action.includes('disliked') || action.includes('insightful')) return 'likes';
  if (action.includes('follow')) return 'follows';
  if (action.includes('post')) return 'posts';
  if (item.section === 'forecasts') return 'forecasts';
  if (item.section === 'follows') return 'follows';
  if (item.section === 'videos') return 'saves';
  return 'posts';
}

function dateKey(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return 'unknown';
  return `${date.getFullYear()}-${date.getMonth()}-${date.getDate()}`;
}

function dateHeading(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return 'Earlier';
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const itemDay = new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
  const dayDifference = Math.round((today - itemDay) / 86_400_000);
  if (dayDifference === 0) return `Today · ${date.toLocaleDateString(undefined, { month: 'short', day: '2-digit', year: 'numeric' })}`;
  if (dayDifference === 1) return `Yesterday · ${date.toLocaleDateString(undefined, { month: 'short', day: '2-digit', year: 'numeric' })}`;
  return date.toLocaleDateString(undefined, { month: 'long', day: 'numeric', year: 'numeric' });
}

function activityTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });
}

export default function AccountActivity() {
  const { authedFetch } = useAuth();
  const [items, setItems] = useState<Activity[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [offset, setOffset] = useState(0);
  const [retry, setRetry] = useState(0);
  const [filter, setFilter] = useState<ActivityFilter>('all');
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

  const counts = useMemo(() => ({
    posts: items.filter(item => activityKind(item) === 'posts').length,
    votes: items.filter(item => activityKind(item) === 'votes').length,
    saves: items.filter(item => activityKind(item) === 'saves').length,
    follows: items.filter(item => activityKind(item) === 'follows').length,
  }), [items]);

  const filteredItems = useMemo(
    () => filter === 'all' ? items : items.filter(item => activityKind(item) === filter),
    [filter, items],
  );

  const groups = useMemo(() => {
    const grouped: Array<{ key: string; label: string; items: Activity[] }> = [];
    filteredItems.forEach(item => {
      const key = dateKey(item.occurred_at);
      const latest = grouped[grouped.length - 1];
      if (!latest || latest.key !== key) {
        grouped.push({ key, label: dateHeading(item.occurred_at), items: [item] });
      } else {
        latest.items.push(item);
      }
    });
    return grouped;
  }, [filteredItems]);

  return (
    <div className="account-activity">
      <div className="account-activity__privacy" role="note">
        <span className="account-activity__privacy-icon" aria-hidden="true">▣</span>
        <span><strong>Private to you</strong> — your activity log is hidden from public view.</span>
      </div>

      <section className="account-activity__summary" aria-label="Loaded activity summary">
        <div className="account-activity__metrics">
          <div><strong>{counts.posts}</strong><span>Posts</span></div>
          <div><strong>{counts.votes}</strong><span>Votes</span></div>
          <div><strong>{counts.saves}</strong><span>Saved</span></div>
          <div><strong>{counts.follows}</strong><span>Follows</span></div>
        </div>
        <Link to="/saved" className="account-activity__saved-link">
          <span aria-hidden="true">▣</span> Saved videos
        </Link>
      </section>

      <section className="account-activity__filters" aria-labelledby="activity-filter-heading">
        <h2 id="activity-filter-heading">Filter activity</h2>
        <div className="account-activity__filter-grid" role="group" aria-label="Filter activity by type">
          {FILTERS.map(option => (
            <button
              key={option.id}
              type="button"
              aria-pressed={filter === option.id}
              className={filter === option.id ? 'is-active' : ''}
              onClick={() => setFilter(option.id)}
            >
              {option.label}
            </button>
          ))}
        </div>
      </section>

      {status === 'loading' && items.length === 0 && (
        <div className="account-activity__state" role="status">Loading your activity…</div>
      )}

      {status === 'error' && (
        <div className="account-activity__state" role="alert">
          <strong>Unable to load activity.</strong>
          <button type="button" onClick={() => {
            setStatus('loading');
            setRetry(value => value + 1);
          }}>Try again</button>
        </div>
      )}

      {status === 'ready' && items.length === 0 && (
        <div className="account-activity__state">
          <strong>No recorded activity yet.</strong>
          <span>Your posts, forecast votes, saves, comments, follows, and promise reviews will appear here.</span>
        </div>
      )}

      {status === 'ready' && items.length > 0 && filteredItems.length === 0 && (
        <div className="account-activity__state">
          <strong>No {FILTERS.find(option => option.id === filter)?.label.toLowerCase()} in the loaded activity.</strong>
          <button type="button" onClick={() => setFilter('all')}>Show all activity</button>
        </div>
      )}

      <div className="account-activity__feed">
        {groups.map(group => (
          <section key={group.key} className="account-activity__group" aria-label={group.label}>
            <h2>{group.label}</h2>
            <div className="account-activity__group-list">
              {group.items.map(item => {
                const kind = activityKind(item);
                return (
                  <Link
                    key={item.source + ':' + item.id}
                    to={activityUrl(item)}
                    className="account-activity__item"
                  >
                    <span className="account-activity__item-icon" aria-hidden="true">
                      {FILTER_ICONS[kind]}
                    </span>
                    <span className="account-activity__item-copy">
                      <span className="account-activity__item-topline">
                        <strong>{item.action}</strong>
                        <time dateTime={item.occurred_at}>{activityTime(item.occurred_at)}</time>
                      </span>
                      <span className="account-activity__item-title">{item.label}</span>
                      {item.detail && <span className="account-activity__item-detail">{item.detail}</span>}
                    </span>
                  </Link>
                );
              })}
            </div>
          </section>
        ))}
      </div>

      {status === 'ready' && hasMore && (
        <button type="button" className="account-activity__more" onClick={() => {
          setStatus('loading');
          setOffset(items.length);
        }}>Load more activity</button>
      )}
    </div>
  );
}
