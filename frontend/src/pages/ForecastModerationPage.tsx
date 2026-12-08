import { CheckCircle2, ExternalLink, ShieldCheck, XCircle } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Navigate } from 'react-router-dom';

import { fetchCommunityForecastReviewQueue, reviewCommunityForecast, type ForecastMarket } from '../api/civic';
import { useAuth } from '../contexts/AuthContext';

export default function ForecastModerationPage() {
  const { user, loading: authLoading } = useAuth();
  const [items, setItems] = useState<ForecastMarket[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [reasons, setReasons] = useState<Record<number, string>>({});
  const [busy, setBusy] = useState(0);

  const load = () => {
    setLoading(true); setError('');
    fetchCommunityForecastReviewQueue().then((result) => setItems(result.items)).catch((reason) => setError(reason instanceof Error ? reason.message : 'Could not load forecast submissions.')).finally(() => setLoading(false));
  };
  useEffect(load, []);

  if (authLoading) return <main className="min-h-screen bg-[#0B1326] p-8 text-[#DAE2FD]">Checking administrator access.</main>;
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent('/forecasts/moderation')}`} replace />;
  if (user.role !== 'admin') return <Navigate to="/forecasts" replace />;

  const decide = async (market: ForecastMarket, decision: 'approved' | 'rejected') => {
    const reason = (reasons[market.id] || '').trim();
    if (reason.length < 10) { setError('Add a review reason of at least 10 characters.'); return; }
    setBusy(market.id); setError(''); setNotice('');
    try {
      await reviewCommunityForecast(market.id, decision, reason);
      setItems((current) => current.filter((item) => item.id !== market.id));
      setNotice(decision === 'approved' ? 'Forecast approved and added to the public queue.' : 'Forecast rejected and kept out of the public queue.');
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'The decision could not be saved.'); }
    finally { setBusy(0); }
  };

  return <main className="min-h-screen bg-[#0B1326] px-4 py-10 text-[#DAE2FD] sm:px-6">
    <div className="mx-auto max-w-5xl">
      <div className="flex items-center gap-3"><ShieldCheck className="h-8 w-8 text-[#F7BE1D]" /><div><p className="text-xs font-bold uppercase tracking-[.2em] text-[#F7BE1D]">Administrator</p><h1 className="text-3xl font-black">Forecast review</h1></div></div>
      <p className="mt-4 max-w-3xl leading-7 text-[#C3C6D7]">Confirm that every community question is neutral, unambiguous, non-duplicative, and can be resolved from the named authoritative source.</p>
      {notice && <p role="status" className="mt-6 rounded-xl border border-[#4FDBC8]/40 bg-[#4FDBC8]/10 p-4 text-[#4FDBC8]">{notice}</p>}
      {error && <div role="alert" className="mt-6 rounded-xl border border-[#FFB4AB]/50 bg-[#93000A]/35 p-4 text-[#FFDAD6]"><p>{error}</p><button type="button" className="mt-3 font-bold underline" onClick={load}>Try again</button></div>}
      {loading ? <p className="mt-8 text-[#C3C6D7]">Loading community submissions.</p> : items.length === 0 ? <section className="mt-8 rounded-2xl border border-[#434655] bg-[#131B2E] p-8"><CheckCircle2 className="h-8 w-8 text-[#4FDBC8]" /><h2 className="mt-3 text-xl font-bold">Nothing is waiting for review</h2><p className="mt-2 text-[#C3C6D7]">New community forecasts will appear here before they become public.</p></section> : <div className="mt-8 space-y-6">
        {items.map((market) => <article key={market.id} className="rounded-2xl border border-[#434655] bg-[#131B2E] p-5 sm:p-6">
          <div className="flex flex-wrap items-center gap-2 text-xs font-bold uppercase tracking-wider"><span className="rounded-full bg-[#F7BE1D]/10 px-3 py-1 text-[#F7BE1D]">{market.topic_slug?.replaceAll('-', ' ')}</span><span className="text-[#C3C6D7]">Submitted by {market.creator?.display_name || 'Community member'}</span></div>
          <h2 className="mt-4 text-2xl font-bold">{market.question}</h2>
          <dl className="mt-5 grid gap-4 text-sm sm:grid-cols-2"><div><dt className="font-bold text-[#B4C5FF]">Predictions close</dt><dd className="mt-1 text-[#C3C6D7]">{new Date(market.closes_at).toLocaleString()}</dd></div><div><dt className="font-bold text-[#B4C5FF]">Resolve by</dt><dd className="mt-1 text-[#C3C6D7]">{market.resolves_at ? new Date(market.resolves_at).toLocaleString() : 'Not provided'}</dd></div><div className="sm:col-span-2"><dt className="font-bold text-[#B4C5FF]">Resolution rule</dt><dd className="mt-1 leading-6 text-[#C3C6D7]">{market.resolution_criteria}</dd></div><div className="sm:col-span-2"><dt className="font-bold text-[#B4C5FF]">Authoritative source</dt><dd className="mt-1"><a className="inline-flex items-center gap-1 break-all text-[#F7BE1D] underline" href={market.source_url} target="_blank" rel="noreferrer">{market.source_url}<ExternalLink className="h-4 w-4 shrink-0" /></a></dd></div>{market.background_url && <div className="sm:col-span-2"><dt className="font-bold text-[#B4C5FF]">Background</dt><dd className="mt-1"><a className="break-all text-[#B4C5FF] underline" href={market.background_url} target="_blank" rel="noreferrer">{market.background_url}</a></dd></div>}</dl>
          <label className="mt-5 block text-sm font-bold" htmlFor={`forecast-review-${market.id}`}>Review reason <span className="font-normal text-[#8D90A0]">(shown to the submitter)</span></label><textarea id={`forecast-review-${market.id}`} value={reasons[market.id] || ''} onChange={(event) => setReasons((current) => ({ ...current, [market.id]: event.target.value }))} maxLength={2000} className="mt-2 min-h-24 w-full rounded-xl border border-[#434655] bg-[#0B1326] p-3 text-base" placeholder="Explain why the wording and source are acceptable, or what must be corrected." />
          <div className="mt-4 flex flex-col gap-3 sm:flex-row"><button type="button" disabled={busy === market.id} onClick={() => decide(market, 'approved')} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-[#4FDBC8] px-5 font-bold text-[#071915] disabled:opacity-50"><CheckCircle2 className="h-4 w-4" />Approve and publish</button><button type="button" disabled={busy === market.id} onClick={() => decide(market, 'rejected')} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-[#FFB4AB]/50 px-5 font-bold text-[#FFB4AB] disabled:opacity-50"><XCircle className="h-4 w-4" />Reject</button></div>
        </article>)}
      </div>}
    </div>
  </main>;
}
