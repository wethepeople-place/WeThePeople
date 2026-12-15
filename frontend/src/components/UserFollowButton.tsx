import { Loader2, UserRoundCheck, UserRoundPlus } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';

import { getDiscussionUserFollow, setDiscussionUserFollow } from '../api/civic';
import { useAuth } from '../contexts/AuthContext';

type Props = {
  userId: number;
  displayName: string;
};

const followState = new Map<string, { following: boolean; updatedAt: number }>();
const followRequests = new Map<string, Promise<boolean>>();
const followListeners = new Map<string, Set<(following: boolean) => void>>();
const FOLLOW_CACHE_MS = 5_000;

function keyFor(viewerId: number, userId: number) {
  return `${viewerId}:${userId}`;
}

function loadFollowState(key: string, userId: number) {
  const existing = followRequests.get(key);
  if (existing) return existing;
  const request = getDiscussionUserFollow(userId)
    .then((result) => {
      followState.set(key, { following: result.following, updatedAt: Date.now() });
      return result.following;
    })
    .finally(() => followRequests.delete(key));
  followRequests.set(key, request);
  return request;
}

function publishFollowState(key: string, following: boolean) {
  followState.set(key, { following, updatedAt: Date.now() });
  followListeners.get(key)?.forEach((listener) => listener(following));
}

const baseClass = 'inline-flex min-h-10 shrink-0 items-center gap-1.5 rounded-full border px-2.5 text-[11px] font-bold outline-none transition focus-visible:ring-2 focus-visible:ring-[#38BDF8] disabled:cursor-wait disabled:opacity-60';

export default function UserFollowButton({ userId, displayName }: Props) {
  const { isAuthenticated, user } = useAuth();
  const viewerId = user?.id;
  const stateKey = viewerId ? keyFor(viewerId, userId) : '';
  const cached = stateKey ? followState.get(stateKey) : undefined;
  const cacheIsFresh = Boolean(cached && Date.now() - cached.updatedAt < FOLLOW_CACHE_MS);
  const [following, setFollowing] = useState(cacheIsFresh ? cached?.following ?? false : false);
  const [loading, setLoading] = useState(Boolean(isAuthenticated && viewerId && !cacheIsFresh));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!isAuthenticated || !viewerId || viewerId === userId) return;
    const key = keyFor(viewerId, userId);
    const listener = (next: boolean) => setFollowing(next);
    const listeners = followListeners.get(key) ?? new Set<(following: boolean) => void>();
    listeners.add(listener);
    followListeners.set(key, listeners);

    const current = followState.get(key);
    if (current && Date.now() - current.updatedAt < FOLLOW_CACHE_MS) {
      setFollowing(current.following);
      setLoading(false);
    } else {
      setFollowing(false);
      setLoading(true);
      loadFollowState(key, userId)
        .then((next) => setFollowing(next))
        .catch(() => setFollowing(false))
        .finally(() => setLoading(false));
    }

    return () => {
      listeners.delete(listener);
      if (listeners.size === 0) followListeners.delete(key);
    };
  }, [isAuthenticated, userId, viewerId]);

  if (viewerId === userId) return null;

  if (!isAuthenticated || !viewerId) {
    const next = `${window.location.pathname}${window.location.search}`;
    return <Link to={`/login?next=${encodeURIComponent(next)}`} className={`${baseClass} border-[#475569] text-[#DDE2F4] hover:border-[#F5B800] hover:text-[#F5B800]`} aria-label={`Sign in to follow ${displayName}`}><UserRoundPlus className="h-4 w-4" /><span>Follow</span></Link>;
  }

  const toggleFollow = async () => {
    if (busy || loading) return;
    const next = !following;
    setBusy(true);
    setError('');
    try {
      const result = await setDiscussionUserFollow(userId, next);
      publishFollowState(keyFor(viewerId, userId), result.following);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Follow preference could not be saved.');
    } finally {
      setBusy(false);
    }
  };

  return <span className="inline-flex shrink-0">
    <button
      type="button"
      disabled={busy || loading}
      onClick={() => void toggleFollow()}
      aria-pressed={following}
      aria-label={`${following ? 'Unfollow' : 'Follow'} ${displayName}`}
      className={`${baseClass} ${following ? 'border-[#F5B800] bg-[#F5B800]/10 text-[#F5B800] hover:bg-[#F5B800]/20' : 'border-[#475569] text-[#DDE2F4] hover:border-[#F5B800] hover:text-[#F5B800]'}`}
    >
      {busy || loading ? <Loader2 className="h-4 w-4 animate-spin" /> : following ? <UserRoundCheck className="h-4 w-4" /> : <UserRoundPlus className="h-4 w-4" />}
      <span>{following ? 'Following' : 'Follow'}</span>
    </button>
    {error && <span role="alert" className="sr-only">{error}</span>}
  </span>;
}

