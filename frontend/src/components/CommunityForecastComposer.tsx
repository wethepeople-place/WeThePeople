import { CheckCircle2, Plus, Search, X } from 'lucide-react';
import { FormEvent, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';

import { findSimilarForecasts, submitCommunityForecast, type SimilarForecast } from '../api/civic';
import type { AgendaTopic } from '../api/issues';

interface Props {
  topics: AgendaTopic[];
  initialTopic?: string;
  initialOpen?: boolean;
}

const localDateTime = (days: number) => {
  const date = new Date(Date.now() + days * 86400000);
  date.setMinutes(0, 0, 0);
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 16);
};

export default function CommunityForecastComposer({ topics, initialTopic = '', initialOpen = false }: Props) {
  const isAuthenticated = typeof window !== 'undefined' && Boolean(window.localStorage.getItem('wtp_access_token'));
  const [open, setOpen] = useState(initialOpen && isAuthenticated);
  const [question, setQuestion] = useState('');
  const [topic, setTopic] = useState(initialTopic);
  const [closesAt, setClosesAt] = useState(localDateTime(14));
  const [resolvesAt, setResolvesAt] = useState(localDateTime(30));
  const [criteria, setCriteria] = useState('');
  const [sourceUrl, setSourceUrl] = useState('');
  const [backgroundUrl, setBackgroundUrl] = useState('');
  const [similar, setSimilar] = useState<SimilarForecast[]>([]);
  const [checking, setChecking] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [submitted, setSubmitted] = useState(false);

  useEffect(() => { if (initialTopic) setTopic(initialTopic); }, [initialTopic]);
  useEffect(() => { if (initialOpen && isAuthenticated) setOpen(true); }, [initialOpen, isAuthenticated]);
  useEffect(() => {
    if (!open) return;
    const original = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => { document.body.style.overflow = original; };
  }, [open]);
  useEffect(() => {
    if (!open || question.trim().length < 12) { setSimilar([]); return; }
    const timer = window.setTimeout(() => {
      setChecking(true);
      findSimilarForecasts(question.trim()).then((result) => setSimilar(result.items)).catch(() => setSimilar([])).finally(() => setChecking(false));
    }, 450);
    return () => window.clearTimeout(timer);
  }, [open, question]);

  const likelyDuplicate = useMemo(() => similar.some((item) => item.score >= .72), [similar]);
  const close = () => { setOpen(false); setError(''); };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError('');
    if (!question.trim().endsWith('?')) { setError('Write the forecast as a Yes or No question ending with a question mark.'); return; }
    if (!topic) { setError('Choose the agenda topic that best fits this forecast.'); return; }
    if (likelyDuplicate) { setError('A very similar forecast already exists. Open it instead of submitting a duplicate.'); return; }
    if (new Date(resolvesAt) < new Date(closesAt)) { setError('The resolution date cannot be before the prediction closing date.'); return; }
    setSaving(true);
    try {
      await submitCommunityForecast({
        question: question.trim(), topic_slug: topic,
        closes_at: new Date(closesAt).toISOString(), resolves_at: new Date(resolvesAt).toISOString(),
        resolution_criteria: criteria.trim(), source_url: sourceUrl.trim(),
        ...(backgroundUrl.trim() ? { background_url: backgroundUrl.trim() } : {}),
      });
      setSubmitted(true);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'The forecast could not be submitted.');
    } finally { setSaving(false); }
  };

  return <>
    {isAuthenticated ? <button type="button" onClick={() => setOpen(true)} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-[#F7BE1D] px-5 text-sm font-bold text-[#171200] transition hover:bg-[#FFD65A]"><Plus className="h-4 w-4" />Submit a Forecast</button>
      : <Link to={`/login?next=${encodeURIComponent('/forecasts?create=1')}`} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-[#F7BE1D] px-5 text-sm font-bold text-[#171200] transition hover:bg-[#FFD65A]"><Plus className="h-4 w-4" />Submit a Forecast</Link>}
    {open && <div role="dialog" aria-modal="true" aria-labelledby="community-forecast-title" className="fixed inset-0 z-[100] flex items-end justify-center bg-black/70 p-0 backdrop-blur-sm sm:items-center sm:p-5" onMouseDown={(event) => { if (event.target === event.currentTarget) close(); }}>
      <section className="max-h-[94dvh] w-full overflow-y-auto rounded-t-2xl border border-[#434655] bg-[#0B1326] p-5 text-[#DAE2FD] shadow-2xl sm:max-w-2xl sm:rounded-2xl sm:p-7">
        <div className="flex items-start justify-between gap-4"><div><p className="text-xs font-bold uppercase tracking-[.14em] text-[#F7BE1D]">Community forecast</p><h2 id="community-forecast-title" className="mt-1 text-2xl font-bold">Submit a clear Yes or No question</h2><p className="mt-2 text-sm leading-6 text-[#C3C6D7]">We review the question and its resolution rules before predictions open.</p></div><button type="button" onClick={close} aria-label="Close forecast form" className="rounded-lg border border-[#434655] p-2 text-[#C3C6D7]"><X className="h-5 w-5" /></button></div>
        {submitted ? <div className="mt-8 rounded-xl border border-[#4FDBC8]/50 bg-[#4FDBC8]/10 p-6"><CheckCircle2 className="h-9 w-9 text-[#4FDBC8]" /><h3 className="mt-3 text-xl font-bold">Submitted for review</h3><p className="mt-2 leading-6 text-[#C3C6D7]">Your forecast is recorded in your activity. It will appear in the community queue after an administrator approves the wording and resolution source.</p><button type="button" onClick={close} className="mt-5 min-h-11 rounded-lg bg-[#2563EB] px-5 font-bold text-white">Done</button></div>
        : <form onSubmit={submit} className="mt-6 space-y-5">
          <label className="block"><span className="text-sm font-bold">Yes or No question</span><textarea required minLength={12} maxLength={500} value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="Will H.R. 2725 become law before January 3, 2027?" className="mt-2 min-h-24 w-full rounded-xl border border-[#434655] bg-[#131B2E] p-3 text-base outline-none focus:border-[#B4C5FF]" /></label>
          {(checking || similar.length > 0) && <section aria-label="Similar forecasts" className="rounded-xl border border-[#434655] bg-[#131B2E] p-4"><p className="flex items-center gap-2 text-sm font-bold"><Search className="h-4 w-4 text-[#B4C5FF]" />{checking ? 'Checking for duplicates...' : 'Similar forecasts'}</p>{similar.map((item) => <div key={item.id} className={`mt-3 rounded-lg border p-3 text-sm ${item.score >= .72 ? 'border-[#F7BE1D]/60 bg-[#F7BE1D]/10' : 'border-[#434655]'}`}><p className="font-semibold">{item.question}</p><p className="mt-1 text-xs text-[#C3C6D7]">{item.status} · {Math.round(item.score * 100)}% wording match</p></div>)}</section>}
          <label className="block"><span className="text-sm font-bold">Agenda topic</span><select required value={topic} onChange={(event) => setTopic(event.target.value)} className="mt-2 min-h-12 w-full rounded-xl border border-[#434655] bg-[#131B2E] px-3 text-base"><option value="">Choose a topic</option>{topics.map((item) => <option key={item.slug} value={item.slug}>#{item.agenda_number} {item.title}</option>)}</select></label>
          <div className="grid gap-4 sm:grid-cols-2"><label><span className="text-sm font-bold">Predictions close</span><input required type="datetime-local" value={closesAt} onChange={(event) => setClosesAt(event.target.value)} className="mt-2 min-h-12 w-full rounded-xl border border-[#434655] bg-[#131B2E] px-3 text-base" /></label><label><span className="text-sm font-bold">Outcome confirmed by</span><input required type="datetime-local" value={resolvesAt} onChange={(event) => setResolvesAt(event.target.value)} className="mt-2 min-h-12 w-full rounded-xl border border-[#434655] bg-[#131B2E] px-3 text-base" /></label></div>
          <label className="block"><span className="text-sm font-bold">Exactly what makes the answer Yes?</span><textarea required minLength={40} maxLength={3000} value={criteria} onChange={(event) => setCriteria(event.target.value)} placeholder="Resolves Yes if Congress.gov records the bill as becoming law before the stated deadline. Otherwise resolves No." className="mt-2 min-h-28 w-full rounded-xl border border-[#434655] bg-[#131B2E] p-3 text-base outline-none focus:border-[#B4C5FF]" /></label>
          <label className="block"><span className="text-sm font-bold">Authoritative resolution source</span><input required type="url" inputMode="url" value={sourceUrl} onChange={(event) => setSourceUrl(event.target.value)} placeholder="https://www.congress.gov/..." className="mt-2 min-h-12 w-full rounded-xl border border-[#434655] bg-[#131B2E] px-3 text-base" /></label>
          <label className="block"><span className="text-sm font-bold">Background link <span className="font-normal text-[#8D90A0]">(optional)</span></span><input type="url" inputMode="url" value={backgroundUrl} onChange={(event) => setBackgroundUrl(event.target.value)} placeholder="https://..." className="mt-2 min-h-12 w-full rounded-xl border border-[#434655] bg-[#131B2E] px-3 text-base" /></label>
          {error && <p role="alert" className="rounded-xl border border-[#FFB4AB]/50 bg-[#93000A]/35 p-4 text-sm font-semibold text-[#FFDAD6]">{error}</p>}
          <div className="flex flex-col-reverse gap-3 border-t border-[#434655] pt-5 sm:flex-row sm:justify-end"><button type="button" onClick={close} className="min-h-11 rounded-lg border border-[#434655] px-5 font-bold">Cancel</button><button type="submit" disabled={saving || checking || likelyDuplicate} className="min-h-11 rounded-lg bg-[#F7BE1D] px-5 font-bold text-[#171200] disabled:cursor-not-allowed disabled:opacity-50">{saving ? 'Submitting...' : 'Submit for review'}</button></div>
        </form>}
      </section>
    </div>}
  </>;
}
