import { AnimatePresence, motion } from 'framer-motion';
import { ArrowRight, CheckCircle2, ExternalLink, ShieldCheck, Sparkles, Users, Vote } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';

import {
  fetchExternalForecasts,
  fetchOpenForecasts,
  setBillForecast,
  setCommunityForecast,
  setElectionForecast,
  setExternalForecast,
  type ExternalForecastMarket,
  type ForecastMarket,
} from '../api/civic';
import { fetchIssueAgenda, type AgendaTopic } from '../api/issues';
import CommunityForecastComposer from '../components/CommunityForecastComposer';
import { PoliticsSectorHeader } from '../components/SectorHeader';

type ExternalTopic = 'all' | 'geopolitics' | 'economy' | 'climate' | 'civic';

const EXTERNAL_PAGE_SIZE = 100;

const EXTERNAL_TOPICS: Array<{ key: ExternalTopic; label: string }> = [
  { key: 'all', label: 'All topics' },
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

const communityTopic = (market: ForecastMarket): Exclude<ExternalTopic, 'all'> => {
  const value = `${market.question} ${market.context_title || ''} ${(market.context_bullets || []).join(' ')}`.toLowerCase();
  if (/climate|energy|emission|weather|temperature|carbon|oil|gas/.test(value)) return 'climate';
  if (/rate|inflation|economy|gdp|tax|crypto|market|recession|fed|tariff|jobs|housing/.test(value)) return 'economy';
  if (market.market_type === 'election' || /ukraine|russia|china|israel|iran|foreign|international/.test(value)) return 'geopolitics';
  return 'civic';
};

const communityTopicLabel = (market: ForecastMarket) => market.topic_slug
  ? personNameFromSlug(market.topic_slug)
  : EXTERNAL_TOPICS.find((item) => item.key === communityTopic(market))?.label || 'Civic policy';

const relevanceScore = (external: ExternalForecastMarket, market: ForecastMarket) => {
  if (external.matched_market_id === market.id) return 100;
  const localWords = words(`${market.question} ${market.options.map((option) => option.label).join(' ')}`);
  const externalWords = words(external.question);
  let shared = 0;
  localWords.forEach((word) => { if (externalWords.has(word)) shared += word.length >= 7 ? 2 : 1; });
  return shared;
};

const optionClasses = (key: string, selected: boolean) => {
  return selected
    ? 'border-[#B4C5FF] bg-[#2563EB] text-[#EEEFFF] ring-2 ring-[#B4C5FF]/30'
    : 'border-[#434655] bg-[#222A3D] text-[#DAE2FD] hover:border-[#8D90A0] hover:bg-[#2D3449]';
};

function SavedMoment({ label }: { label: string }) {
  return <AnimatePresence mode="wait">
    <motion.div
      key={label}
      initial={{ opacity: 0, y: 8, scale: .97 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0 }}
      className="relative mt-4 overflow-hidden rounded-lg border border-[#4FDBC8]/50 bg-[#131B2E] px-4 py-3 text-[#DAE2FD]"
    >
      <motion.span aria-hidden="true" initial={{ y: 20, opacity: 0 }} animate={{ y: -18, opacity: [0, 1, 0] }} transition={{ duration: .9 }} className="absolute right-12 top-4 h-2 w-2 rounded-full bg-[#dda91f]" />
      <motion.span aria-hidden="true" initial={{ y: 18, opacity: 0 }} animate={{ y: -15, opacity: [0, 1, 0] }} transition={{ duration: 1, delay: .08 }} className="absolute right-6 top-6 h-2 w-2 rounded-full bg-emerald-500" />
      <p className="flex items-center gap-2 font-semibold"><CheckCircle2 className="h-5 w-5 text-[#4FDBC8]" />You forecast {label}</p>
      <p className="mt-1 text-sm text-[#C3C6D7]">Saved privately. You can change your choice until this forecast closes.</p>
    </motion.div>
  </AnimatePresence>;
}

function ExpertQuickRead({ title, bullets, source }: { title?: string | null; bullets?: string[]; source?: string | null }) {
  if (!bullets?.length) return null;
  return <section aria-label="Expert quick read" className="mt-4 rounded-xl border border-[#434655] bg-[#131B2E] p-4">
    <p className="flex items-center gap-2 text-sm font-semibold text-[#F7BE1D]"><Sparkles className="h-4 w-4" />Expert quick read</p>
    {title && <h3 className="mt-1 font-semibold text-[#DAE2FD]">{title}</h3>}
    <ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-5 text-[#C3C6D7]">{bullets.slice(0, 5).map((bullet, index) => <li key={`${index}-${bullet}`}>{bullet}</li>)}</ul>
    {source && <p className="mt-2 text-xs font-medium text-[#8D90A0]">Source: {source}</p>}
  </section>;
}

function ForecastFlow({ revealed }: { revealed: boolean }) {
  const steps = ['Read', 'Predict', 'Reveal', 'Compare', 'Next'];
  return <ol aria-label="Forecasting steps" className="mb-4 grid grid-cols-5 gap-1 rounded-xl border border-[#434655] bg-[#131B2E] p-2">
    {steps.map((step, index) => {
      const complete = index < 2 || (revealed && index < 4);
      return <li key={step} className={`rounded px-1 py-2 text-center text-[11px] font-semibold sm:text-xs ${index === 1 && !revealed ? 'bg-[#2563EB] text-[#EEEFFF]' : complete ? 'bg-[#222A3D] text-[#DAE2FD]' : 'text-[#8D90A0]'}`}>
        <span className="sr-only">Step {index + 1}: </span>{step}
      </li>;
    })}
  </ol>;
}

export default function ForecastDiscoveryPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const issueSlug = searchParams.get('issue') || '';
  const issueName = issueSlug ? personNameFromSlug(issueSlug) : '';
  const personId = searchParams.get('person_id') || '';
  const personName = searchParams.get('person_name') || (personId ? personNameFromSlug(personId) : '');
  const [filter, setFilter] = useState<ExternalTopic>('all');
  const [externalTopicFilter, setExternalTopicFilter] = useState<ExternalTopic>('all');
  const [activeCommunityIndex, setActiveCommunityIndex] = useState(0);
  const [activeExternalIndex, setActiveExternalIndex] = useState(0);
  const [markets, setMarkets] = useState<ForecastMarket[]>([]);
  const [external, setExternal] = useState<ExternalForecastMarket[]>([]);
  const [externalTotal, setExternalTotal] = useState(0);
  const [externalOffset, setExternalOffset] = useState(0);
  const [visibleExternal, setVisibleExternal] = useState(10);
  const [externalLoadingMore, setExternalLoadingMore] = useState(false);
  const [externalLoadMoreError, setExternalLoadMoreError] = useState('');
  const [forecastTopics, setForecastTopics] = useState<AgendaTopic[]>([]);
  const [topicsError, setTopicsError] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [externalError, setExternalError] = useState(false);
  const [savingKey, setSavingKey] = useState('');
  const [notices, setNotices] = useState<Record<string, string>>({});
  const [showAllPeople, setShowAllPeople] = useState(!personId);
  const communityForecastRef = useRef<HTMLElement | null>(null);
  const externalForecastRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let active = true;
    fetchIssueAgenda()
      .then((agenda) => { if (active) { setForecastTopics(agenda.items); setTopicsError(false); } })
      .catch(() => { if (active) { setForecastTopics([]); setTopicsError(true); } });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    setLoading(true); setError(''); setMarkets([]); setFilter('all'); setActiveCommunityIndex(0);
    fetchOpenForecasts(undefined, issueSlug || undefined)
      .then((data) => setMarkets(data.items))
      .catch((reason) => { setMarkets([]); setError(reason instanceof Error ? reason.message : 'Forecasts could not be loaded.'); })
      .finally(() => setLoading(false));
  }, [issueSlug]);

  useEffect(() => {
    setExternal([]); setExternalTotal(0); setExternalOffset(0); setVisibleExternal(10); setExternalTopicFilter('all'); setActiveExternalIndex(0);
    fetchExternalForecasts(EXTERNAL_PAGE_SIZE, 0, issueSlug || undefined).then((data) => {
      setExternal(data.items.filter((item) => Array.isArray(item.outcomes)));
      setExternalTotal(data.total);
      setExternalOffset((data.offset ?? 0) + data.items.length);
      setExternalError(false);
    }).catch(() => { setExternal([]); setExternalTotal(0); setExternalError(true); });
  }, [issueSlug]);

  const personMarkets = useMemo(() => !personId || showAllPeople ? markets : markets.filter((market) => includesPerson(
    `${market.question} ${market.options.map((option) => option.label).join(' ')}`, personId,
  )), [markets, personId, showAllPeople]);

  const filteredMarkets = useMemo(() => personMarkets.filter((market) => filter === 'all' || communityTopic(market) === filter), [personMarkets, filter]);
  const personExternal = useMemo(() => !personId || showAllPeople ? external : external.filter((market) => includesPerson(market.question, personId)), [external, personId, showAllPeople]);
  const filteredExternal = useMemo(() => personExternal.filter((market) => externalTopicFilter === 'all' || externalTopic(market) === externalTopicFilter), [personExternal, externalTopicFilter]);

  useEffect(() => { setActiveCommunityIndex(0); }, [filter, personId, showAllPeople]);
  useEffect(() => { setActiveExternalIndex(0); }, [externalTopicFilter, personId, showAllPeople]);

  const saveNotice = (key: string, message: string) => setNotices((current) => ({ ...current, [key]: message }));

  const selectForecastTopic = (slug: string) => {
    navigate(slug ? `/forecasts?issue=${encodeURIComponent(slug)}` : '/forecasts');
  };

  async function chooseCommunity(market: ForecastMarket, optionKey: string) {
    const key = `community-${market.id}`;
    setSavingKey(key); saveNotice(key, '');
    try {
      const result = market.market_type === 'bill'
        ? await setBillForecast(market.subject_id, optionKey)
        : market.market_type === 'community'
          ? await setCommunityForecast(market.id, optionKey)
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
  const scrollForecastIntoView = (target: HTMLElement | null) => {
    const scroll = () => target?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    if (typeof window.requestAnimationFrame === 'function') window.requestAnimationFrame(scroll);
    else window.setTimeout(scroll, 0);
  };
  const showCommunityForecast = (index: number) => {
    setActiveCommunityIndex(index);
    scrollForecastIntoView(communityForecastRef.current);
  };
  const showExternalForecast = (index: number) => {
    setVisibleExternal((current) => Math.max(current, index + 1));
    setActiveExternalIndex(index);
    scrollForecastIntoView(externalForecastRef.current);
  };
  const nextCommunity = () => showCommunityForecast(filteredMarkets.length ? (activeCommunity + 1) % filteredMarkets.length : 0);
  const matchesSelectedExternalMarket = (market: ExternalForecastMarket) => {
    const matchesPerson = !personId || showAllPeople || includesPerson(market.question, personId);
    return matchesPerson && (externalTopicFilter === 'all' || externalTopic(market) === externalTopicFilter);
  };
  const nextExternal = async () => {
    if (externalLoadingMore) return;
    const nextIndex = activeExternal + 1;
    if (nextIndex < filteredExternal.length) {
      showExternalForecast(nextIndex);
      return;
    }
    if (externalOffset >= externalTotal) {
      if (filteredExternal.length > 1) showExternalForecast(0);
      return;
    }

    setExternalLoadingMore(true);
    setExternalLoadMoreError('');
    let offset = externalOffset;
    let total = externalTotal;
    const collected: ExternalForecastMarket[] = [];
    let foundMatch = false;
    try {
      while (offset < total && !foundMatch) {
        const data = await fetchExternalForecasts(EXTERNAL_PAGE_SIZE, offset, issueSlug || undefined);
        const page = data.items.filter((item) => Array.isArray(item.outcomes));
        collected.push(...page);
        foundMatch = page.some(matchesSelectedExternalMarket);
        total = data.total;
        const nextOffset = (data.offset ?? offset) + data.items.length;
        if (nextOffset <= offset) break;
        offset = nextOffset;
      }

      setExternal((current) => {
        const existingIds = new Set(current.map((item) => item.id));
        return [...current, ...collected.filter((item) => !existingIds.has(item.id))];
      });
      setExternalTotal(total);
      setExternalOffset(offset);
      if (foundMatch) {
        const newIndex = filteredExternal.length;
        setVisibleExternal((current) => Math.max(current, newIndex + 1));
        setActiveExternalIndex(newIndex);
        scrollForecastIntoView(externalForecastRef.current);
      } else if (filteredExternal.length > 1) {
        showExternalForecast(0);
      } else {
        setExternalLoadMoreError('No more forecasts match this topic right now.');
      }
    } catch {
      setExternalLoadMoreError('The next Polymarket forecast could not be loaded. Please try again.');
    } finally {
      setExternalLoadingMore(false);
    }
  };
  const hasNextExternal = filteredExternal.length > 1 || externalOffset < externalTotal;

  const returnTo = encodeURIComponent(`${window.location.pathname}${window.location.search}`);

  const pageClassName = 'forecast-page modern-theme-page min-h-screen bg-[#0B1326] text-[#DAE2FD]';
  return <div className={pageClassName}>
    <style>{`@import url('https://fonts.googleapis.com/css2?family=Alata&family=Instrument+Sans:wght@400;500;600;700&family=Spline+Sans+Mono:wght@400;500;600&display=swap');
      .forecast-page { font-family: 'Instrument Sans', sans-serif; }
      .forecast-page .forecast-display, .forecast-page .forecast-headline { font-family: 'Alata', sans-serif; }
      .forecast-page .forecast-mono { font-family: 'Spline Sans Mono', monospace; font-variant-numeric: tabular-nums; }
    `}</style>
    <PoliticsSectorHeader />
    <main className="pb-28 md:pb-16">
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
      <section className="flex flex-col gap-4">
        <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
          <div className="max-w-2xl">
            <h1 className="forecast-display text-[32px] leading-[38px] text-[#DAE2FD] sm:text-[40px] sm:leading-[46px]">{issueSlug ? `${issueName} forecasts` : 'Make your call. Then compare.'}</h1>
            <p className="mt-1 text-base leading-6 text-[#C3C6D7]">{issueSlug ? `Explore open civic questions connected to the ${issueName} agenda. Make your private forecast before comparing community and external signals.` : 'Record a private Yes or No prediction before seeing external market odds, then compare your stance with fellow citizens and Polymarket.'}</p>
            <label className="mt-4 block max-w-sm">
              <span className="mb-1.5 block text-xs font-semibold uppercase tracking-[.12em] text-[#B4C5FF]">Forecast topic</span>
              <select aria-label="Forecast topic" value={issueSlug} onChange={(event) => selectForecastTopic(event.target.value)} className="min-h-11 w-full rounded-lg border border-[#434655] bg-[#131B2E] px-3 text-sm font-semibold text-[#DAE2FD] outline-none transition focus:border-[#B4C5FF] focus:ring-2 focus:ring-[#B4C5FF]/30">
                <option value="">All forecast topics</option>
                {issueSlug && !forecastTopics.some((topic) => topic.slug === issueSlug) && <option value={issueSlug}>{issueName}</option>}
                {forecastTopics.map((topic) => <option key={topic.slug} value={topic.slug}>#{topic.agenda_number} {topic.title}</option>)}
              </select>
              {topicsError && <span className="mt-1.5 block text-xs text-[#F7BE1D]">The topic directory is temporarily unavailable. Current forecasts are unaffected.</span>}
            </label>
          </div>
          <div className="flex shrink-0 flex-col items-stretch gap-2 sm:items-end">
            <CommunityForecastComposer topics={forecastTopics} initialTopic={issueSlug} initialOpen={searchParams.get('create') === '1'} />
          <div aria-label="Forecast sources" className="inline-flex flex-wrap gap-2">
            <span className="inline-flex min-h-10 items-center rounded-lg border border-[#434655] bg-[#131B2E] px-3.5 text-xs font-semibold text-[#DAE2FD]">WeThePeople <span className="forecast-mono ml-2 text-[#4FDBC8]">{loading ? '...' : filteredMarkets.length}</span></span>
            <span className="inline-flex min-h-10 items-center rounded-lg border border-[#434655] bg-[#131B2E] px-3.5 text-xs font-semibold text-[#DAE2FD]">Polymarket <span className="forecast-mono ml-2 text-[#4FDBC8]">{externalTotal}</span></span>
          </div>
          </div>
        </div>
      </section>
      {personId && <section className="mt-4 rounded-xl border border-[#434655] bg-[#131B2E] p-4">
        <p className="text-xs font-semibold uppercase tracking-[.14em] text-[#B4C5FF]">Representative forecast trail</p>
        <h2 className="forecast-headline mt-1 text-xl">Forecasts involving {personName}</h2>
        {!showAllPeople && personMarkets.length === 0 && personExternal.length === 0 && <p className="mt-2 text-sm text-[#C3C6D7]">No open forecast currently names {personName}. We will not pretend unrelated questions are a match.</p>}
        {!showAllPeople && <button type="button" onClick={() => setShowAllPeople(true)} className="mt-3 min-h-10 rounded bg-[#2563EB] px-4 text-sm font-semibold text-[#EEEFFF]">View all open forecasts</button>}
      </section>}

      <section className="mt-4 rounded-xl border border-[#434655] bg-[#131B2E] px-4 py-3"><div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2"><ShieldCheck className="h-5 w-5 shrink-0 text-[#4FDBC8]" /><p className="text-sm leading-5 text-[#DAE2FD]"><strong className="font-semibold text-[#4FDBC8]">Private by default.</strong> Individual predictions are never public. Community totals unlock once five participants weigh in. Forecasts are not polls, endorsements, official results, or voting advice.</p></div>
        <span className="forecast-mono shrink-0 text-xs text-[#4FDBC8]">Nonpartisan � Blind-call</span>
      </div></section>

      <section aria-labelledby="community-forecast-heading">
        <p className="mt-5 text-xs font-semibold uppercase tracking-[.14em] text-[#B4C5FF]">WeThePeople community forecasts</p>
        <h2 id="community-forecast-heading" className="forecast-headline mt-1 text-[28px] leading-[34px]">Make your private forecast.</h2>
        <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          {issueSlug ? <div aria-label="Forecast topic" className="inline-flex min-h-9 items-center rounded-full bg-[#2563EB] px-3.5 text-xs font-semibold text-[#EEEFFF]">Agenda topic: {issueName}</div> : <div aria-label="Forecast type" className="flex gap-2 overflow-x-auto pb-1">{EXTERNAL_TOPICS.map((item) => <button key={item.key} type="button" aria-pressed={filter === item.key} onClick={() => setFilter(item.key)} className={`min-h-9 shrink-0 rounded-full px-3.5 text-xs font-semibold ${filter === item.key ? 'bg-[#2563EB] text-[#EEEFFF]' : 'border border-[#434655] bg-[#222A3D] text-[#C3C6D7] hover:border-[#8D90A0] hover:text-[#DAE2FD]'}`}>{item.label}</button>)}</div>}
          {!loading && !error && filteredMarkets.length > 0 && <p className="forecast-mono text-xs text-[#C3C6D7]">Forecast {activeCommunity + 1} of {filteredMarkets.length}</p>}
        </div>
        {loading && <p role="status" className="mt-8 text-[#C3C6D7]">Loading open civic questions.</p>}
        {error && <p role="alert" className="mt-8 rounded-xl border border-[#FFB4AB]/50 bg-[#93000A]/35 p-4 text-[#FFDAD6]">Forecast discovery is temporarily unavailable. No choices or participation data were exposed.</p>}
        {!loading && !error && filteredMarkets.length === 0 && <section className="mt-6 rounded-xl border border-dashed border-[#434655] bg-[#131B2E] p-8 text-center"><h2 className="forecast-headline text-xl">{issueSlug ? `No open WeThePeople ${issueName} forecasts yet` : 'No matching WeThePeople forecasts'}</h2><p className="mt-2 text-[#C3C6D7]">{issueSlug ? `New community questions will appear here when an open forecast is connected to the ${issueName} agenda.` : 'Try another category or view all open forecasts.'}</p>{externalTotal > 0 && <a href="#polymarket-forecasts" className="mt-4 inline-flex min-h-10 items-center rounded-lg bg-[#2563EB] px-4 text-sm font-semibold text-[#EEEFFF]">View {externalTotal} related Polymarket {externalTotal === 1 ? 'market' : 'markets'}</a>}{issueSlug && externalTotal === 0 && <Link to="/forecasts" className="mt-4 inline-flex min-h-10 items-center rounded-lg bg-[#2563EB] px-4 text-sm font-semibold text-[#EEEFFF]">View all open forecasts</Link>}</section>}

        <div className="mt-5 grid gap-6 lg:grid-cols-12 lg:items-start">
        <section ref={communityForecastRef} aria-label="Open forecasts" className="min-w-0 scroll-mt-24 lg:col-span-8">{filteredMarkets.slice(activeCommunity, activeCommunity + 1).map((market) => {
          const index = activeCommunity;
          const visible = market.response_count !== null;
          const selected = market.options.find((option) => option.key === market.current_user_choice);
          const destination = market.market_type === 'bill' ? `/politics/bill/${encodeURIComponent(market.subject_id)}` : market.source_url;
          const related = external.map((item) => ({ item, score: relevanceScore(item, market) })).filter(({ score }) => score >= 2).sort((a, b) => b.score - a.score).slice(0, 3).map(({ item }) => item);
          const key = `community-${market.id}`;
          const notice = notices[key];
          return <article id={`community-card-${index}`} key={market.id} className="scroll-mt-24 rounded-2xl border border-[#434655] bg-[#171F33] p-5 sm:p-6">
            <ForecastFlow revealed={Boolean(selected)} />
            <div className="flex flex-wrap items-center justify-between gap-3"><div className="flex flex-wrap items-center gap-2"><span className="rounded-full border border-[#434655] bg-[#222A3D] px-2.5 py-1 text-xs font-semibold text-[#B4C5FF]">{communityTopicLabel(market)}</span><span className="rounded-full border border-[#434655] bg-[#131B2E] px-2.5 py-1 text-xs font-semibold text-[#C3C6D7]">{market.community_submitted ? 'Community submitted' : 'WeThePeople'}</span>{market.creator && <span className="text-xs text-[#C3C6D7]">by {market.creator.display_name}</span>}</div><span className="forecast-mono text-xs text-[#C3C6D7]">Closes {closeLabel(market.closes_at)}</span></div>
            <h2 className="forecast-headline mt-3 text-[24px] leading-8 text-[#DAE2FD] sm:text-[28px] sm:leading-[34px]">{market.question}</h2>
            <div className="mt-2 flex items-center justify-between gap-4"><span className="flex items-center gap-2 text-sm text-[#C3C6D7]"><Users className="h-4 w-4 text-[#4FDBC8]" />{visible ? `${market.response_count} participants � community threshold met` : `Community totals unlock after ${market.privacy_threshold} participants`}</span><div className="h-2 w-28 overflow-hidden rounded-full bg-[#060E20]"><div className="h-full rounded-full bg-[#4FDBC8]" style={{ width: visible ? '100%' : '0%' }} /></div></div>
            <ExpertQuickRead title={market.context_title} bullets={market.context_bullets} source={market.context_source} />
            <div className="mt-5 flex items-center justify-between gap-3"><p className="text-xs font-semibold text-[#C3C6D7]">Your private prediction</p><span className="forecast-mono text-xs text-[#8D90A0]">{selected ? `You chose ${selected.label}` : 'Odds hidden until you predict'}</span></div>
            <div role="group" aria-label={`Predict: ${market.question}`} aria-busy={savingKey === key} className={`mt-2 grid gap-3 ${market.options.length === 2 ? 'grid-cols-2' : 'sm:grid-cols-2'}`}>
              {market.options.map((option) => <motion.button whileTap={{ scale: .97 }} key={option.key} type="button" aria-label={`Predict ${option.label}`} aria-pressed={market.current_user_choice === option.key} disabled={savingKey === key} onClick={() => chooseCommunity(market, option.key)} className={`min-h-[52px] rounded-lg border px-4 text-sm font-semibold transition disabled:cursor-wait disabled:opacity-70 ${optionClasses(option.key, market.current_user_choice === option.key)}`}>{option.key.toLowerCase() === 'yes' ? <CheckCircle2 className="mr-2 inline h-5 w-5" /> : <Vote className="mr-2 inline h-5 w-5" />}Predict {option.label}{option.party ? ` � ${option.party}` : ''}</motion.button>)}
            </div>
            {selected && <SavedMoment label={selected.label} />}
            {notice && notice !== 'saved' && <p role="status" className="mt-3 rounded-xl border border-[#F7BE1D]/50 bg-[#8A6800]/20 p-3 text-sm font-semibold text-[#FFEED1]">{notice} {notice.startsWith('Sign in') && <Link className="underline" to={`/login?next=${returnTo}`}>Sign in</Link>}</p>}
            {selected ? <section aria-label="Forecast comparison" className="mt-5 rounded-xl border border-[#B4C5FF] bg-[#060E20] p-4">
              <p className="flex items-center gap-2 text-sm font-semibold text-[#B4C5FF]"><Sparkles className="h-4 w-4" />Comparison revealed</p>
              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                <div className="rounded-lg border border-[#434655] bg-[#131B2E] p-4"><p className="text-xs font-semibold text-[#4FDBC8]">WeThePeople community</p>{visible ? <div className="mt-3 space-y-2">{market.options.map((option) => <div key={option.key} className="flex justify-between gap-4 text-sm"><span>{option.label}</span><strong className="forecast-mono">{option.share}%</strong></div>)}</div> : <p className="mt-2 text-sm leading-5 text-[#C3C6D7]">Still private. Totals unlock after {market.privacy_threshold} participants.</p>}</div>
                <div className="rounded-lg border border-[#434655] bg-[#131B2E] p-4"><p className="text-xs font-semibold text-[#C3C6D7]">Polymarket probability</p>{related[0] ? <><p className="mt-2 text-sm font-semibold leading-5">{related[0].question}</p><div className="mt-3 flex flex-wrap gap-2">{related[0].outcomes.map((outcome) => <span key={outcome.key} className="forecast-mono rounded-full border border-[#434655] bg-[#222A3D] px-3 py-1 text-xs text-[#DAE2FD]">{outcome.label} {outcome.probability}%</span>)}</div></> : <p className="mt-2 text-sm leading-5 text-[#C3C6D7]">No trustworthy related Polymarket question is currently available.</p>}</div>
              </div>
              {related.length > 1 && <div className="mt-4 border-t border-[#434655] pt-4"><p className="text-xs font-semibold text-[#C3C6D7]">More related questions</p>{related.slice(1).map((item) => <button key={item.id} type="button" onClick={() => { const index = filteredExternal.findIndex((candidate) => candidate.id === item.id); if (index >= 0) { setVisibleExternal(Math.max(visibleExternal, index + 1)); setActiveExternalIndex(index); scrollForecastIntoView(externalForecastRef.current); } }} className="mt-2 flex w-full items-center justify-between gap-3 rounded-lg bg-[#222A3D] px-3 py-3 text-left text-sm font-semibold hover:bg-[#2D3449]"><span>{item.question}</span><ArrowRight className="h-4 w-4 shrink-0" /></button>)}</div>}
            </section> : <div className="mt-4 flex items-center justify-between gap-3 rounded-xl border border-[#434655] bg-[#060E20] px-4 py-3 text-sm text-[#C3C6D7]"><span className="flex items-center gap-2"><ShieldCheck className="h-5 w-5 text-[#8D90A0]" />Market probabilities and community totals are hidden so you can form an independent view first.</span><span className="shrink-0 text-xs font-semibold text-[#8D90A0]">Blind call</span></div>}
            {!selected && related.length > 0 && <p className="mt-3 flex items-center gap-2 text-xs font-semibold text-[#F7BE1D]"><Sparkles className="h-4 w-4" />Related Polymarket odds are ready after your forecast.</p>}
            <div className="mt-5 flex flex-wrap items-center justify-between gap-4 border-t border-[#434655] pt-4"><div><p className="max-w-md text-sm leading-5 text-[#C3C6D7]">{market.community_submitted ? `This question was submitted by a community member and approved for forecasting. It resolves from the published source${market.resolves_at ? ` by ${closeLabel(market.resolves_at)}` : ''}.` : 'External odds are sourced from Polymarket for civic context only. No wagers or financial trades occur on WeThePeople.'}</p>{market.market_type === 'bill' ? <Link to={destination} className="mt-2 inline-flex text-xs font-semibold text-[#F7BE1D] underline">Open tracked bill</Link> : <a href={destination} target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 text-xs font-semibold text-[#F7BE1D] underline">{market.market_type === 'community' ? 'Resolution source' : 'Official election source'} <ExternalLink className="h-3.5 w-3.5" /></a>}{market.background_url && <a href={market.background_url} target="_blank" rel="noreferrer" className="ml-4 mt-2 inline-flex items-center gap-1 text-xs font-semibold text-[#B4C5FF] underline">Background <ExternalLink className="h-3.5 w-3.5" /></a>}</div>{filteredMarkets.length > 1 && <button type="button" onClick={nextCommunity} className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-[#2563EB] px-5 text-sm font-semibold text-[#EEEFFF] hover:bg-[#0053DB]">Next forecast <ArrowRight className="h-4 w-4" /></button>}</div>
          </article>;
        })}</section>
        {filteredMarkets.length > 1 && <aside aria-label="Up next in community forecasts" className="lg:col-span-4 lg:sticky lg:top-24">
          <div className="flex items-center justify-between gap-3"><h2 className="text-lg font-semibold text-[#DAE2FD]">Up next in queue</h2><span className="forecast-mono text-xs text-[#C3C6D7]">{filteredMarkets.length} questions</span></div>
          <div className="mt-3 grid gap-2">{filteredMarkets.map((market, index) => <button key={market.id} type="button" aria-pressed={index === activeCommunity} onClick={() => showCommunityForecast(index)} className={`rounded-xl border bg-[#131B2E] p-4 text-left transition ${index === activeCommunity ? 'border-[#B4C5FF]' : 'border-[#434655] hover:border-[#8D90A0] hover:bg-[#171F33]'}`}>
            <span className="flex items-center justify-between gap-2 text-xs font-semibold"><span className={index === activeCommunity ? 'text-[#B4C5FF]' : 'text-[#C3C6D7]'}>{communityTopicLabel(market)}</span><span className="forecast-mono text-[#4FDBC8]">{market.response_count === null ? `${market.privacy_threshold}+ to reveal` : `${market.response_count} calls`}</span></span>
            <span className="mt-2 block text-sm font-semibold leading-5 text-[#DAE2FD]">{market.question}</span>
            <span className="forecast-mono mt-2 block text-xs text-[#C3C6D7]">Closes {closeLabel(market.closes_at)}{index === activeCommunity ? ' � Active' : ''}</span>
          </button>)}</div>
          <div className="mt-3 rounded-xl border border-[#434655] bg-[#131B2E] p-4"><div className="flex items-center justify-between"><span className="text-xs font-semibold text-[#DAE2FD]">External market feed</span><span className="forecast-mono text-xs text-[#4FDBC8]">{externalError ? 'Unavailable' : 'Synced'}</span></div><p className="mt-2 text-sm leading-5 text-[#C3C6D7]">Live Polymarket reference odds update regularly. Your private calls remain stored only with WeThePeople.</p></div>
        </aside>}
        </div>
      </section>

      <section id="polymarket-forecasts" className="mt-10 scroll-mt-24 border-t border-[#434655] pt-8" aria-labelledby="external-forecast-heading">
        <p className="text-xs font-semibold uppercase tracking-[.14em] text-[#B4C5FF]">External market signal</p>
        <h2 id="external-forecast-heading" className="forecast-headline mt-1 text-[28px] leading-[34px]">Forecast first. Then reveal the odds.</h2>
        <p className="mt-2 text-sm leading-6 text-[#C3C6D7]">Your WeThePeople choice is private and involves no money. After you choose, we reveal Polymarket's current trading probability so you can compare.</p>
        {externalError && <p className="mt-4 rounded-xl border border-[#F7BE1D]/50 bg-[#8A6800]/20 p-4 text-sm text-[#FFEED1]">External market data is temporarily unavailable. Community Forecasts are unaffected.</p>}
        {!externalError && personExternal.length === 0 && <p className="mt-4 rounded-xl border border-dashed border-[#434655] bg-[#131B2E] p-5 text-[#C3C6D7]">No matching external markets currently pass the automated quality checks.</p>}
        {!externalError && personExternal.length > 0 && <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          {issueSlug ? <div aria-label="Polymarket topic" className="inline-flex min-h-9 items-center rounded-full bg-[#2563EB] px-3.5 text-xs font-semibold text-[#EEEFFF]">Agenda topic: {issueName}</div> : <div aria-label="Polymarket topics" className="flex gap-2 overflow-x-auto pb-1">{EXTERNAL_TOPICS.map((item) => <button key={item.key} type="button" aria-pressed={externalTopicFilter === item.key} onClick={() => setExternalTopicFilter(item.key)} className={`min-h-9 shrink-0 rounded-full px-3.5 text-xs font-semibold ${externalTopicFilter === item.key ? 'bg-[#2563EB] text-[#EEEFFF]' : 'border border-[#434655] bg-[#222A3D] text-[#C3C6D7] hover:border-[#8D90A0]'}`}>{item.label}</button>)}</div>}
          {visibleExternalMarkets.length > 0 && <p className="forecast-mono text-xs text-[#C3C6D7]">Forecast {activeExternal + 1} of {filteredExternal.length}{externalOffset < externalTotal ? '+' : ''}</p>}
        </div>}
        {!externalError && personExternal.length > 0 && filteredExternal.length === 0 && <p className="mt-4 rounded-xl border border-dashed border-[#434655] bg-[#131B2E] p-5 text-[#C3C6D7]">No external forecasts match this topic right now.</p>}
        <div className="mt-4 grid gap-6 lg:grid-cols-12 lg:items-start">
        <div ref={externalForecastRef} className="min-w-0 scroll-mt-24 lg:col-span-8">{visibleExternalMarkets.slice(activeExternal, activeExternal + 1).map((market) => {
          const index = activeExternal;
          const selected = market.outcomes.find((outcome) => outcome.key === market.current_user_choice);
          const key = `external-${market.id}`;
          const notice = notices[key];
          return <article id={`external-card-${index}`} key={market.id} className="scroll-mt-24 rounded-2xl border border-[#434655] bg-[#171F33] p-5 sm:p-6">
            <ForecastFlow revealed={Boolean(selected)} />
            <div className="flex flex-wrap items-center justify-between gap-3"><div className="flex items-center gap-2"><span className="rounded-full border border-[#434655] bg-[#222A3D] px-2.5 py-1 text-xs font-semibold text-[#B4C5FF]">{topicLabel(market)}</span><span className="rounded-full border border-[#434655] bg-[#131B2E] px-2.5 py-1 text-xs font-semibold text-[#C3C6D7]">Polymarket</span></div><span className="forecast-mono text-xs text-[#C3C6D7]">Closes {closeLabel(market.closes_at)}</span></div>
            <h3 className="forecast-headline mt-3 text-[24px] leading-8 text-[#DAE2FD] sm:text-[28px] sm:leading-[34px]">{market.question}</h3>
            <p className="forecast-mono mt-2 text-xs text-[#8D90A0]">Checked {observedLabel(market.observed_at)}</p>
            <ExpertQuickRead title={market.context_title} bullets={market.context_bullets} source={market.context_source} />
            <div className="mt-5 flex items-center justify-between gap-3"><p className="text-xs font-semibold text-[#C3C6D7]">Your private prediction</p><span className="forecast-mono text-xs text-[#8D90A0]">{selected ? `You chose ${selected.label}` : 'Odds hidden until you predict'}</span></div>
            <div role="group" aria-label={`Predict: ${market.question}`} aria-busy={savingKey === key} className={`mt-2 grid gap-3 ${market.outcomes.length === 2 ? 'grid-cols-2' : 'sm:grid-cols-2'}`}>{market.outcomes.map((outcome) => <motion.button whileTap={{ scale: .97 }} key={outcome.key} type="button" aria-label={`Predict ${outcome.label}: ${market.question}`} aria-pressed={market.current_user_choice === outcome.key} disabled={savingKey === key} onClick={() => chooseExternal(market, outcome.key)} className={`min-h-[52px] rounded-lg border px-4 text-sm font-semibold transition disabled:cursor-wait disabled:opacity-70 ${optionClasses(outcome.key, market.current_user_choice === outcome.key)}`}>{outcome.key.toLowerCase() === 'yes' ? <CheckCircle2 className="mr-2 inline h-5 w-5" /> : <Vote className="mr-2 inline h-5 w-5" />}Predict {outcome.label}</motion.button>)}</div>
            {selected && <SavedMoment label={selected.label} />}
            {notice && notice !== 'saved' && <p role="status" className="mt-3 rounded-xl border border-[#F7BE1D]/50 bg-[#8A6800]/20 p-3 text-sm font-semibold text-[#FFEED1]">{notice} {notice.startsWith('Sign in') && <Link className="underline" to={`/login?next=${returnTo}`}>Sign in</Link>}</p>}
            {selected ? <section aria-label="Polymarket comparison" className="mt-5 rounded-xl border border-[#B4C5FF] bg-[#060E20] p-4">
              <p className="flex items-center gap-2 text-sm font-semibold text-[#B4C5FF]"><Sparkles className="h-4 w-4" />Market odds revealed</p>
              <div className="mt-4 space-y-3">{market.outcomes.map((outcome) => <div key={outcome.key}><div className="flex justify-between gap-4 text-sm"><strong>{outcome.label}</strong><span className="forecast-mono font-semibold">{outcome.probability}%</span></div><div className="mt-2 h-2 overflow-hidden rounded-full bg-[#2D3449]"><motion.div initial={{ width: 0 }} animate={{ width: `${outcome.probability}%` }} transition={{ duration: .24 }} className={`h-full rounded-full ${outcome.key === 'no' ? 'bg-[#2563EB]' : 'bg-[#C3C6D7]'}`} /></div></div>)}</div>
                <p className="forecast-mono mt-4 text-xs leading-5 text-[#C3C6D7]">Volume ${Math.round(market.volume).toLocaleString()} � Liquidity ${Math.round(market.liquidity).toLocaleString()} � Closes {closeLabel(market.closes_at)}</p>
                <p className="mt-2 text-xs text-[#C3C6D7]">{market.response_count === null ? `WeThePeople community totals unlock after ${market.privacy_threshold} participants.` : `${market.response_count} WeThePeople responses � community threshold met`}</p>
            </section> : <div className="mt-4 flex items-center justify-between gap-3 rounded-xl border border-[#434655] bg-[#060E20] px-4 py-3 text-sm text-[#C3C6D7]"><span className="flex items-center gap-2"><ShieldCheck className="h-5 w-5 text-[#8D90A0]" />Market probabilities and community totals are hidden so you can form an independent view first.</span><span className="shrink-0 text-xs font-semibold text-[#8D90A0]">Blind call</span></div>}
            <div className="mt-5 flex flex-wrap items-center justify-between gap-4 border-t border-[#434655] pt-4"><div><p className="max-w-md text-sm leading-5 text-[#C3C6D7]">External odds are sourced from Polymarket for civic context only. No wagers or financial trades occur on WeThePeople.</p><a href={market.source_url} target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 text-xs font-semibold text-[#F7BE1D] underline">Market details and resolution rules <ExternalLink className="h-3.5 w-3.5" /></a></div>{hasNextExternal && <button type="button" disabled={externalLoadingMore} onClick={() => { void nextExternal(); }} className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-[#2563EB] px-5 text-sm font-semibold text-[#EEEFFF] hover:bg-[#0053DB] disabled:cursor-wait disabled:opacity-70">{externalLoadingMore ? 'Loading next forecast...' : 'Next forecast'} <ArrowRight className="h-4 w-4" /></button>}</div>
            {externalLoadMoreError && <p role="status" className="mt-3 text-sm font-semibold text-[#F7BE1D]">{externalLoadMoreError}</p>}
          </article>;
        })}</div>
        {visibleExternalMarkets.length > 1 && <aside aria-label="Up next in Polymarket forecasts" className="lg:col-span-4 lg:sticky lg:top-24">
          <div className="flex items-center justify-between gap-3"><h3 className="text-lg font-semibold text-[#DAE2FD]">Up next in queue</h3><span className="forecast-mono text-xs text-[#C3C6D7]">{filteredExternal.length}{externalOffset < externalTotal ? '+' : ''} questions</span></div>
          <div className="mt-3 grid max-h-[42rem] gap-2 overflow-y-auto pr-1">{visibleExternalMarkets.map((market, index) => <button key={market.id} type="button" aria-pressed={index === activeExternal} onClick={() => showExternalForecast(index)} className={`rounded-xl border bg-[#131B2E] p-4 text-left transition ${index === activeExternal ? 'border-[#B4C5FF]' : 'border-[#434655] hover:border-[#8D90A0] hover:bg-[#171F33]'}`}>
            <span className="flex items-center justify-between gap-2 text-xs font-semibold"><span className={index === activeExternal ? 'text-[#B4C5FF]' : 'text-[#C3C6D7]'}>{topicLabel(market)}</span><span className="forecast-mono text-[#4FDBC8]">{market.response_count === null ? 'Blind call' : `${market.response_count} calls`}</span></span>
            <span className="mt-2 block text-sm font-semibold leading-5 text-[#DAE2FD]">{market.question}</span>
            <span className="forecast-mono mt-2 block text-xs text-[#C3C6D7]">Closes {closeLabel(market.closes_at)}{index === activeExternal ? ' � Active' : ''}</span>
          </button>)}</div>
          {visibleExternal < filteredExternal.length && <button type="button" onClick={() => setVisibleExternal((current) => current + 10)} className="mt-3 flex min-h-11 w-full items-center justify-center rounded-lg border border-[#B4C5FF] text-sm font-semibold text-[#B4C5FF]">Show 10 more</button>}
        </aside>}
        </div>
      </section>

      <footer className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t border-[#434655] pt-6"><p className="text-sm text-[#C3C6D7]">WeThePeople Civic Forecasts � Nonpartisan public-interest engagement. Not a betting or financial trading platform.</p><Link to="/act" className="text-sm font-semibold text-[#B4C5FF] hover:underline">Back to ACT</Link></footer>
    </div>
    </main>
  </div>;
}







