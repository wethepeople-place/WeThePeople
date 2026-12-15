import { CheckCircle2, Play, ShieldCheck, XCircle } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Navigate } from 'react-router-dom';

import {
  autoReviewCreatorVideo,
  fetchCreatorVideoReviewPlayback,
  fetchCreatorVideoReviewQueue,
  moderateCreatorVideo,
  type CreatorVideoReviewItem,
} from '../api/creatorVideos';
import { useAuth } from '../contexts/AuthContext';

function readableBytes(value: number) {
  if (value === 0) return 'Remote import';
  return value >= 1_000_000_000 ? `${(value / 1_000_000_000).toFixed(1)} GB` : `${(value / 1_000_000).toFixed(1)} MB`;
}

export default function CreatorVideoModerationPage() {
  const { user, loading: authLoading } = useAuth();
  const [items, setItems] = useState<CreatorVideoReviewItem[]>([]);
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [playback, setPlayback] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const load = () => {
    setLoading(true); setError('');
    fetchCreatorVideoReviewQueue()
      .then((result) => setItems(result.items))
      .catch((reason) => setError(reason instanceof Error ? reason.message : 'Creator videos could not load.'))
      .finally(() => setLoading(false));
  };
  useEffect(load, []);

  if (authLoading) return <main className="min-h-screen bg-[#0B1326] p-8 text-[#DAE2FD]">Checking administrator access.</main>;
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent('/admin/creator-videos')}`} replace />;
  if (user.role !== 'admin') return <Navigate to="/" replace />;

  const preview = async (item: CreatorVideoReviewItem) => {
    setBusy(`play-${item.id}`); setError('');
    try {
      const result = await fetchCreatorVideoReviewPlayback(item.id);
      if (!result.iframe_url.startsWith('https://customer-') || !result.iframe_url.includes('.cloudflarestream.com/')) throw new Error('Unsafe playback destination.');
      setPlayback((current) => ({ ...current, [item.id]: result.iframe_url }));
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Preview could not load.'); }
    finally { setBusy(''); }
  };

  const runAutomatedReview = async (item: CreatorVideoReviewItem) => {
    setBusy(`ai-${item.id}`); setError(''); setNotice('');
    try {
      await autoReviewCreatorVideo(item.id);
      setNotice('AI safety review started. Safe videos publish automatically; uncertain videos stay private for human review.');
      window.setTimeout(load, 6_000);
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'The automated safety review could not start.'); }
    finally { setBusy(''); }
  };

  const decide = async (item: CreatorVideoReviewItem, decision: 'approved' | 'rejected') => {
    const reason = (reasons[item.id] || '').trim();
    if (reason.length < 10) { setError('Add a review reason of at least 10 characters.'); return; }
    setBusy(`${decision}-${item.id}`); setError(''); setNotice('');
    try {
      const result = await moderateCreatorVideo(item.id, decision, reason);
      setItems((current) => current.filter((value) => value.id !== item.id));
      setNotice(decision === 'rejected'
        ? 'Video rejected and kept private.'
        : result.publication_status === 'scheduled'
          ? 'Video approved and scheduled for release.'
          : 'Video approved and published to the feed.');
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'The review decision could not be saved.'); }
    finally { setBusy(''); }
  };

  return <main className="min-h-screen bg-[#0B1326] px-4 py-10 text-[#DAE2FD] sm:px-6">
    <div className="mx-auto max-w-5xl">
      <div className="flex items-center gap-3"><ShieldCheck className="h-8 w-8 text-[#F7BE1D]" /><div><p className="text-xs font-bold uppercase tracking-[.2em] text-[#F7BE1D]">Administrator</p><h1 className="text-3xl font-black">Creator video review</h1></div></div>
      <p className="mt-4 max-w-3xl leading-7 text-[#C3C6D7]">Processed uploads receive a private AI safety check. Safe videos publish automatically; uncertain or unavailable reviews stay private here for a human decision.</p>
      {notice && <p role="status" className="mt-6 rounded-xl border border-[#4FDBC8]/40 bg-[#4FDBC8]/10 p-4 text-[#4FDBC8]">{notice}</p>}
      {error && <div role="alert" className="mt-6 rounded-xl border border-[#FFB4AB]/50 bg-[#93000A]/35 p-4 text-[#FFDAD6]"><p>{error}</p><button type="button" className="mt-3 font-bold underline" onClick={load}>Try again</button></div>}
      {loading ? <p className="mt-8 text-[#C3C6D7]">Loading creator videos.</p> : items.length === 0 ? <section className="mt-8 rounded-2xl border border-[#434655] bg-[#131B2E] p-8"><CheckCircle2 className="h-8 w-8 text-[#4FDBC8]" /><h2 className="mt-3 text-xl font-bold">Nothing is waiting for review</h2><p className="mt-2 text-[#C3C6D7]">New processed creator uploads will appear here before they become public.</p></section> : <div className="mt-8 space-y-6">
        {items.map((item) => <article key={item.id} className="rounded-2xl border border-[#434655] bg-[#131B2E] p-5 sm:p-6">
          <div className="flex flex-wrap items-center gap-2 text-xs font-bold uppercase tracking-wider"><span className="rounded-full bg-[#F7BE1D]/10 px-3 py-1 text-[#F7BE1D]">{item.issue_slug.replaceAll('-', ' ')}</span><span className="text-[#C3C6D7]">{item.creator_display_name}</span><span className="text-[#8D90A0]">{readableBytes(item.size_bytes)} � {item.duration_seconds ? `${Math.round(item.duration_seconds)} sec` : 'duration unavailable'}</span></div>
          <p className="mt-4 whitespace-pre-wrap text-lg leading-7">{item.caption}</p>
          {playback[item.id] ? <div className="mt-5 aspect-video overflow-hidden rounded-xl bg-black"><iframe src={`${playback[item.id]}?preload=metadata`} title={`Review video by ${item.creator_display_name}`} className="h-full w-full border-0" allow="accelerometer; gyroscope; encrypted-media; picture-in-picture" allowFullScreen /></div> : <button type="button" disabled={busy === `play-${item.id}`} onClick={() => void preview(item)} className="mt-5 inline-flex min-h-11 items-center gap-2 rounded-xl border border-[#F7BE1D]/50 px-5 font-bold text-[#F7BE1D] disabled:opacity-50"><Play className="h-4 w-4 fill-current" />Load private preview</button>}
          <label className="mt-5 block text-sm font-bold" htmlFor={`creator-review-${item.id}`}>Review reason</label><textarea id={`creator-review-${item.id}`} value={reasons[item.id] || ''} onChange={(event) => setReasons((current) => ({ ...current, [item.id]: event.target.value }))} maxLength={500} className="mt-2 min-h-24 w-full rounded-xl border border-[#434655] bg-[#0B1326] p-3 text-base" placeholder="Record the rights, relevance, and safety decision." />
          <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:flex-wrap"><button type="button" disabled={Boolean(busy)} onClick={() => void runAutomatedReview(item)} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-[#F7BE1D] px-5 font-bold text-[#171100] disabled:opacity-50"><ShieldCheck className="h-4 w-4" />Run AI safety check</button><button type="button" disabled={Boolean(busy)} onClick={() => void decide(item, 'approved')} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-[#4FDBC8] px-5 font-bold text-[#071915] disabled:opacity-50"><CheckCircle2 className="h-4 w-4" />Approve and publish</button><button type="button" disabled={Boolean(busy)} onClick={() => void decide(item, 'rejected')} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-[#FFB4AB]/50 px-5 font-bold text-[#FFB4AB] disabled:opacity-50"><XCircle className="h-4 w-4" />Reject and keep private</button></div>
        </article>)}
      </div>}
    </div>
  </main>;
}

