import { type CSSProperties, useEffect, useState } from 'react';
import { CalendarDays, CheckCircle2, ExternalLink, EyeOff, Landmark, ShieldCheck, Vote } from 'lucide-react';
import { Link } from 'react-router-dom';

import {
  fetchExternalForecasts,
  fetchOpenForecasts,
  setBillForecast,
  setElectionForecast,
  setExternalForecast,
  type ExternalForecastMarket,
  type ForecastMarket,
} from '../api/civic';

type Filter = 'all' | 'bill' | 'election';

const celebrationParticles = [
  { symbol: '❤️', x: -88, y: -72, rotate: -22, delay: 0, size: 22 },
  { symbol: '✨', x: -52, y: -104, rotate: 16, delay: 35, size: 19 },
  { symbol: '🎈', x: -18, y: -118, rotate: -10, delay: 70, size: 24 },
  { symbol: '💚', x: 24, y: -112, rotate: 18, delay: 25, size: 21 },
  { symbol: '🎉', x: 62, y: -92, rotate: 28, delay: 65, size: 22 },
  { symbol: '💛', x: 92, y: -58, rotate: 20, delay: 10, size: 20 },
  { symbol: '💙', x: -76, y: -34, rotate: -18, delay: 80, size: 19 },
  { symbol: '⭐', x: 78, y: -28, rotate: 30, delay: 90, size: 18 },
] as const;

const closeLabel = (value: string) => new Intl.DateTimeFormat('en-US', {
  month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC',
}).format(new Date(value));

const observedLabel = (value: string) => {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'recently' : new Intl.DateTimeFormat('en-US', {
    month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
  }).format(date);
};

const compactBillPoint = (value: string) => {
  const point = value.replace(/\s+/g, ' ').trim();
  return point.length <= 320 ? point : `${point.slice(0, 317).trimEnd()}…`;
};

export const billBullets = (summary: string | null, title: string | null) => {
  const normalized = summary
    ?.replace(/<\/(?:li|p|div|h[1-6])\s*>/gi, '. ')
    .replace(/<br\s*\/?>/gi, '. ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&nbsp;/gi, ' ')
    .replace(/&amp;/gi, '&')
    .replace(/&quot;/gi, '“')
    .replace(/&#39;|&apos;/gi, '’')
    .replace(/\s+/g, ' ')
    .trim();

  const points = (normalized
    ? (normalized.match(/[^.!?]+[.!?]+(?=\s|$)|[^.!?]+$/g) ?? [normalized])
    : [])
    .map(compactBillPoint)
    .filter(Boolean)
    .slice(0, 10);

  const addPoint = (point: string) => {
    if (points.length >= 10) return;
    const compact = compactBillPoint(point);
    if (!points.some((existing) => existing.toLowerCase() === compact.toLowerCase())) points.push(compact);
  };

  if (points.length < 3 && title?.trim()) addPoint(`Official title: ${title.trim()}.`);
  if (points.length < 3 && !normalized) addPoint('A detailed nonpartisan summary is not available yet.');
  if (points.length < 3) addPoint('Open the tracked bill to review its official text, sponsors, status, and latest congressional actions.');
  if (points.length < 3) addPoint('This forecast asks whether the measure will become law before the current Congress ends.');

  return points.slice(0, 10);
};

const optionTone = (key: string) => {
  const normalized = key.toLowerCase();
  if (normalized === 'yes') {
    return {
      surface: 'border-[#1F5E42] bg-[#0F291E] text-[#86EFAC] hover:border-[#4ADE80]',
      selected: 'ring-2 ring-[#4ADE80] ring-offset-2 ring-offset-[#121F33]',
      bar: 'bg-[#22C55E]',
    };
  }
  if (normalized === 'no') {
    return {
      surface: 'border-[#6E2832] bg-[#2B1418] text-[#FCA5A5] hover:border-[#F87171]',
      selected: 'ring-2 ring-[#F87171] ring-offset-2 ring-offset-[#121F33]',
      bar: 'bg-[#EF4444]',
    };
  }
  return {
    surface: 'border-[#2A3A52] bg-[#17243A] text-[#F8FAFC] hover:border-[#7F8DA3]',
    selected: 'ring-2 ring-[#F2B84B] ring-offset-2 ring-offset-[#121F33]',
    bar: 'bg-[#7F8DA3]',
  };
};

export default function ForecastDiscoveryPage() {
  const [filter, setFilter] = useState<Filter>('all');
  const [markets, setMarkets] = useState<ForecastMarket[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [savingMarketId, setSavingMarketId] = useState<number | null>(null);
  const [marketNotices, setMarketNotices] = useState<Record<number, string>>({});
  const [external, setExternal] = useState<ExternalForecastMarket[]>([]);
  const [externalError, setExternalError] = useState(false);
  const [externalVisibleCount, setExternalVisibleCount] = useState(10);
  const [celebration, setCelebration] = useState<{ marketId: number; optionKey: string; nonce: number } | null>(null);
  const [savingExternalId, setSavingExternalId] = useState<number | null>(null);
  const [externalNotices, setExternalNotices] = useState<Record<number, string>>({});

  useEffect(() => {
    setLoading(true);
    setError('');
    fetchOpenForecasts(filter === 'all' ? undefined : filter)
      .then((data) => setMarkets(data.items))
      .catch((reason) => {
        setMarkets([]);
        setError(reason instanceof Error ? reason.message : 'Forecasts could not be loaded.');
      })
      .finally(() => setLoading(false));
  }, [filter]);

  useEffect(() => {
    fetchExternalForecasts()
      .then((data) => {
        setExternal(data.items.filter((item) => Array.isArray(item.outcomes)));
        setExternalError(false);
      })
      .catch(() => {
        setExternal([]);
        setExternalError(true);
      });
  }, []);

  function triggerCelebration(marketId: number, optionKey: string) {
    if (!/^(yes|no)$/i.test(optionKey)) return;
    setCelebration({ marketId, optionKey, nonce: Date.now() });
  }

  async function chooseForecast(market: ForecastMarket, optionKey: string) {
    setSavingMarketId(market.id);
    setMarketNotices((current) => ({ ...current, [market.id]: '' }));
    try {
      const updated = market.market_type === 'bill'
        ? await setBillForecast(market.subject_id, optionKey)
        : await setElectionForecast(market.subject_id, optionKey);
      setMarkets((current) => current.map((item) => item.id === market.id ? updated : item));
      setMarketNotices((current) => ({
        ...current,
        [market.id]: 'Your private choice is saved. You can change it until this forecast closes.',
      }));
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : '';
      setMarketNotices((current) => ({
        ...current,
        [market.id]: /401|not authenticated|authentication required/i.test(message)
          ? 'Sign in to save your prediction.'
          : (message || 'Prediction could not be saved.'),
      }));
    } finally {
      setSavingMarketId(null);
    }
  }

  async function chooseExternal(marketId: number, optionKey: string) {
    setSavingExternalId(marketId);
    setExternalNotices((current) => ({ ...current, [marketId]: '' }));
    try {
      const updated = await setExternalForecast(marketId, optionKey);
      setExternal((current) => current.map((item) => item.id === marketId ? updated : item));
      setExternalNotices((current) => ({
        ...current,
        [marketId]: 'Your private choice is saved. You can change it until this forecast closes.',
      }));
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : '';
      setExternalNotices((current) => ({
        ...current,
        [marketId]: /401|not authenticated|authentication required/i.test(message)
          ? 'Sign in to save your prediction.'
          : (message || 'Prediction could not be saved.'),
      }));
    } finally {
      setSavingExternalId(null);
    }
  }

  return <main className="min-h-screen bg-[#070B14] pb-32 text-[#F8FAFC] md:pb-24">
    <header className="border-b border-[#2A3A52] bg-[#0D1626] px-4 py-8 sm:px-6 sm:py-11">
      <div className="mx-auto max-w-[1120px]">
        <p className="font-mono text-xs font-semibold uppercase tracking-[.18em] text-[#7F9FD0]">Civic Forecasts</p>
        <h1 className="mt-2 text-4xl font-black tracking-tight sm:text-5xl">Open questions</h1>
        <p className="mt-4 max-w-3xl text-base leading-7 text-[#A8B4C7] sm:text-lg">Explore real civic questions already opened by participants. Civic Forecasts are free predictions for civic learning—not bets or financial contracts.</p>
      </div>
    </header>

    <div className="mx-auto max-w-[1120px] px-4 py-6 sm:px-6 sm:py-8">
      <section className="rounded-2xl border border-[#2A3A52] bg-[#0D1626] p-5 sm:p-6">
        <div className="flex items-start gap-3">
          <ShieldCheck aria-hidden="true" className="mt-0.5 h-5 w-5 shrink-0 text-[#86EFAC]" />
          <div>
            <h2 className="text-lg font-bold">Choices stay private</h2>
            <p className="mt-1 max-w-4xl text-base leading-7 text-[#A8B4C7]">Individual choices are never listed. Totals and shares appear only after at least five people participate; before then, even the response count stays hidden.</p>
          </div>
        </div>
        <div className="mt-5 border-t border-[#2A3A52] pt-4 text-sm leading-6 text-[#7F9FD0]">
          WeThePeople does not accept bets or provide money, prizes, payouts, transferable credits, or financial contracts. Forecasts are not polls, endorsements, official results, or voting advice.
        </div>
      </section>

      <div className="mt-7 flex flex-col gap-4 border-b border-[#2A3A52] pb-5 sm:flex-row sm:items-center sm:justify-between">
        <div aria-label="Forecast type" className="flex gap-2 overflow-x-auto pb-1">
          {(['all', 'bill', 'election'] as const).map((item) => <button
            key={item}
            type="button"
            aria-pressed={filter === item}
            onClick={() => setFilter(item)}
            className={`min-h-12 shrink-0 rounded-full border px-5 text-sm font-bold transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#F2B84B] ${filter === item ? 'border-[#F2B84B] bg-[#F2B84B] text-[#070B14]' : 'border-[#2A3A52] bg-[#17243A] text-[#BFD0EA] hover:border-[#7F8DA3]'}`}
          >{item === 'all' ? 'All open' : item === 'bill' ? 'Bills' : 'Elections'}</button>)}
        </div>
        <p className="font-mono text-xs tracking-[.12em] text-[#7F9FD0]">Single-column reading view</p>
      </div>

      <div className="mt-8 flex flex-wrap items-end justify-between gap-3">
        <h2 className="text-3xl font-black tracking-tight">Open forecasts</h2>
        {!loading && !error && <p className="font-mono text-xs tracking-[.12em] text-[#7F9FD0]">WeThePeople civic predictions · {markets.length} open</p>}
      </div>

      {loading && <p role="status" className="mt-8 text-[#A8B4C7]">Loading open civic questions.</p>}
      {error && <p role="alert" className="mt-8 rounded-xl border border-[#6E2832] bg-[#2B1418] p-4 text-[#FCA5A5]">Forecast discovery is temporarily unavailable. No choices or participation data were exposed.</p>}
      {!loading && !error && markets.length === 0 && <section className="mt-6 rounded-2xl border border-dashed border-[#2A3A52] bg-[#0D1626] p-8 text-center"><h3 className="text-xl font-bold">No open {filter === 'all' ? 'forecasts' : `${filter} forecasts`} yet</h3><p className="mt-2 text-[#A8B4C7]">Questions appear only after a real participant opens one from a tracked bill or supported official ballot contest.</p></section>}

      <section aria-label="Open forecasts" className="mt-6 grid grid-cols-1 gap-5">
        {markets.map((market) => {
          const visible = market.response_count !== null;
          const destination = market.market_type === 'bill' ? `/politics/bill/${encodeURIComponent(market.subject_id)}` : market.source_url;
          const notice = marketNotices[market.id];
          const context = market.market_type === 'bill' ? billBullets(market.bill_summary, market.bill_title) : [];
          return <article key={market.id} className="rounded-2xl border border-[#2A3A52] bg-[#0D1626] p-5 sm:p-7">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="inline-flex items-center gap-2 font-mono text-xs font-bold uppercase tracking-[.14em] text-[#8FB3EA]">{market.market_type === 'bill' ? <Landmark aria-hidden="true" className="h-4 w-4" /> : <Vote aria-hidden="true" className="h-4 w-4" />}{market.market_type}</span>
              <span className="inline-flex items-center gap-1.5 font-mono text-xs text-[#A8B4C7]"><CalendarDays aria-hidden="true" className="h-4 w-4" />Closes {closeLabel(market.closes_at)}</span>
            </div>
            <h3 className="mt-5 text-2xl font-black leading-tight tracking-tight sm:text-3xl">{market.question}</h3>
            {context.length > 0 && <div className="mt-4 max-w-4xl rounded-xl border border-[#263A57] bg-[#101B2D] px-4 py-3.5">
              <p className="font-mono text-[11px] font-bold uppercase tracking-[.14em] text-[#8FB3EA]">What this bill does</p>
              <ul aria-label={`Key points about ${market.bill_title || market.question}`} className="mt-3 list-disc space-y-2 pl-5 text-sm leading-6 text-[#C2CCDB] marker:text-[#F2B84B] sm:text-base sm:leading-7">
                {context.map((point, index) => <li key={`${market.id}-bill-point-${index}`} className="pl-1">{point}</li>)}
              </ul>
            </div>}

            <div className="mt-6 rounded-2xl border border-[#2A3A52] bg-[#121F33] p-4 sm:p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="inline-flex items-center gap-2 text-sm font-semibold text-[#9FB8DC]">{visible ? <Vote aria-hidden="true" className="h-4 w-4" /> : <EyeOff aria-hidden="true" className="h-4 w-4" />}{visible ? `${market.response_count} community responses` : `Private until ${market.privacy_threshold} responses`}</p>
                <p className="text-sm text-[#7F9FD0]">Record your private prediction</p>
              </div>
              <div role="group" aria-label={`Predict: ${market.question}`} aria-busy={savingMarketId === market.id} className="mt-4 grid grid-cols-2 gap-3">
                {market.options.map((option) => {
                  const tone = optionTone(option.key);
                  const selected = market.current_user_choice === option.key;
                  return <button
                    key={option.key}
                    type="button"
                    aria-label={`Predict ${option.label}`}
                    aria-pressed={selected}
                    disabled={savingMarketId === market.id}
                    onClick={() => { triggerCelebration(market.id, option.key); void chooseForecast(market, option.key); }}
                    className={`relative min-h-12 rounded-xl border px-3 py-3 text-left transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#F2B84B] disabled:cursor-wait disabled:opacity-70 sm:px-5 ${tone.surface} ${selected ? tone.selected : ''}`}
                  >
                    <span className="flex items-center justify-between gap-2 text-sm font-black sm:text-base"><span className="inline-flex items-center gap-2">Predict {option.label}{selected && <CheckCircle2 aria-hidden="true" className="h-4 w-4" />}</span>{visible && <span>{option.share ?? 0}%</span>}</span>
                    {visible && <span className="mt-2 block h-1.5 overflow-hidden rounded-full bg-black/30"><span className={`block h-full rounded-full ${tone.bar}`} style={{ width: `${option.share ?? 0}%` }} /></span>}
                    {celebration?.marketId === market.id && celebration.optionKey === option.key && celebrationParticles.map((particle, index) => <span
                      key={`${celebration.nonce}-${index}`}
                      aria-hidden="true"
                      className="forecast-celebration-particle"
                      style={{
                        '--burst-x': `${particle.x}px`,
                        '--burst-y': `${particle.y}px`,
                        '--burst-rotate': `${particle.rotate}deg`,
                        '--burst-delay': `${particle.delay}ms`,
                        '--burst-size': `${particle.size}px`,
                      } as CSSProperties}
                    >{particle.symbol}</span>)}
                  </button>;
                })}
              </div>
              {notice && <p role="status" className="mt-3 text-sm font-semibold text-[#BFD0EA]">{notice} {notice.startsWith('Sign in') && <Link className="text-[#F2B84B] underline" to={`/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`}>Sign in</Link>}</p>}
            </div>

            <div className="mt-6 flex flex-col gap-4 border-t border-[#2A3A52] pt-5 sm:flex-row sm:items-center sm:justify-between">
              <p className="text-sm text-[#7F9FD0]">Choices stay private · Totals unlock at {market.privacy_threshold} participants</p>
              {market.market_type === 'bill'
                ? <Link to={destination} className="inline-flex min-h-12 items-center font-bold text-[#F2B84B] underline decoration-transparent underline-offset-4 hover:decoration-current">Open tracked bill</Link>
                : <a href={destination} target="_blank" rel="noreferrer" className="inline-flex min-h-12 items-center gap-2 font-bold text-[#F2B84B] underline decoration-transparent underline-offset-4 hover:decoration-current">Official election source <ExternalLink className="h-4 w-4" /></a>}
            </div>
          </article>;
        })}
      </section>

      <section className="mt-12 border-t border-[#2A3A52] pt-9" aria-labelledby="external-forecast-heading">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="font-mono text-xs font-black uppercase tracking-[.18em] text-[#8FB3EA]">External market signal</p>
            <h2 id="external-forecast-heading" className="mt-1 text-3xl font-black tracking-tight">Polymarket probabilities</h2>
          </div>
          {!externalError && external.length > 0 && <p className="font-mono text-xs text-[#7F9FD0]">Showing {Math.min(externalVisibleCount, external.length)} of {external.length}</p>}
        </div>
        <p className="mt-3 max-w-4xl text-base leading-7 text-[#A8B4C7]">Automatically imported public market data. These prices reflect trading activity—not a poll, endorsement, fact, or WeThePeople prediction. An automated quality bot checks activity, rules, dates, and price consistency.</p>
        {externalError && <p className="mt-5 rounded-xl border border-[#705826] bg-[#262015] p-4 text-sm text-[#F7D88A]">External market data is temporarily unavailable. Community Forecasts are unaffected.</p>}
        {!externalError && external.length === 0 && <p className="mt-5 rounded-xl border border-dashed border-[#2A3A52] bg-[#0D1626] p-5 text-[#A8B4C7]">No external markets currently pass the automated quality checks.</p>}
        <div className="mt-5 grid grid-cols-1 gap-5">
          {external.slice(0, externalVisibleCount).map((market) => {
            const notice = externalNotices[market.id];
            const visible = market.response_count !== null;
            return <article key={market.id} className="rounded-2xl border border-[#2A3A52] bg-[#0D1626] p-5 sm:p-7">
              <div className="flex flex-wrap items-center justify-between gap-2"><span className="font-mono text-xs font-black uppercase tracking-[.14em] text-[#8FB3EA]">Polymarket · external</span><span className="font-mono text-xs text-[#7F9FD0]">Checked {observedLabel(market.observed_at)}</span></div>
              <h3 className="mt-4 text-2xl font-black leading-tight tracking-tight">{market.question}</h3>
              <div className="mt-5 rounded-2xl border border-[#2A3A52] bg-[#121F33] p-4 sm:p-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <p className="inline-flex items-center gap-2 text-sm font-semibold text-[#9FB8DC]">{visible ? <Vote aria-hidden="true" className="h-4 w-4" /> : <EyeOff aria-hidden="true" className="h-4 w-4" />}{visible ? `${market.response_count} community responses` : `Private until ${market.privacy_threshold} responses`}</p>
                  <p className="text-sm text-[#7F9FD0]">Choose privately · market odds shown at right</p>
                </div>
                <div role="group" aria-label={`Predict: ${market.question}`} aria-busy={savingExternalId === market.id} className="mt-4 grid gap-3 sm:grid-cols-2">{market.outcomes.map((outcome) => {
                  const tone = optionTone(outcome.key);
                  const selected = market.current_user_choice === outcome.key;
                  const aggregate = outcome.share ?? 0;
                  return <button
                    key={outcome.key}
                    type="button"
                    aria-label={`Predict ${outcome.label}: ${market.question}`}
                    aria-pressed={selected}
                    disabled={savingExternalId === market.id}
                    onClick={() => chooseExternal(market.id, outcome.key)}
                    className={`min-h-14 rounded-xl border px-4 py-3 text-left transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#F2B84B] disabled:cursor-wait disabled:opacity-70 ${tone.surface} ${selected ? tone.selected : ''}`}
                  >
                    <span className="flex justify-between gap-3 text-base"><strong className="inline-flex items-center gap-2">Predict {outcome.label}{selected && <CheckCircle2 aria-hidden="true" className="h-4 w-4" />}</strong><span className="font-black">{outcome.probability}% market</span></span>
                    <span className="mt-2 block h-1.5 overflow-hidden rounded-full bg-black/30"><span className={`block h-full rounded-full ${tone.bar}`} style={{ width: `${visible ? aggregate : outcome.probability}%` }} /></span>
                    <span className="mt-2 block text-xs font-semibold">{selected ? 'Your choice' : visible ? `${outcome.responses ?? 0} community · ${aggregate}%` : 'Tap to save privately'}</span>
                  </button>;
                })}</div>
                {notice && <p role="status" className="mt-3 text-sm font-semibold text-[#BFD0EA]">{notice} {notice.startsWith('Sign in') && <Link className="text-[#F2B84B] underline" to={`/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`}>Sign in</Link>}</p>}
              </div>
              <div className="mt-5 flex flex-col gap-4 border-t border-[#2A3A52] pt-5 sm:flex-row sm:items-center sm:justify-between">
                <p className="text-sm leading-6 text-[#A8B4C7]">Volume ${Math.round(market.volume).toLocaleString()} · Liquidity ${Math.round(market.liquidity).toLocaleString()} · Closes {closeLabel(market.closes_at)}</p>
                <a href={market.source_url} target="_blank" rel="noreferrer" className="inline-flex min-h-12 items-center gap-2 font-bold text-[#F2B84B] underline decoration-transparent underline-offset-4 hover:decoration-current">View market and resolution rules <ExternalLink className="h-4 w-4" /></a>
              </div>
            </article>;
          })}
        </div>
        {externalVisibleCount < external.length && <button type="button" onClick={() => setExternalVisibleCount((count) => count + 10)} className="mt-6 min-h-12 w-full rounded-xl border border-[#2A3A52] bg-[#17243A] px-5 font-bold text-[#F8FAFC] hover:border-[#7F8DA3] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#F2B84B]">Load more forecasts</button>}
      </section>

      <Link to="/act" className="mt-9 flex min-h-12 items-center justify-center rounded-xl border border-[#2A3A52] bg-[#121F33] font-bold text-[#BFD0EA] hover:border-[#7F8DA3]">Back to ACT</Link>
    </div>
  </main>;
}

