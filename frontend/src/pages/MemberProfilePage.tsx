import { useEffect, useState } from 'react';
import { ArrowLeft, ListVideo, MessageCircle, UserRound, UserRoundCheck, UserRoundPlus } from 'lucide-react';
import { Link, Navigate, useParams } from 'react-router-dom';

import { getDiscussionUserFollow, setDiscussionUserFollow } from '../api/civic';
import { getMessageUser, newMessagePath, type MessageUser } from '../api/messages';
import { useAuth } from '../contexts/AuthContext';

function initials(member: MessageUser) {
  const value = member.display_name || member.username;
  return value.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]?.toUpperCase()).join('') || 'W';
}

export default function MemberProfilePage() {
  const { memberId } = useParams();
  const id = Number(memberId);
  const { user, isAuthenticated, loading: authLoading, authedFetch } = useAuth();
  const [member, setMember] = useState<MessageUser | null>(null);
  const [following, setFollowing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!isAuthenticated || !Number.isInteger(id) || id < 1 || user?.id === id) return;
    setLoading(true);
    Promise.all([getMessageUser(authedFetch, id), getDiscussionUserFollow(id)])
      .then(([nextMember, follow]) => {
        setMember(nextMember);
        setFollowing(follow.following);
      })
      .catch((reason) => setError(reason instanceof Error ? reason.message : 'This member profile could not load.'))
      .finally(() => setLoading(false));
  }, [authedFetch, id, isAuthenticated, user?.id]);

  const toggleFollow = async () => {
    if (!member || busy) return;
    const next = !following;
    setBusy(true);
    try {
      const result = await setDiscussionUserFollow(member.id, next);
      setFollowing(result.following);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Follow preference could not be saved.');
    } finally {
      setBusy(false);
    }
  };

  if (authLoading) return <main className="grid min-h-screen place-content-center bg-bg text-text-2">Loading profile.</main>;
  if (!isAuthenticated) return <Navigate to={`/login?next=${encodeURIComponent(`/members/${memberId || ''}`)}`} replace />;
  if (user?.id === id) return <Navigate to="/account" replace />;

  return <main className="min-h-[calc(100vh-52px)] bg-bg px-4 py-8 text-text-1">
    <div className="mx-auto max-w-2xl">
      <Link to="/" className="inline-flex min-h-11 items-center gap-2 rounded-full px-3 text-sm font-semibold text-text-2 hover:bg-surface"><ArrowLeft className="h-4 w-4" />Back to feed</Link>
      <section className="mt-4 overflow-hidden rounded-3xl border border-border bg-surface shadow-xl">
        <div className="h-28 bg-gradient-to-r from-accent/25 via-accent/10 to-transparent" />
        {loading ? <div className="p-8 text-center text-text-2">Loading member.</div> : error && !member ? <div className="p-8 text-center text-red-700" role="alert">{error}</div> : member && <div className="px-6 pb-8 sm:px-10">
          <div className="-mt-12 grid h-24 w-24 place-content-center rounded-full border-4 border-surface bg-accent text-2xl font-bold text-white shadow-lg">{initials(member)}</div>
          <div className="mt-4">
            <h1 className="font-display text-3xl">{member.display_name || `@${member.username}`}</h1>
            <p className="mt-1 text-base font-semibold text-text-2">@{member.username}</p>
          </div>
          <div className="mt-7 flex flex-wrap gap-3">
            <Link to={`/?author=${member.id}&name=${encodeURIComponent(`@${member.username}`)}`} className="inline-flex min-h-12 items-center gap-2 rounded-full bg-accent px-6 font-bold text-white shadow-sm hover:brightness-95"><ListVideo className="h-5 w-5" />Posts &amp; videos</Link>
            {member.can_message ? <Link to={member.conversation_id ? `/messages?conversation=${member.conversation_id}` : newMessagePath(member.id, member.display_name)} className="inline-flex min-h-12 items-center gap-2 rounded-full bg-accent px-6 font-bold text-white shadow-sm hover:brightness-95"><MessageCircle className="h-5 w-5" />Message</Link> : <span className="inline-flex min-h-12 items-center gap-2 rounded-full border border-border bg-bg px-5 font-semibold text-text-3"><UserRound className="h-5 w-5" />Not accepting messages</span>}
            <button type="button" disabled={busy} onClick={() => void toggleFollow()} className="inline-flex min-h-12 items-center gap-2 rounded-full border border-border px-6 font-bold hover:bg-bg disabled:opacity-50">{following ? <UserRoundCheck className="h-5 w-5" /> : <UserRoundPlus className="h-5 w-5" />}{following ? 'Following' : 'Follow'}</button>
          </div>
          {error && <p className="mt-4 text-sm text-red-700" role="alert">{error}</p>}
          <p className="mt-7 border-t border-border pt-5 text-sm leading-6 text-text-2">Use Message for a private conversation. Message requests are limited to one message until the recipient accepts.</p>
        </div>}
      </section>
    </div>
  </main>;
}

