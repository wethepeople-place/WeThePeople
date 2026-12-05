import { AnimatePresence, motion } from 'framer-motion';
import { ArrowRight, BarChart3, CalendarDays, CheckCircle2, ExternalLink, Landmark, ShieldCheck, Sparkles, Users, Vote } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import {
  fetchExternalForecasts,
  fetchOpenForecasts,
  setBillForecast,
  setElectionForecast,
  setExternalForecast,
  type ExternalForecastMarket,
  type ForecastMarket,
} from '../api/civic';
import { PoliticsSectorHeader } from '../components/SectorHeader';

type Filter = 'all' | 'bill' | 'election';
type Source = 'community' | 'polymarket';
type ExternalTopic = 'all' | 'geopolitics' | 'economy' | 'climate' | 'civic';

const EXTERNAL_TOPICS: Array<{ key: ExternalTopic; label: string }> = [
  { key: 'all', label: 'All markets' },
  { key: 'geopolitics', label: 'Geopolitics' },
  { key: 'economy', label: 'Economy' },
  { key: 'climate', label: 'Climate' },
  { key: 'civic', label: 'Civic policy' },
];

const STOP_WORDS = new Set(['a', 'an', 'and', 'as', 'at', 'be', 'before', 'by', 'for', 'from', 'in', 'is', 'it', 'of', 'on', 'or', 'the', 'this', 'to', 'will', 'with']);

const closeLabel = (value: string) => new Intl.DateTimeFormat('en-US', {
  month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC',
}).format(new Date(value));

const observedLabel = (value: string) => {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'recently' : new Intl.DateTimeFormat('en-US', {
    month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
  }).format(date);
};

const words = (value: string) => new Set(
  value.toLowerCase().replace(/[^a-z0-9]+/g, ' ').split(' ').filter((word) => word.length > 2 && !STOP_WORDS.has(word)),
);

const personNameFromSlug = (slug: string) => slug.split(/[_-]+/).filter(Boolean).map((part) => `${part[0]?.toUpperCase() || ''}${part.slice(1)}`).join(' ');

const includesPerson = (value: string, personId: string) => {
  const haystack = value.toLowerCase().replace(/[^a-z0-9]+/g, ' ');
  return personId.toLowerCase().split(/[_-]+/).filter(Boolean).every((part) => haystack.includes(part));
};

const externalTopic = (market: ExternalForecastMarket): Exclude<ExternalTopic, 'all'> => {
  const value = market.question.toLowerCase();
  if (/climate|energy|emission|weather|temperature|carbon|oil|gas/.test(value)) return 'climate';
  if (/rate|inflation|economy|gdp|tax|crypto|bitcoin|market|recession|fed|tariff/.test(value)) return 'economy';
  if (/election|congress|senate|house|speaker|president|governor|bill|court|law/.test(value)) return 'civic';
  return 'geopolitics';
};

const topicLabel = (market: ExternalForecastMarket) => EXTERNAL_TOPICS.find((item) => item.key === externalTopic(market))?.label || 'Geopolitics';

const relevanceScore = (external: ExternalForecastMarket, market: ForecastMarket) => {
  if (external.matched_market_id === market.id) return 100;
  const localWords = words(`${market.question} ${market.options.map((option) => option.label).join(' ')}`);
  const externalWords = words(external.question);
  let shared = 0;
  localWords.forEach((word) => { if (externalWords.has(word)) shared += word.length >= 7 ? 2 : 1; });
  return shared;
};

const optionClasses = (key: string, selected: boolean) => {
  const normalized = key.toLowerCase();
  if (normalized === 'yes') return selected
    ? 'border-emerald-400 bg-emerald-700 text-white ring-4 ring-emerald-950'
    : 'border-emerald-700 bg-[#0b2b20] text-emerald-300 hover:bg-[#103a2a]';
  if (normalized === 'no') return selected
    ? 'border-rose-400 bg-rose-700 text-white ring-4 ring-rose-950'
    : 'border-rose-700 bg-[#35131a] text-rose-300 hover:bg-[#481923]';
  return selected
    ? 'border-blue-300 bg-[#174f80] text-white ring-4 ring-blue-950'
    : 'border-[#315f8c] bg-[#10243b] text-blue-200 hover:bg-[#17324f]';
};

function SavedMoment({ label }: { label: string }) {
  return <AnimatePresence mode="wait">
    <motion.div
      key={label}
      initial={{ opacity: 0, y: 8, scale: .97 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0 }}
      className="relative mt-4 overflow-hidden rounded-2xl border border-emerald-700 bg-[#0b2b20] px-4 py-3 text-emerald-100"
    >
      <motion.span aria-hidden="true" initial={{ y: 20, opacity: 0 }} animate={{ y: -18, opacity: [0, 1, 0] }} transition={{ duration: .9 }} className="absolute right-12 top-4 h-2 w-2 rounded-full bg-[#dda91f]" />
      <motion.span aria-hidden="true" initial={{ y: 18, opacity: 0 }} animate={{ y: -15, opacity: [0, 1, 0] }} transition={{ duration: 1, delay: .08 }} className="absolute right-6 top-6 h-2 w-2 rounded-full bg-emerald-500" />
      <p className="flex items-center gap-2 font-black"><CheckCircle2 className="h-5 w-5" />You forecast {label}</p>
      <p className="mt-1 text-sm">Saved privately. You can change your choice until this forecast closes.</p>
    </motion.div>
  </AnimatePresence>;
}

function ExpertQuickRead({ title, bullets, source }: { title?: string | null; bullets?: string[]; source?: string | null }) {
  if (!bullets?.length) return null;
  return <section aria-label="Expert quick read" className="mt-4 rounded-2xl border border-[#294264] bg-[#111f34] p-4">
    <p className="text-xs font-black uppercase tracking-[.15em] text-blue-300">Expert quick read</p>
    {title && <h3 className="mt-1 font-black text-white">{title}</h3>}
    <ul className="mt-2 space-y-2 text-sm leading-6 text-slate-200">{bullets.slice(0, 5).map((bullet, index) => <li key={`${index}-${bullet}`} className="flex gap-2"><span aria-hidden="true" className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-[#dda91f]" /><span>{bullet}</span></li>)}</ul>
    {source && <p className="mt-3 text-xs font-semibold text-slate-400">Source: {source}</p>}
  </section>;
}

function ForecastFlow({ revealed }: { revealed: boolean }) {
  const steps = ['Read', 'Predict', 'Reveal', 'Compare', 'Next'];
  return <ol aria-label="Forecasting steps" className="mb-5 grid grid-cols-5 gap-1 rounded-2xl border border-slate-700 bg-[#091321] p-2">
    {steps.map((step, index) => {
      const complete = index < 2 || (revealed && index < 4);
      return <li key={step} className={`rounded-xl px-1 py-2 text-center text-[10px] font-black uppercase tracking-wide sm:text-xs ${complete ? 'bg-[#173e66] text-blue-100' : index === 4 ? 'text-blue-300' : 'text-slate-500'}`}>
        <span className="block text-[9px] font-bold text-slate-400">{index + 1}</span>{step}
      </li>;
    })}
  </ol>;
}

export default function ForecastDiscoveryPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const personId = searchParams.get('person_id') || '';
  const personName = searchParams.get('person_name') || (personId ? personNameFromSlug(personId) : '');
  const [source, setSource] = useState<Source>(searchParams.get('source') === 'polymarket' ? 'polymarket' : 'community');
  const [filter, setFilter] = useState<Filter>('all');
  const [externalTopicFilter, setExternalTopicFilter] = useState<ExternalTopic>('all');
  const [activeCommunityIndex, setActiveCommunityIndex] = useState(0);
  const [activeExternalIndex, setActiveExternalIndex] = useState(0);
  const [markets, setMarkets] = useState<ForecastMarket[]>([]);
  const [external, setExternal] = useState<ExternalForecastMarket[]>([]);
  const [externalTotal, setExternalTotal] = useState(0);
  const [visibleExternal, setVisibleExternal] = useState(10);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [externalError, setExternalError] = useState(false);
  const [savingKey, setSavingKey] = useState('');
  const [notices, setNotices] = useState<Record<string, string>>({});
  const [showAllPeople, setShowAllPeople] = useState(!personId);

  useEffect(() => {
    setLoading(true); setError('');
    fetchOpenForecasts()
      .then((data) => setMarkets(data.items))
      .catch((reason) => { setMarkets([]); setError(reason instanceof Error ? reason.message : 'Forecasts could not be loaded.'); })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    fetchExternalForecasts(50).then((data) => {
      setExternal(data.items.filter((item) => Array.isArray(item.outcomes)));
      setExternalTotal(data.total);
      setExternalError(false);
    }).catch(() => { setExternal([]); setExternalTotal(0); setExternalError(true); });
  }, []);

  const personMarkets = useMemo(() => !personId || showAllPeople ? markets : markets.filter((market) => includesPerson(
    `${market.question} ${market.options.map((option) => option.label).join(' ')}`, personId,
  )), [markets, personId, showAllPeople]);

  const filteredMarkets = useMemo(() => personMarkets.filter((market) => filter === 'all' || market.market_type === filter), [personMarkets, filter]);
  const personExternal = useMemo(() => !personId || showAllPeople ? external : external.filter((market) => includesPerson(market.question, personId)), [external, personId, showAllPeople]);
  const filteredExternal = useMemo(() => personExternal.filter((market) => externalTopicFilter === 'all' || externalTopic(market) === externalTopicFilter), [personExternal, externalTopicFilter]);

  useEffect(() => { setActiveCommunityIndex(0); }, [filter, personId, showAllPeople]);
  useEffect(() => { setActiveExternalIndex(0); }, [externalTopicFilter, personId, showAllPeople]);

  const selectSource = (nextSource: Source) => {
    setSource(nextSource);
    const next = new URLSearchParams(searchParams);
    next.set('source', nextSource);
    setSearchParams(next, { replace: true });
  };

  const saveNotice = (key: string, message: string) => setNotices((current) => ({ ...current, [key]: message }));

  async function chooseCommunity(market: ForecastMarket, optionKey: string) {
    const key = `community-${market.id}`;
    setSavingKey(key); saveNotice(key, '');
    try {
      const result = market.market_type === 'bill'
        ? await setBillForecast(market.subject_id, optionKey)
        : await setElectionForecast(market.subject_id, optionKey);
      setMarkets((current) => current.map((item) => item.id === result.id ? result : item));
      saveNotice(key, 'saved');
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : '';
      saveNotice(key, /401|not authenticated|authentication required/i.test(message) ? 'Sign in to save your forecast.' : (message || 'Forecast could not be saved.'));
    } finally {
      setSavingKey('');
    }
  }

  async function chooseExternal(market: ExternalForecastMarket, optionKey: string) {
    const key = `external-${market.id}`;
    setSavingKey(key); saveNotice(key, '');
    try {
      const result = await setExternalForecast(market.id, optionKey);
      setExternal((current) => current.map((item) => item.id === result.id ? result : item));
      saveNotice(key, 'saved');
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : '';
      saveNotice(key, /401|not authenticated|authentication required/i.test(message) ? 'Sign in to save your forecast.' : (message || 'Forecast could not be saved.'));
    } finally {
      setSavingKey('');
    }
  }

  const activeCommunity = Math.min(activeCommunityIndex, Math.max(filteredMarkets.length - 1, 0));
  const visibleExternalMarkets = filteredExternal.slice(0, visibleExternal);
  const activeExternal = Math.min(activeExternalIndex, Math.max(visibleExternalMarkets.length - 1, 0));
  const nextCommunity = () => setActiveCommunityIndex((current) => filteredMarkets.length ? (current + 1) % filteredMarkets.length : 0);
  const nextExternal = () => setActiveExternalIndex((current) => visibleExternalMarkets.length ? (current + 1) % visibleExternalMarkets.length : 0);

  const returnTo = encodeURIComponent(`${window.location.pathname}${window.location.search}`);

  return <div className="min-h-screen bg-[#070d17] text-slate-100">
    <PoliticsSectorHeader />
    <main className="pb-28 md:pb-16">
    <header className="border-b border-slate-800 bg-[#070d17] px-5 py-7 text-white"><div className="mx-auto max-w-5xl">
      <p className="text-xs font-black uppercase tracking-[.18em] text-blue-300">Civic Forecasts</p>
      <h1 className="mt-1 text-3xl font-black sm:text-5xl">Make your call. Then compare.</h1>
      <p className="mt-3 max-w-2xl leading-7 text-slate-300">Forecast what happens next, see where the community stands, and compare your view with live Polymarket probabilities.</p>
    </div></header>

    <div className="mx-auto max-w-5xl px-4 py-5 sm:px-6">
      {personId && <section className="mb-4 rounded-2xl border border-[#294264] bg-[#111f34] p-4">
        <p className="text-xs font-black uppercase tracking-[.16em] text-blue-300">Representative forecast trail</p>
        <h2 className="mt-1 text-xl font-black">Forecasts involving {personName}</h2>
        {!showAllPeople && personMarkets.length === 0 && personExternal.length === 0 && <p className="mt-2 text-sm text-slate-300">No open forecast currently names {personName}. We will not pretend unrelated questions are a match.</p>}
        {!showAllPeople && <button type="button" onClick={() => setShowAllPeople(true)} className="mt-3 min-h-11 rounded-xl bg-[#174f80] px-4 font-bold text-white">View all open forecasts</button>}
      </section>}

      <section className="rounded-2xl border border-[#29384d] bg-[#0d1726] p-5 shadow-sm"><div className="flex items-start gap-3">
        <ShieldCheck className="mt-1 h-5 w-5 shrink-0 text-emerald-400" />
        <div><h2 className="font-bold text-white">Your choice stays private</h2><p className="mt-1 text-sm leading-6 text-slate-300">Community totals appear only after five people participate. Forecasts are not polls, endorsements, official results, or voting advice. Polymarket prices are external market signals, not facts or WeThePeople results.</p></div>
      </div></section>

      <div aria-label="Forecast source" className="mt-5 grid grid-cols-2 gap-2 rounded-2xl border border-slate-800 bg-[#0b1421] p-1.5">
        <button type="button" aria-pressed={source === 'community'} onClick={() => selectSource('community')} className={`min-h-12 rounded-xl px-3 font-black transition ${source === 'community' ? 'bg-[#174f80] text-white shadow-sm' : 'text-slate-300'}`}><span className="inline-flex items-center gap-2"><Users className="h-4 w-4" />WeThePeople <span className="rounded-full bg-black/20 px-2 py-0.5 text-xs">{markets.length}</span></span></button>
        <button type="button" aria-pressed={source === 'polymarket'} onClick={() => selectSource('polymarket')} className={`min-h-12 rounded-xl px-3 font-black transition ${source === 'polymarket' ? 'bg-[#174f80] text-white shadow-sm' : 'text-slate-300'}`}><span className="inline-flex items-center gap-2"><BarChart3 className="h-4 w-4" />Polymarket <span className="rounded-full bg-black/20 px-2 py-0.5 text-xs">{externalTotal}</span></span></button>
      </div>

      {source === 'community' && <>
        <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div aria-label="Forecast type" className="flex gap-2 overflow-x-auto pb-1">{(['all', 'bill', 'election'] as const).map((item) => <button key={item} type="button" aria-pressed={filter === item} onClick={() => setFilter(item)} className={`min-h-11 shrink-0 rounded-full px-5 font-bold ${filter === item ? 'bg-[#174f80] text-white' : 'border border-slate-700 bg-[#0d1726] text-blue-300'}`}>{item === 'all' ? 'All open' : item === 'bill' ? 'Bills' : 'Elections'}</button>)}</div>
          {!loading && !error && filteredMarkets.length > 0 && <p className="text-xs font-bold uppercase tracking-wider text-slate-400">Forecast {activeCommunity + 1} of {filteredMarkets.length}</p>}
        </div>
        {loading && <p role="status" className="mt-8 text-slate-300">Loading open civic questions.</p>}
        {error && <p role="alert" className="mt-8 rounded-xl border border-rose-900 bg-[#35131a] p-4 text-rose-200">Forecast discovery is temporarily unavailable. No choices or participation data were exposed.</p>}
        {!loading && !error && filteredMarkets.length === 0 && <section className="mt-6 rounded-2xl border border-dashed border-slate-700 bg-[#0d1726] p-8 text-center"><h2 className="text-xl font-bold">No matching open forecasts</h2><p className="mt-2 text-slate-300">Try another category or view all open forecasts.</p></section>}

        <div className="mt-5 grid gap-5 lg:grid-cols-[minmax(0,1.65fr)_minmax(280px,.75fr)] lg:items-start">
        <section aria-label="Open forecasts" className="min-w-0">{filteredMarkets.slice(activeCommunity, activeCommunity + 1).map((market) => {
          const index = activeCommunity;
          const visible = market.response_count !== null;
          const selected = market.options.find((option) => option.key === market.current_user_choice);
          const destination = market.market_type === 'bill' ? `/politics/bill/${encodeURIComponent(market.subject_id)}` : market.source_url;
          const related = external.map((item) => ({ item, score: relevanceScore(item, market) })).filter(({ score }) => score >= 2).sort((a, b) => b.score - a.score).slice(0, 3).map(({ item }) => item);
          const key = `community-${market.id}`;
          const notice = notices[key];
          return <article id={`community-card-${index}`} key={market.id} className="scroll-mt-24 rounded-3xl border border-[#2a3a52] bg-[#0d1726] p-5 shadow-sm sm:p-6">
            <ForecastFlow revealed={Boolean(selected)} />
            <div className="flex flex-wrap items-center justify-between gap-3"><span className="inline-flex items-center gap-2 text-xs font-black uppercase tracking-widest text-blue-300">{market.market_type === 'bill' ? <Landmark aria-hidden="true" className="h-4 w-4" /> : <Vote aria-hidden="true" className="h-4 w-4" />}{market.market_type}</span><span className="inline-flex items-center gap-1 text-xs text-slate-400"><CalendarDays aria-hidden="true" className="h-4 w-4" />Closes {closeLabel(market.closes_at)}</span></div>
            <h2 className="mt-3 text-2xl font-black leading-8">{market.question}</h2>
            <ExpertQuickRead title={market.context_title} bullets={market.context_bullets} source={market.context_source} />
            <p className="mt-2 text-sm text-slate-300">Make your forecast before seeing related market odds.</p>
            <div role="group" aria-label={`Predict: ${market.question}`} aria-busy={savingKey === key} className={`mt-5 grid gap-3 ${market.options.length === 2 ? 'grid-cols-2' : 'sm:grid-cols-2'}`}>
              {market.options.map((option) => <motion.button whileTap={{ scale: .96 }} key={option.key} type="button" aria-label={`Predict ${option.label}`} aria-pressed={market.current_user_choice === option.key} disabled={savingKey === key} onClick={() => chooseCommunity(market, option.key)} className={`min-h-14 rounded-2xl border-2 px-4 text-base font-black transition disabled:cursor-wait disabled:opacity-70 ${optionClasses(option.key, market.current_user_choice === option.key)}`}>{option.label}{option.party ? ` - ${option.party}` : ''}</motion.button>)}
            </div>
            {selected && <SavedMoment label={selected.label} />}
            {notice && notice !== 'saved' && <p role="status" className="mt-3 rounded-xl border border-amber-800 bg-[#2b2411] p-3 text-sm font-semibold text-amber-200">{notice} {notice.startsWith('Sign in') && <Link className="underline" to={`/login?next=${returnTo}`}>Sign in</Link>}</p>}
            {selected ? <section aria-label="Forecast comparison" className="mt-5 rounded-2xl bg-slate-950 p-4 text-white sm:p-5">
              <p className="flex items-center gap-2 text-xs font-black uppercase tracking-[.16em] text-slate-300"><Sparkles className="h-4 w-4 text-[#dda91f]" />Now compare</p>
              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                <div className="rounded-xl bg-white/10 p-4"><p className="text-xs font-bold uppercase tracking-wider text-slate-300">WeThePeople community</p>{visible ? <div className="mt-3 space-y-2">{market.options.map((option) => <div key={option.key} className="flex justify-between gap-4"><span>{option.label}</span><strong>{option.share}%</strong></div>)}</div> : <p className="mt-2 text-sm leading-6 text-slate-200">Still private. Totals unlock after {market.privacy_threshold} participants.</p>}</div>
                <div className="rounded-xl bg-white/10 p-4"><p className="text-xs font-bold uppercase tracking-wider text-slate-300">Related Polymarket odds</p>{related[0] ? <><p className="mt-2 text-sm font-bold leading-5">{related[0].question}</p><div className="mt-3 flex flex-wrap gap-2">{related[0].outcomes.map((outcome) => <span key={outcome.key} className="rounded-full bg-white px-3 py-1 text-xs font-black text-slate-950">{outcome.label} {outcome.probability}%</span>)}</div></> : <p className="mt-2 text-sm leading-6 text-slate-200">No trustworthy related Polymarket question is currently available.</p>}</div>
              </div>
              {related.length > 1 && <div className="mt-4 border-t border-white/15 pt-4"><p className="text-xs font-bold uppercase tracking-wider text-slate-300">More related questions</p>{related.slice(1).map((item) => <button key={item.id} type="button" onClick={() => { selectSource('polymarket'); setVisibleExternal(Math.max(visibleExternal, external.indexOf(item) + 1)); }} className="mt-2 flex w-full items-center justify-between gap-3 rounded-xl bg-white/10 px-3 py-3 text-left text-sm font-bold hover:bg-white/15"><span>{item.question}</span><ArrowRight className="h-4 w-4 shrink-0" /></button>)}</div>}
            </section> : related.length > 0 && <p className="mt-4 flex items-center gap-2 rounded-xl border border-amber-800 bg-[#2b2411] px-3 py-2 text-sm font-bold text-amber-200"><Sparkles className="h-4 w-4" />Related Polymarket odds are ready after your forecast.</p>}
            <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-slate-700 pt-4">{market.market_type === 'bill' ? <Link to={destination} className="inline-flex min-h-11 items-center font-bold text-[#ffc84a] underline">Open tracked bill</Link> : <a href={destination} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center gap-2 font-bold text-[#ffc84a] underline">Official election source <ExternalLink className="h-4 w-4" /></a>}{filteredMarkets.length > 1 && <button type="button" onClick={nextCommunity} className="inline-flex min-h-11 items-center gap-2 rounded-xl bg-[#174f80] px-4 font-bold text-white">Next forecast <ArrowRight className="h-4 w-4" /></button>}</div>
          </article>;
        })}</section>
        {filteredMarkets.length > 1 && <aside aria-label="Up next in community forecasts" className="rounded-3xl border border-[#2a3a52] bg-[#0b1421] p-4 lg:sticky lg:top-24">
          <div className="flex items-center justify-between gap-3"><h2 className="text-lg font-black">Up next</h2><span className="rounded-full bg-[#173e66] px-2.5 py-1 text-xs font-bold text-blue-100">{filteredMarkets.length} questions</span></div>
          <div className="mt-3 grid gap-2">{filteredMarkets.map((market, index) => <button key={market.id} type="button" aria-pressed={index === activeCommunity} onClick={() => setActiveCommunityIndex(index)} className={`rounded-2xl border p-3 text-left transition ${index === activeCommunity ? 'border-blue-400 bg-[#173e66]' : 'border-slate-700 bg-[#111f34] hover:border-slate-500'}`}>
            <span className="flex items-center justify-between gap-2 text-[11px] font-black uppercase tracking-wider text-blue-300"><span>{market.market_type}</span><span>{market.response_count === null ? `${market.privacy_threshold}+ to reveal` : `${market.response_count} calls`}</span></span>
            <span className="mt-2 block text-sm font-bold leading-5 text-white">{market.question}</span>
            <span className="mt-2 block text-xs text-slate-400">Closes {closeLabel(market.closes_at)}</span>
          </button>)}</div>
        </aside>}
        </div>
      </>}

      {source === 'polymarket' && <section className="mt-5" aria-labelledby="external-forecast-heading">
        <p className="text-xs font-black uppercase tracking-[.18em] text-blue-300">External market signal</p>
        <h2 id="external-forecast-heading" className="mt-1 text-2xl font-black">Forecast first. Then reveal the odds.</h2>
        <p className="mt-2 text-sm leading-6 text-slate-300">Your WeThePeople choice is private and involves no money. After you choose, we reveal Polymarket's current trading probability so you can compare.</p>
        {externalError && <p className="mt-4 rounded-xl border border-amber-800 bg-[#2b2411] p-4 text-sm text-amber-200">External market data is temporarily unavailable. Community Forecasts are unaffected.</p>}
        {!externalError && personExternal.length === 0 && <p className="mt-4 rounded-xl border border-dashed border-slate-700 bg-[#0d1726] p-5 text-slate-300">No matching external markets currently pass the automated quality checks.</p>}
        {!externalError && personExternal.length > 0 && <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div aria-label="Polymarket topics" className="flex gap-2 overflow-x-auto pb-1">{EXTERNAL_TOPICS.map((item) => <button key={item.key} type="button" aria-pressed={externalTopicFilter === item.key} onClick={() => setExternalTopicFilter(item.key)} className={`min-h-11 shrink-0 rounded-full px-4 text-sm font-bold ${externalTopicFilter === item.key ? 'bg-[#174f80] text-white' : 'border border-slate-700 bg-[#0d1726] text-blue-300'}`}>{item.label}</button>)}</div>
          {visibleExternalMarkets.length > 0 && <p className="text-xs font-bold uppercase tracking-wider text-slate-400">Forecast {activeExternal + 1} of {filteredExternal.length}</p>}
        </div>}
        {!externalError && personExternal.length > 0 && filteredExternal.length === 0 && <p className="mt-4 rounded-xl border border-dashed border-slate-700 bg-[#0d1726] p-5 text-slate-300">No external forecasts match this topic right now.</p>}
        <div className="mt-4 grid gap-5 lg:grid-cols-[minmax(0,1.65fr)_minmax(280px,.75fr)] lg:items-start">
        <div className="min-w-0">{visibleExternalMarkets.slice(activeExternal, activeExternal + 1).map((market) => {
          const index = activeExternal;
          const selected = market.outcomes.find((outcome) => outcome.key === market.current_user_choice);
          const key = `external-${market.id}`;
          const notice = notices[key];
          return <article id={`external-card-${index}`} key={market.id} className="scroll-mt-24 rounded-3xl border border-[#2a3a52] bg-[#0d1726] p-5 shadow-sm sm:p-6">
            <ForecastFlow revealed={Boolean(selected)} />
              <div className="flex flex-wrap items-center justify-between gap-2"><span className="text-xs font-black uppercase tracking-widest text-blue-300">Polymarket - external odds</span><span className="text-xs text-slate-400">Checked {observedLabel(market.observed_at)}</span></div>
            <div className="mt-3 flex flex-wrap items-center gap-2"><span className="rounded-full border border-slate-600 px-2.5 py-1 text-[11px] font-black uppercase tracking-wider text-slate-300">{topicLabel(market)}</span><span className="text-xs text-slate-400">Closes {closeLabel(market.closes_at)}</span></div>
            <h3 className="mt-3 text-2xl font-black leading-8">{market.question}</h3>
            <ExpertQuickRead title={market.context_title} bullets={market.context_bullets} source={market.context_source} />
            <p className="mt-4 text-xs font-black uppercase tracking-wider text-slate-300">Your WeThePeople forecast</p>
            <div role="group" aria-label={`Predict: ${market.question}`} aria-busy={savingKey === key} className={`mt-2 grid gap-3 ${market.outcomes.length === 2 ? 'grid-cols-2' : 'sm:grid-cols-2'}`}>{market.outcomes.map((outcome) => <motion.button whileTap={{ scale: .96 }} key={outcome.key} type="button" aria-label={`Predict ${outcome.label}: ${market.question}`} aria-pressed={market.current_user_choice === outcome.key} disabled={savingKey === key} onClick={() => chooseExternal(market, outcome.key)} className={`min-h-14 rounded-2xl border-2 px-4 text-base font-black transition disabled:cursor-wait disabled:opacity-70 ${optionClasses(outcome.key, market.current_user_choice === outcome.key)}`}>{outcome.label}</motion.button>)}</div>
            {selected && <SavedMoment label={selected.label} />}
            {notice && notice !== 'saved' && <p role="status" className="mt-3 rounded-xl border border-amber-800 bg-[#2b2411] p-3 text-sm font-semibold text-amber-200">{notice} {notice.startsWith('Sign in') && <Link className="underline" to={`/login?next=${returnTo}`}>Sign in</Link>}</p>}
            {selected ? <section aria-label="Polymarket comparison" className="mt-5 rounded-2xl bg-slate-950 p-4 text-white sm:p-5">
              <p className="flex items-center gap-2 text-xs font-black uppercase tracking-[.16em] text-slate-300"><Sparkles className="h-4 w-4 text-[#dda91f]" />Market odds revealed</p>
              <div className="mt-4 space-y-3">{market.outcomes.map((outcome) => <div key={outcome.key}><div className="flex justify-between gap-4 text-sm"><strong>{outcome.label}</strong><span className="font-black">{outcome.probability}%</span></div><div className="mt-2 h-2 overflow-hidden rounded-full bg-white/15"><motion.div initial={{ width: 0 }} animate={{ width: `${outcome.probability}%` }} transition={{ duration: .55 }} className={`h-full rounded-full ${outcome.key === 'no' ? 'bg-rose-500' : 'bg-emerald-500'}`} /></div></div>)}</div>
                <p className="mt-4 text-xs leading-5 text-slate-300">Volume ${Math.round(market.volume).toLocaleString()} | Liquidity ${Math.round(market.liquidity).toLocaleString()} | Closes {closeLabel(market.closes_at)}</p>
                <p className="mt-2 text-xs text-slate-300">{market.response_count === null ? `WeThePeople community totals unlock after ${market.privacy_threshold} participants.` : `${market.response_count} WeThePeople responses - community threshold met`}</p>
            </section> : <p className="mt-4 rounded-xl border border-slate-700 bg-[#111f34] px-3 py-3 text-center text-sm font-bold text-slate-300">Choose first to reveal the current market probabilities.</p>}
            <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-slate-700 pt-4"><a href={market.source_url} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center gap-2 font-bold text-[#ffc84a] underline">Market details and resolution rules <ExternalLink className="h-4 w-4" /></a>{visibleExternalMarkets.length > 1 && <button type="button" onClick={nextExternal} className="inline-flex min-h-11 items-center gap-2 rounded-xl bg-[#174f80] px-4 font-bold text-white">Next forecast <ArrowRight className="h-4 w-4" /></button>}</div>
          </article>;
        })}</div>
        {visibleExternalMarkets.length > 1 && <aside aria-label="Up next in Polymarket forecasts" className="rounded-3xl border border-[#2a3a52] bg-[#0b1421] p-4 lg:sticky lg:top-24">
          <div className="flex items-center justify-between gap-3"><h3 className="text-lg font-black">Up next</h3><span className="rounded-full bg-[#173e66] px-2.5 py-1 text-xs font-bold text-blue-100">{filteredExternal.length} questions</span></div>
          <div className="mt-3 grid max-h-[42rem] gap-2 overflow-y-auto pr-1">{visibleExternalMarkets.map((market, index) => <button key={market.id} type="button" aria-pressed={index === activeExternal} onClick={() => setActiveExternalIndex(index)} className={`rounded-2xl border p-3 text-left transition ${index === activeExternal ? 'border-blue-400 bg-[#173e66]' : 'border-slate-700 bg-[#111f34] hover:border-slate-500'}`}>
            <span className="flex items-center justify-between gap-2 text-[11px] font-black uppercase tracking-wider text-blue-300"><span>{topicLabel(market)}</span><span>{market.response_count === null ? 'Blind call' : `${market.response_count} calls`}</span></span>
            <span className="mt-2 block text-sm font-bold leading-5 text-white">{market.question}</span>
            <span className="mt-2 block text-xs text-slate-400">Closes {closeLabel(market.closes_at)}</span>
          </button>)}</div>
          {visibleExternal < filteredExternal.length && <button type="button" onClick={() => setVisibleExternal((current) => current + 10)} className="mt-3 flex min-h-11 w-full items-center justify-center rounded-xl border border-blue-500 font-bold text-blue-300">Show 10 more</button>}
        </aside>}
        </div>
      </section>}

      <Link to="/act" className="mt-8 flex min-h-12 items-center justify-center rounded-xl border border-blue-500 font-bold text-blue-300">Back to ACT</Link>
    </div>
    </main>
  </div>;
}




