import { Database, ExternalLink, FileWarning, RefreshCw, ShieldCheck } from 'lucide-react';
import { FormEvent, useCallback, useEffect, useState } from 'react';
import { Link, Navigate } from 'react-router-dom';

import {
  fetchAdminSystemEvents,
  updateAdminSystemEventSource,
  type AdminSystemEvent,
  type AdminSystemEventPage,
  type AdminSystemEventSource,
  type GovernmentFeedType,
  type SystemEventBackfillStatus,
  type SystemEventPublishState,
} from '../api/governmentFeed';
import { useAuth } from '../contexts/AuthContext';

const PAGE_SIZE = 50;

function formatDate(value: string | null) {
  if (!value) return 'Not published';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'Unavailable' : date.toLocaleString();
}

function readable(value: string) {
  return value.replaceAll('_', ' ').replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function stateClass(state: SystemEventPublishState) {
  if (state === 'published') return 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300';
  if (state === 'suppressed') return 'border-rose-400/30 bg-rose-400/10 text-rose-300';
  return 'border-amber-400/30 bg-amber-400/10 text-amber-200';
}

function healthClass(health: AdminSystemEventSource['health']) {
  if (health === 'healthy') return 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300';
  if (health === 'delayed') return 'border-amber-400/30 bg-amber-400/10 text-amber-200';
  if (health === 'paused' || health === 'event_driven') return 'border-sky-400/30 bg-sky-400/10 text-sky-200';
  return 'border-rose-400/30 bg-rose-400/10 text-rose-200';
}

function publicFeedFor(eventType: string) {
  if (eventType === 'member_vote' || eventType === 'roll_call_vote') return 'votes';
  if (['political_donation', 'donation_batch', 'congressional_trade_batch', 'lobbying_filing', 'government_contract_award', 'enforcement_action'].includes(eventType)) return 'money';
  if (eventType.startsWith('forecast_')) return 'forecasts';
  if (eventType.startsWith('promise_')) return 'promises';
  if (eventType.startsWith('petition_')) return 'petitions';
  if (eventType === 'product_recall' || eventType === 'sanctions_match' || eventType === 'sec_filing_batch' || eventType === 'emissions_report' || eventType === 'fara_registration_batch' || eventType === 'regulatory_comment' || eventType === 'state_bill_update' || eventType === 'anomaly_detected' || eventType === 'closed_influence_loop' || eventType === 'major_insider_trade' || eventType === 'health_safety_alert' || eventType === 'consumer_complaint_spike' || eventType === 'major_court_event') return 'accountability';
  return 'legislation';
}

const EMPTY_PAGE: AdminSystemEventPage = {
  items: [], total: 0, next_offset: null, has_more: false,
  backfill: { total: 0, live: 0, backfilled: 0, pending: 0, failed: 0 },
  sources: [],
};

export default function SystemPostsAdminPage() {
  const { user, loading: authLoading, authedFetch } = useAuth();
  const [page, setPage] = useState<AdminSystemEventPage>(EMPTY_PAGE);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [feedType, setFeedType] = useState<GovernmentFeedType>('all');
  const [eventType, setEventType] = useState('');
  const [sourceType, setSourceType] = useState('');
  const [publishState, setPublishState] = useState<SystemEventPublishState | ''>('');
  const [backfillStatus, setBackfillStatus] = useState<SystemEventBackfillStatus | ''>('');
  const [searchDraft, setSearchDraft] = useState('');
  const [query, setQuery] = useState('');
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [sourceDrafts, setSourceDrafts] = useState<Record<string, { is_paused: boolean; daily_publish_cap: string }>>({});
  const [savingSource, setSavingSource] = useState('');

  const load = useCallback((signal?: AbortSignal) => {
    if (user?.role !== 'admin') return;
    setLoading(true); setError('');
    fetchAdminSystemEvents(authedFetch, {
      limit: PAGE_SIZE, offset, feedType, eventType, sourceType,
      publishState, backfillStatus, query, signal,
    }).then((result) => {
      setPage(result);
      setSourceDrafts(Object.fromEntries(result.sources.map((source) => [
        source.source_type,
        {
          is_paused: source.is_paused,
          daily_publish_cap: source.daily_publish_cap?.toString() || '',
        },
      ])));
    }).catch((reason) => {
      if (reason instanceof DOMException && reason.name === 'AbortError') return;
      setError(reason instanceof Error ? reason.message : 'System events could not load.');
    }).finally(() => setLoading(false));
  }, [authedFetch, backfillStatus, eventType, feedType, offset, publishState, query, sourceType, user?.role]);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [load, revision]);

  if (authLoading) return <main className="min-h-screen bg-[#0D131F] p-8 text-[#F1F5F9]">Checking administrator access.</main>;
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent('/admin/system-posts')}`} replace />;
  if (user.role !== 'admin') return <Navigate to="/" replace />;

  const submitSearch = (event: FormEvent) => {
    event.preventDefault(); setQuery(searchDraft.trim()); setOffset(0);
  };
  const reset = () => {
    setFeedType('all'); setEventType(''); setSourceType(''); setPublishState('');
    setBackfillStatus(''); setSearchDraft(''); setQuery(''); setOffset(0);
  };
  const saveSource = async (source: AdminSystemEventSource) => {
    const draft = sourceDrafts[source.source_type];
    if (!draft) return;
    const cap = draft.daily_publish_cap.trim() ? Number(draft.daily_publish_cap) : null;
    if (cap !== null && (!Number.isInteger(cap) || cap < 1 || cap > 1000)) {
      setError('Daily source cap must be a whole number from 1 to 1,000.');
      return;
    }
    setSavingSource(source.source_type); setError('');
    try {
      const updated = await updateAdminSystemEventSource(authedFetch, source.source_type, {
        is_paused: draft.is_paused,
        daily_publish_cap: cap,
      });
      setPage((current) => ({
        ...current,
        sources: current.sources.map((item) => item.source_type === updated.source_type ? updated : item),
      }));
      setSourceDrafts((current) => ({
        ...current,
        [updated.source_type]: {
          is_paused: updated.is_paused,
          daily_publish_cap: updated.daily_publish_cap?.toString() || '',
        },
      }));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Source controls could not be saved.');
    } finally {
      setSavingSource('');
    }
  };

  return <main className="min-h-screen bg-[#0D131F] px-4 py-10 text-[#F1F5F9] sm:px-6">
    <div className="mx-auto max-w-7xl">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div><p className="flex items-center gap-2 text-xs font-bold uppercase tracking-[.18em] text-[#F8C21A]"><ShieldCheck className="h-4 w-4" />Administrator</p><h1 className="mt-2 text-3xl font-black">System event ledger</h1><p className="mt-2 max-w-3xl text-sm leading-6 text-[#94A3B8]">Audit what the system published, what it suppressed, where each event came from, and whether it was created live or recovered by backfill.</p></div>
        <button type="button" onClick={() => setRevision((value) => value + 1)} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-[#334155] px-4 font-bold hover:border-[#64748B]"><RefreshCw className="h-4 w-4" />Refresh ledger</button>
      </div>

      <section aria-label="Backfill status" className="mt-7 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {([['Total events', page.backfill.total], ['Live', page.backfill.live], ['Backfilled', page.backfill.backfilled], ['Pending', page.backfill.pending], ['Failed', page.backfill.failed]] as const).map(([label, value]) => <div key={label} className="rounded-xl border border-[#263042] bg-[#161C28] p-4"><p className="text-xs font-bold uppercase tracking-wider text-[#94A3B8]">{label}</p><p className="mt-2 text-2xl font-black">{value.toLocaleString()}</p></div>)}
      </section>

      <section className="mt-6 rounded-xl border border-[#263042] bg-[#161C28] p-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div><h2 className="text-xl font-black">Ledger reconciliation and controls</h2><p className="mt-1 max-w-3xl text-sm leading-6 text-[#94A3B8]">Scheduled sources show their last successful reconciliation, even when no new records were found. Event-driven sources show their latest activity instead. Counts are all-time. Suppressed records were intentionally held back by publishing guardrails; they are not failures. Pausing affects new posts only.</p></div>
          <p className="text-xs font-bold uppercase tracking-wider text-[#94A3B8]">{page.sources.length} monitored sources</p>
        </div>
        <div className="mt-4 grid gap-3 lg:grid-cols-2">
          {page.sources.map((source) => {
            const draft = sourceDrafts[source.source_type] || { is_paused: source.is_paused, daily_publish_cap: source.daily_publish_cap?.toString() || '' };
            return <article key={source.source_type} className="rounded-xl border border-[#334155] bg-[#0D131F] p-4">
              <div className="flex flex-col items-start gap-2 sm:flex-row sm:justify-between sm:gap-3"><div><h3 className="font-bold">{source.source_label}</h3><p className="mt-1 text-xs text-[#64748B]">{source.source_type}</p></div><span className={`rounded-full border px-2.5 py-1 text-xs font-bold ${healthClass(source.health)}`}>{source.health === 'event_driven' ? 'Event-driven source' : `Reconciliation ${readable(source.health).toLowerCase()}`}</span></div>
              <dl className="mt-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4"><div><dt className="text-[#64748B]">Published (all time)</dt><dd className="font-bold">{source.published.toLocaleString()}</dd></div><div><dt className="text-[#64748B]">Suppressed (all time)</dt><dd className="font-bold">{source.suppressed.toLocaleString()}</dd></div><div><dt className="text-[#64748B]">Failed</dt><dd className="font-bold">{source.failed.toLocaleString()}</dd></div><div><dt className="text-[#64748B]">{source.monitoring_mode === 'event_driven' ? 'Latest activity' : 'Last successful check'}</dt><dd className="font-bold">{source.hours_since_seen === null ? 'Never' : source.hours_since_seen < 1 ? 'Under 1h' : `${Math.round(source.hours_since_seen)}h ago`}</dd></div></dl>
              {Object.keys(source.suppression_reasons || {}).length > 0 && <div className="mt-4 rounded-lg border border-[#263042] bg-[#161C28] p-3"><p className="text-xs font-bold uppercase tracking-wider text-[#94A3B8]">Why records were suppressed</p><ul className="mt-2 space-y-1 text-sm text-[#CBD5E1]">{Object.entries(source.suppression_reasons).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([reason, count]) => <li key={reason} className="flex justify-between gap-3"><span>{readable(reason)}</span><strong>{count.toLocaleString()}</strong></li>)}</ul></div>}
              <div className="mt-4 grid gap-3 border-t border-[#263042] pt-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
                <label className="flex min-h-11 items-center gap-3 rounded-lg border border-[#334155] px-3 text-sm font-bold"><input type="checkbox" checked={draft.is_paused} onChange={(event) => setSourceDrafts((current) => ({ ...current, [source.source_type]: { ...draft, is_paused: event.target.checked } }))} className="h-4 w-4 accent-[#F8C21A]" />Pause new posts</label>
                <label className="text-xs font-bold uppercase tracking-wider text-[#94A3B8]">Daily cap<input inputMode="numeric" value={draft.daily_publish_cap} onChange={(event) => setSourceDrafts((current) => ({ ...current, [source.source_type]: { ...draft, daily_publish_cap: event.target.value.replace(/\D/g, '') } }))} placeholder="No extra cap" className="mt-2 min-h-11 w-full rounded-lg border border-[#334155] bg-[#161C28] px-3 text-sm normal-case text-white" /></label>
                <button type="button" disabled={savingSource === source.source_type} onClick={() => saveSource(source)} className="min-h-11 rounded-lg bg-[#F8C21A] px-4 font-bold text-[#171103] disabled:opacity-50">{savingSource === source.source_type ? 'Saving' : 'Save'}</button>
              </div>
            </article>;
          })}
        </div>
      </section>

      <section className="mt-6 rounded-xl border border-[#263042] bg-[#161C28] p-4">
        <form onSubmit={submitSearch} className="grid gap-4 lg:grid-cols-6">
          <label className="text-xs font-bold uppercase tracking-wider text-[#94A3B8]">Feed<select value={feedType} onChange={(event) => { setFeedType(event.target.value as GovernmentFeedType); setOffset(0); }} className="mt-2 min-h-11 w-full rounded-lg border border-[#334155] bg-[#0D131F] px-3 text-sm normal-case text-white"><option value="all">All</option><option value="legislation">Legislation</option><option value="votes">Votes</option><option value="money">Money &amp; Influence</option><option value="forecasts">Forecasts</option><option value="promises">Promises</option><option value="petitions">Petitions</option><option value="accountability">Accountability</option></select></label>
          <label className="text-xs font-bold uppercase tracking-wider text-[#94A3B8]">Event type<select value={eventType} onChange={(event) => { setEventType(event.target.value); setOffset(0); }} className="mt-2 min-h-11 w-full rounded-lg border border-[#334155] bg-[#0D131F] px-3 text-sm normal-case text-white"><option value="">All types</option><option value="bill_action">Suppressed bill action</option><option value="bill_introduced">Bill introduced</option><option value="bill_committee">Committee action</option><option value="bill_passed_house">Passed House</option><option value="bill_passed_senate">Passed Senate</option><option value="bill_passed_congress">Passed Congress</option><option value="bill_sent_to_president">Sent to President</option><option value="bill_enacted">Enacted</option><option value="bill_vetoed">Vetoed</option><option value="member_sponsored">Sponsorship</option><option value="member_vote">Individual vote</option><option value="roll_call_vote">Roll call</option><option value="political_donation">Individual donation</option><option value="donation_batch">Donation batch</option><option value="forecast_opened">Forecast opened</option><option value="forecast_resolved">Forecast resolved</option><option value="forecast_movement">Forecast movement</option><option value="promise_created">Promise published</option><option value="promise_evidence_added">Promise evidence</option><option value="promise_status_changed">Promise status</option><option value="petition_launched">Petition launched</option><option value="petition_milestone">Petition milestone</option><option value="petition_updated">Petition update</option><option value="product_recall">Product recall</option><option value="sanctions_match">Sanctions match</option><option value="sec_filing_batch">SEC filing batch</option><option value="emissions_report">EPA emissions report</option><option value="fara_registration_batch">DOJ FARA registration batch</option><option value="major_insider_trade">Major insider trade</option><option value="health_safety_alert">Health safety alert</option><option value="consumer_complaint_spike">Consumer complaint spike</option><option value="major_court_event">Major court event</option></select></label>
          <label className="text-xs font-bold uppercase tracking-wider text-[#94A3B8]">Source<select value={sourceType} onChange={(event) => { setSourceType(event.target.value); setOffset(0); }} className="mt-2 min-h-11 w-full rounded-lg border border-[#334155] bg-[#0D131F] px-3 text-sm normal-case text-white"><option value="">All sources</option><option value="bill_action">Bill action</option><option value="sponsorship_action">Sponsorship action</option><option value="member_vote">Member vote</option><option value="roll_call_vote">Roll call</option><option value="fec_disbursement">FEC disbursement</option><option value="fec_disbursement_batch">FEC batch</option><option value="forecast_market">Civic forecast</option><option value="forecast_resolution">Forecast resolution</option><option value="external_forecast_market">External forecast</option><option value="external_forecast_movement">Forecast movement</option><option value="representative_promise_batch">Promise batch</option><option value="promise_milestone">Promise evidence</option><option value="representative_promise_status">Promise status</option><option value="community_petition">Community petition</option><option value="fda_recall">FDA recall</option><option value="nhtsa_recall">NHTSA recall</option><option value="ofac_sdn">Treasury OFAC</option><option value="opensanctions">OpenSanctions</option><option value="sec_edgar">SEC EDGAR</option><option value="epa_ghgrp">EPA GHGRP</option><option value="doj_fara">DOJ FARA</option></select></label>
          <label className="text-xs font-bold uppercase tracking-wider text-[#94A3B8]">Publish state<select value={publishState} onChange={(event) => { setPublishState(event.target.value as SystemEventPublishState | ''); setOffset(0); }} className="mt-2 min-h-11 w-full rounded-lg border border-[#334155] bg-[#0D131F] px-3 text-sm normal-case text-white"><option value="">All states</option><option value="published">Published</option><option value="suppressed">Suppressed</option><option value="pending">Pending</option></select></label>
          <label className="text-xs font-bold uppercase tracking-wider text-[#94A3B8]">Backfill<select value={backfillStatus} onChange={(event) => { setBackfillStatus(event.target.value as SystemEventBackfillStatus | ''); setOffset(0); }} className="mt-2 min-h-11 w-full rounded-lg border border-[#334155] bg-[#0D131F] px-3 text-sm normal-case text-white"><option value="">All statuses</option><option value="live">Live</option><option value="backfilled">Backfilled</option><option value="pending">Pending</option><option value="failed">Failed</option></select></label>
          <div className="flex items-end gap-2"><label className="min-w-0 flex-1 text-xs font-bold uppercase tracking-wider text-[#94A3B8]">Search<input value={searchDraft} onChange={(event) => setSearchDraft(event.target.value)} placeholder="ID, title, source" className="mt-2 min-h-11 w-full rounded-lg border border-[#334155] bg-[#0D131F] px-3 text-sm normal-case text-white" /></label><button type="submit" className="min-h-11 rounded-lg bg-[#F8C21A] px-4 font-bold text-[#171103]">Find</button></div>
        </form>
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-[#263042] pt-4"><p className="text-sm font-semibold text-[#CBD5E1]">{loading ? 'Loading ledger.' : `${page.total.toLocaleString()} matching event${page.total === 1 ? '' : 's'}`}</p><button type="button" onClick={reset} className="text-sm font-bold text-[#F8C21A] underline">Clear filters</button></div>
      </section>

      {error && <div role="alert" className="mt-5 rounded-xl border border-rose-400/40 bg-rose-400/10 p-4 text-rose-200">{error}</div>}
      {!loading && !error && page.items.length === 0 && <section className="mt-5 rounded-xl border border-dashed border-[#334155] p-8 text-center"><Database className="mx-auto h-8 w-8 text-[#64748B]" /><h2 className="mt-3 text-lg font-bold">No system events match these filters</h2></section>}

      <div className="mt-5 space-y-4">
        {page.items.map((item: AdminSystemEvent) => <article key={item.id} className="rounded-xl border border-[#263042] bg-[#161C28] p-5">
          <div className="flex flex-wrap items-start justify-between gap-3"><div className="min-w-0"><p className="text-xs font-bold uppercase tracking-[.14em] text-[#F8C21A]">{readable(item.event_type)}</p><h2 className="mt-2 text-xl font-bold leading-7">{item.headline}</h2><p className="mt-1 break-all text-xs text-[#64748B]">{item.id}</p></div><div className="flex flex-wrap gap-2"><span className={`rounded-full border px-2.5 py-1 text-xs font-bold ${stateClass(item.publish_state)}`}>{readable(item.publish_state)}</span><span className="rounded-full border border-sky-400/30 bg-sky-400/10 px-2.5 py-1 text-xs font-bold text-sky-200">{readable(item.backfill_status)}</span></div></div>
          <p className="mt-4 line-clamp-3 text-sm leading-6 text-[#CBD5E1]">{item.summary}</p>
          {item.suppression_reason && <div className="mt-4 flex gap-3 rounded-lg border border-rose-400/30 bg-rose-400/[.08] p-4 text-sm text-rose-200"><FileWarning className="h-5 w-5 shrink-0" /><div><p className="font-bold">Suppression reason</p><p className="mt-1">{readable(item.suppression_reason)}</p></div></div>}
          <dl className="mt-5 grid gap-4 text-sm text-[#94A3B8] sm:grid-cols-2 lg:grid-cols-4"><div><dt className="font-bold text-[#CBD5E1]">Source record</dt><dd className="mt-1 break-all">{readable(item.source_type)} #{item.source_record_id}</dd></div><div><dt className="font-bold text-[#CBD5E1]">Occurred</dt><dd className="mt-1">{formatDate(item.occurred_at)}</dd></div><div><dt className="font-bold text-[#CBD5E1]">{item.publish_state === 'suppressed' ? 'Imported' : 'Published'}</dt><dd className="mt-1">{formatDate(item.publish_state === 'suppressed' ? item.first_seen_at : item.published_at)}</dd></div><div><dt className="font-bold text-[#CBD5E1]">Last reconciled</dt><dd className="mt-1">{formatDate(item.last_seen_at)}</dd></div></dl>
          <div className="mt-5 flex flex-wrap gap-2 border-t border-[#263042] pt-4">{item.publish_state === 'published' && <Link to={`/?feed=${publicFeedFor(item.event_type)}`} className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-[#334155] px-3 text-sm font-bold hover:border-[#64748B]"><Database className="h-4 w-4" />View public feed</Link>}<a href={item.source_url} target="_blank" rel="noreferrer" className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-[#334155] px-3 text-sm font-bold hover:border-[#64748B]"><ExternalLink className="h-4 w-4" />{item.source_label}</a></div>
        </article>)}
      </div>

      <div className="mt-6 flex justify-between gap-3"><button type="button" disabled={offset === 0 || loading} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))} className="min-h-11 rounded-lg border border-[#334155] px-4 font-bold disabled:opacity-40">Previous</button><button type="button" disabled={!page.has_more || loading} onClick={() => setOffset(page.next_offset || offset + PAGE_SIZE)} className="min-h-11 rounded-lg border border-[#334155] px-4 font-bold disabled:opacity-40">Next</button></div>
    </div>
  </main>;
}

