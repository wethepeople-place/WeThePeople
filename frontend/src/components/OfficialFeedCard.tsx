import { BarChart3, BriefcaseBusiness, ChevronDown, DollarSign, ExternalLink, FileText, Landmark, ShieldAlert, UserRound, Users, Vote, Zap } from 'lucide-react';
import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { Link } from 'react-router-dom';

import { fetchExternalForecastById, fetchForecastById, setExternalForecast, setForecastById } from '../api/civic';
import { governmentFeedShareUrl, type GovernmentFeedEvent } from '../api/governmentFeed';
import { US_STATE_NAMES } from '../data/usStateNames';
import { summaryToPoints } from '../utils/summaryPoints';
import { actPetitionSearchPath } from '../lib/petitionSearch';
import FeedActionBar from './FeedActionBar';
import FeedCommentPreview from './FeedCommentPreview';
import FeedTopicPicker, { type FeedTopic } from './FeedTopicPicker';
import FeedTypePicker from './FeedTypePicker';
import FollowButton from './FollowButton';
import RepresentativeActPanel from './RepresentativeActPanel';

type Props = {
  item: GovernmentFeedEvent;
  topics: FeedTopic[];
  onReaction?: (reaction: 'like' | 'disagree', active: boolean) => Promise<void> | void;
  onSave?: (active: boolean) => Promise<void> | void;
  onComments?: () => void;
  onHideType?: (type: 'legislation' | 'votes' | 'money' | 'forecasts' | 'promises' | 'petitions' | 'accountability') => void;
  onAddAgenda?: () => void;
};

const legislationTopic: FeedTopic = { slug: 'legislation', title: 'Legislation' };

const actionClass = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-bg)] px-3 text-xs font-semibold text-[var(--color-text-2)] shadow-sm outline-none transition hover:border-[var(--color-border-hover)] hover:bg-[var(--color-surface-2)] hover:text-[var(--color-text-1)] focus-visible:ring-2 focus-visible:ring-[var(--color-accent)]';

const PARTY_NAMES: Record<string, string> = {
  D: 'Democratic',
  DEM: 'Democratic',
  DEMOCRAT: 'Democratic',
  DEMOCRATIC: 'Democratic',
  R: 'Republican',
  REP: 'Republican',
  REPUBLICAN: 'Republican',
  I: 'Independent',
  IND: 'Independent',
  INDEPENDENT: 'Independent',
  L: 'Libertarian',
  LIB: 'Libertarian',
  LIBERTARIAN: 'Libertarian',
};

function fullPartyName(value?: string | null) {
  const party = value?.trim();
  return party ? PARTY_NAMES[party.toUpperCase()] || party : null;
}

function fullStateName(value?: string | null) {
  const state = value?.trim();
  return state ? US_STATE_NAMES[state.toUpperCase()] || state : null;
}

function representativeRole(value?: string | null) {
  const chamber = value?.trim().toLowerCase();
  if (chamber === 'house') return 'U.S. House Representative';
  if (chamber === 'senate') return 'U.S. Senator';
  return value?.trim() || null;
}

function representativeIdentity(person: { party?: string | null; state?: string | null; chamber?: string | null }) {
  return [fullPartyName(person.party), fullStateName(person.state), representativeRole(person.chamber)]
    .filter(Boolean)
    .join(' · ');
}

function postedDate(value: string) {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? 'Date unavailable'
    : new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' }).format(parsed);
}

function EventIcon({ item }: { item: GovernmentFeedEvent }) {
  if (item.event_type === 'member_vote' || item.event_type === 'roll_call_vote') return <Vote className="h-5 w-5" />;
  if (item.event_type === 'member_sponsored') return <UserRound className="h-5 w-5" />;
  if (item.event_type === 'political_donation' || item.event_type === 'donation_batch' || item.event_type === 'lobbying_filing' || item.event_type === 'government_contract_award') return <DollarSign className="h-5 w-5" />;
  if (item.event_type === 'congressional_trade_batch' || item.event_type === 'major_insider_trade' || item.event_type === 'major_court_event') return <FileText className="h-5 w-5" />;
  if (item.event_type === 'enforcement_action' || item.event_type === 'anomaly_detected' || item.event_type === 'closed_influence_loop') return <ShieldAlert className="h-5 w-5" />;
  if (item.event_type === 'regulatory_comment' || item.event_type === 'state_bill_update') return <FileText className="h-5 w-5" />;
  if (item.event_type.startsWith('forecast_')) return <BarChart3 className="h-5 w-5" />;
  if (item.event_type.startsWith('promise_')) return <UserRound className="h-5 w-5" />;
  if (item.event_type.startsWith('petition_')) return <Users className="h-5 w-5" />;
  if (item.event_type === 'product_recall' || item.event_type === 'sanctions_match' || item.event_type === 'health_safety_alert' || item.event_type === 'consumer_complaint_spike') return <ShieldAlert className="h-5 w-5" />;
  if (item.event_type === 'sec_filing_batch') return <FileText className="h-5 w-5" />;
  if (item.event_type === 'emissions_report') return <BarChart3 className="h-5 w-5" />;
  return <Landmark className="h-5 w-5" />;
}

function voteLabelClass(item: GovernmentFeedEvent) {
  if (['political_donation', 'donation_batch', 'congressional_trade_batch', 'lobbying_filing', 'government_contract_award'].includes(item.event_type)) return 'border-emerald-400/45 bg-emerald-400/15 text-emerald-200';
  if (item.event_type === 'enforcement_action' || item.event_type === 'anomaly_detected' || item.event_type === 'closed_influence_loop') return 'border-rose-400/45 bg-rose-400/15 text-rose-200';
  if (item.event_type.startsWith('forecast_')) return 'border-sky-400/45 bg-sky-400/15 text-sky-200';
  if (item.event_type === 'promise_status_changed' && item.promise_status === 'broken') return 'border-rose-400/45 bg-rose-400/15 text-rose-200';
  if (item.event_type.startsWith('promise_')) return 'border-violet-400/45 bg-violet-400/15 text-violet-200';
  if (item.event_type === 'product_recall' || item.event_type === 'sanctions_match') return 'border-rose-400/45 bg-rose-400/15 text-rose-200';
  if (item.event_type === 'sec_filing_batch') return 'border-amber-400/45 bg-amber-400/15 text-amber-100';
  if (item.event_type !== 'member_vote' && item.event_type !== 'roll_call_vote') return 'border-[#F5B800]/35 bg-[#F5B800]/10 text-[#F8C21A]';
  const label = item.label.toLowerCase();
  if (/\b(yea|yes|aye)\b/.test(label)) return 'border-emerald-400/45 bg-emerald-400/15 text-emerald-200';
  if (/\b(nay|no)\b/.test(label)) return 'border-rose-400/45 bg-rose-400/15 text-rose-200';
  return 'border-[#F5B800]/35 bg-[#F5B800]/10 text-[#F8C21A]';
}

function visualStyle(_slug: string): CSSProperties {
  return { backgroundImage: 'linear-gradient(135deg, var(--color-surface-2), color-mix(in srgb, var(--color-accent) 34%, var(--color-surface)))' };
}

function OfficialPostVisual({ item }: { item: GovernmentFeedEvent }) {
  const photoUrl = item.person?.photo_url || '';
  const [photoFailed, setPhotoFailed] = useState(false);

  useEffect(() => setPhotoFailed(false), [photoUrl]);

  if (photoUrl && !photoFailed && item.person) {
    return <figure className="mt-4 grid min-h-44 grid-cols-[minmax(8rem,38%)_1fr] overflow-hidden rounded-lg border border-[#334155] bg-[#0D131F]">
      <img
        src={photoUrl}
        alt={item.person.display_name}
        loading="lazy"
        onError={() => setPhotoFailed(true)}
        className="h-full min-h-44 w-full bg-[#242D3F] object-cover object-top"
      />
      <figcaption className="flex min-w-0 flex-col justify-end p-4 sm:p-5">
        <span className="text-[11px] font-bold uppercase tracking-[0.12em] text-[#F8C21A]">Related member</span>
        <strong className="mt-2 text-lg leading-6 text-white sm:text-xl">{item.person.display_name}</strong>
        <span className="mt-1 text-sm text-[#CBD5E1]">{representativeIdentity(item.person)}</span>
      </figcaption>
    </figure>;
  }

  const topic = item.issue?.title || legislationTopic.title;
  const visualKey = item.issue?.slug || item.event_type;
  return <figure
    role="img"
    aria-label={`Related visual for ${topic}`}
    style={visualStyle(visualKey)}
    className="relative mt-4 flex min-h-40 overflow-hidden rounded-lg border border-white/10 p-5 shadow-inner sm:min-h-44 sm:p-6"
  >
    <Landmark aria-hidden="true" className="absolute -bottom-7 -right-5 h-40 w-40 text-white/10 sm:h-48 sm:w-48" strokeWidth={1.25} />
    <figcaption className="relative z-[1] flex min-w-0 flex-col justify-end">
      <span className="text-[11px] font-bold uppercase tracking-[0.12em] text-white/75">Issue update</span>
      <strong className="mt-2 max-w-lg text-2xl leading-7 text-white sm:text-3xl sm:leading-9">{topic}</strong>
      {item.bill_display && <span className="mt-2 text-sm font-semibold text-white/80">{item.bill_display}</span>}
    </figcaption>
  </figure>;
}

function BillNextStep({ item }: { item: GovernmentFeedEvent }) {
  if (!item.bill_id || (!item.bill_current_status && !item.bill_next_step)) return null;
  return <section className="mt-4 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-2)] p-4 sm:p-5" aria-labelledby={`bill-next-step-${item.id}`}>
    <h3 id={`bill-next-step-${item.id}`} className="text-base font-bold text-white sm:text-lg">What is next for this bill?</h3>
    {item.bill_current_status && <p className="mt-3 text-sm leading-6 text-[var(--color-text-2)] sm:text-base"><span className="font-bold text-[var(--color-accent-text)]">Current status:</span> {item.bill_current_status}</p>}
    {item.bill_next_step && <p className="mt-2 text-sm leading-6 text-[var(--color-text-2)] sm:text-base">{item.bill_next_step}</p>}
    {item.bill_latest_action && <p className="mt-3 border-t border-white/10 pt-3 text-xs leading-5 text-[#94A3B8]"><span className="font-bold text-[#CBD5E1]">Latest official action:</span> {item.bill_latest_action}{item.bill_latest_action_date ? ` · ${postedDate(item.bill_latest_action_date)}` : ''}</p>}
  </section>;
}

function SummaryPoints({ itemId, label, text, suffix = '' }: { itemId: string; label: string; text: string; suffix?: string }) {
  const points = summaryToPoints(text, 4, 180);
  if (!points.length) return null;

  return <section className="mt-4 rounded-lg border border-[#334155] bg-[#0D131F] p-4 sm:p-5" aria-labelledby={`official-summary-${itemId}${suffix}`}>
    <h3 id={`official-summary-${itemId}${suffix}`} className="text-base font-bold text-white sm:text-lg">{label}</h3>
    <ul aria-label={label} className="mt-3 grid list-disc gap-2.5 pl-5 text-sm leading-6 text-[#DDE2F4] marker:text-[#F5B800] sm:text-base">
      {points.map((point, index) => <li key={`${index}-${point}`} className="pl-1">{point}</li>)}
    </ul>
  </section>;
}

function OfficialSummaryPoints({ item }: { item: GovernmentFeedEvent }) {
  if (item.event_type === 'donation_batch') return null;
  if (item.event_type.startsWith('forecast_') || item.event_type.startsWith('promise_')) return null;
  if (item.event_type === 'product_recall' || item.event_type === 'sanctions_match' || item.event_type === 'sec_filing_batch') return null;
  if (item.event_type === 'political_donation') {
    return <SummaryPoints itemId={item.id} label="What the filing shows" text={item.summary} />;
  }
  if (item.event_type === 'member_vote' || item.event_type === 'roll_call_vote') return null;
  return <SummaryPoints itemId={item.id} label="Official update" text={item.summary} />;
}

function MoneyDetails({ item }: { item: GovernmentFeedEvent }) {
  const [expanded, setExpanded] = useState(false);
  if (item.event_type !== 'political_donation' && item.event_type !== 'donation_batch') return null;
  const formattedAmount = typeof item.money_amount === 'number'
    ? new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(item.money_amount)
    : null;
  const recipients = item.money_recipients || [];
  const visibleRecipients = expanded ? recipients : recipients.slice(0, 3);
  const details = item.event_type === 'donation_batch' ? [
    { label: 'Total contributed', value: formattedAmount },
    { label: 'Recipients', value: String(item.money_recipient_count || recipients.length || 0) },
    { label: 'Election cycle', value: item.money_cycle },
  ] : [
    { label: 'Amount', value: formattedAmount },
    { label: 'Recipient', value: item.money_recipient_name },
    { label: 'Election cycle', value: item.money_cycle },
  ].filter((entry) => entry.value);
  return <section className="mt-4 rounded-lg border border-emerald-400/30 bg-emerald-400/[0.07] p-4 sm:p-5" aria-labelledby={`money-details-${item.id}`}>
    <h3 id={`money-details-${item.id}`} className="text-base font-bold text-white sm:text-lg">{item.event_type === 'donation_batch' ? 'FEC contribution report' : 'FEC donation record'}</h3>
    <dl className="mt-3 grid gap-3 sm:grid-cols-3">
      {details.map((entry) => <div key={entry.label} className="rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3">
        <dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">{entry.label}</dt>
        <dd className="mt-1 text-sm font-bold text-[#E2E8F0] sm:text-base">{entry.value}</dd>
      </div>)}
    </dl>
    {recipients.length > 0 && <div className="mt-4 border-t border-white/10 pt-3">
      <h4 className="text-sm font-bold text-white">Recipients</h4>
      <ul className="mt-2 grid gap-2" aria-label="Contribution recipients">
        {visibleRecipients.map((recipient) => <li key={`${recipient.person_id}-${recipient.amount}`} className="flex items-center justify-between gap-3 rounded-lg bg-[#0D131F]/70 px-3 py-2.5 text-sm">
          <span className="min-w-0">
            <Link to={`/politics/people/${encodeURIComponent(recipient.person_id)}`} className="font-bold text-[#E2E8F0] hover:underline">{recipient.display_name}</Link>
            <span className="ml-2 text-xs text-[#94A3B8]">{representativeIdentity(recipient)}</span>
          </span>
          <strong className="shrink-0 text-emerald-200">{new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(recipient.amount)}</strong>
        </li>)}
      </ul>
      {recipients.length > 3 && <button type="button" aria-expanded={expanded} onClick={() => setExpanded((value) => !value)} className="mt-2 inline-flex min-h-11 w-full items-center justify-center gap-1.5 rounded-lg border border-emerald-300/25 bg-[#0D131F] px-3 text-sm font-bold text-emerald-100 outline-none transition hover:border-emerald-300/50 focus-visible:ring-2 focus-visible:ring-emerald-300">
        <Users aria-hidden="true" className="h-4 w-4" />
        {expanded ? 'Show fewer recipients' : `View all ${recipients.length} recipients`}
        <ChevronDown aria-hidden="true" className={`h-4 w-4 transition-transform ${expanded ? 'rotate-180' : ''}`} />
      </button>}
    </div>}
    <p className="mt-3 text-xs leading-5 text-[#94A3B8]">A disclosed political contribution is public-record context; it does not by itself prove influence or wrongdoing.</p>
  </section>;
}

function InfluenceDetails({ item }: { item: GovernmentFeedEvent }) {
  const [expanded, setExpanded] = useState(false);
  if (!['congressional_trade_batch', 'lobbying_filing', 'government_contract_award', 'enforcement_action', 'regulatory_comment', 'state_bill_update', 'anomaly_detected', 'closed_influence_loop'].includes(item.event_type)) return null;
  const records = item.influence_records || [];
  const visible = expanded ? records : records.slice(0, 3);
  const formattedAmount = typeof item.influence_amount === 'number'
    ? new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(item.influence_amount)
    : null;
  const heading = item.event_type === 'congressional_trade_batch' ? 'Congressional trade disclosure'
    : item.event_type === 'lobbying_filing' ? 'Lobbying disclosure'
      : item.event_type === 'government_contract_award' ? 'Federal contract award'
        : item.event_type === 'enforcement_action' ? 'Official enforcement action'
          : item.event_type === 'regulatory_comment' ? 'Federal regulatory comment'
            : item.event_type === 'state_bill_update' ? 'State legislation record'
              : item.event_type === 'anomaly_detected' ? 'Evidence pattern for review'
                : 'Closed influence loop';
  const recordTitle = (record: (typeof records)[number], index: number) => record.asset || record.title || record.description || record.award_id || record.client || `Record ${index + 1}`;
  const recordMeta = (record: (typeof records)[number]) => [
    record.ticker,
    record.transaction_type,
    record.amount_range,
    record.registrant,
    record.agency,
    record.contract_type,
    record.enforcement_type,
    record.identifier,
    record.sponsor,
    record.docket_id,
    typeof record.amount === 'number' ? new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(record.amount) : null,
    typeof record.penalty_amount === 'number' ? `${new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(record.penalty_amount)} penalty` : null,
  ].filter(Boolean).join(' · ');
  return <section className={`mt-4 rounded-lg border p-4 sm:p-5 ${['enforcement_action', 'anomaly_detected', 'closed_influence_loop'].includes(item.event_type) ? 'border-rose-400/30 bg-rose-400/[0.07]' : 'border-emerald-400/30 bg-emerald-400/[0.07]'}`} aria-labelledby={`influence-details-${item.id}`}>
    <h3 id={`influence-details-${item.id}`} className="text-base font-bold text-white sm:text-lg">{heading}</h3>
    <dl className="mt-3 grid gap-3 sm:grid-cols-3">
      {[
        { label: 'Amount', value: formattedAmount },
        { label: 'Period', value: item.influence_period },
        { label: 'Records', value: item.influence_record_count ? String(item.influence_record_count) : null },
        { label: 'Agency', value: item.influence_agency },
        { label: 'Type', value: item.influence_type },
      ].filter((entry) => entry.value).slice(0, 3).map((entry) => <div key={entry.label} className="rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3">
        <dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">{entry.label}</dt>
        <dd className="mt-1 text-sm font-bold text-[#E2E8F0] sm:text-base">{entry.value}</dd>
      </div>)}
    </dl>
    {visible.length > 0 && <ul className="mt-4 grid gap-2 border-t border-white/10 pt-3" aria-label={`${heading} records`}>
      {visible.map((record, index) => <li key={`${record.source_url || record.award_id || recordTitle(record, index)}-${index}`} className="rounded-lg bg-[#0D131F]/70 px-3 py-3 text-sm">
        {record.source_url ? <a href={record.source_url} target="_blank" rel="noreferrer" className="font-bold text-[#E2E8F0] hover:underline">{recordTitle(record, index)}</a> : <strong className="text-[#E2E8F0]">{recordTitle(record, index)}</strong>}
        {recordMeta(record) && <span className="mt-1 block text-xs leading-5 text-[#94A3B8]">{recordMeta(record)}</span>}
        {(record.issues || record.specific_issues) && <span className="mt-1 block text-xs leading-5 text-[#CBD5E1]">{record.specific_issues || record.issues}</span>}
      </li>)}
    </ul>}
    {records.length > 3 && <button type="button" aria-expanded={expanded} onClick={() => setExpanded((value) => !value)} className="mt-2 inline-flex min-h-11 w-full items-center justify-center gap-1.5 rounded-lg border border-emerald-300/25 bg-[#0D131F] px-3 text-sm font-bold text-emerald-100 outline-none transition hover:border-emerald-300/50 focus-visible:ring-2 focus-visible:ring-emerald-300">
      <Users aria-hidden="true" className="h-4 w-4" />
      {expanded ? 'Show fewer records' : `View all ${records.length} records`}
      <ChevronDown aria-hidden="true" className={`h-4 w-4 transition-transform ${expanded ? 'rotate-180' : ''}`} />
    </button>}
    {item.influence_disclaimer && <p className="mt-3 text-xs leading-5 text-[#94A3B8]">{item.influence_disclaimer}</p>}
  </section>;
}

function probability(value: number | undefined) {
  return typeof value === 'number' ? `${Math.round(value * 100)}%` : '-';
}

type ForecastItem = Pick<GovernmentFeedEvent, 'id' | 'event_type' | 'headline' | 'forecast_market_id' |
  'forecast_external_id' | 'forecast_question' | 'forecast_status' | 'forecast_options' |
  'forecast_closes_at' | 'forecast_resolved_option'>;

export function ForecastDetails({ item, initialChoice }: { item: ForecastItem; initialChoice?: string | null }) {
  const [currentChoice, setCurrentChoice] = useState(initialChoice ?? null);
  const [savingChoice, setSavingChoice] = useState('');
  const [forecastNotice, setForecastNotice] = useState('');
  const [unavailable, setUnavailable] = useState(false);
  const externalId = item.forecast_external_id;
  const marketId = externalId || item.forecast_market_id;
  const movement = item.event_type === 'forecast_movement';
  const closed = item.forecast_closes_at && Date.parse(item.forecast_closes_at) <= Date.now();
  const interactive = item.event_type === 'forecast_opened' && Boolean(marketId) && item.forecast_status === 'open' && !closed && !unavailable;
  const choiceChanged = useRef(false);

  useEffect(() => {
    if (!interactive || !marketId || initialChoice !== undefined) return;
    let active = true;
    const request = externalId ? fetchExternalForecastById(marketId) : fetchForecastById(marketId);
    request.then((market) => {
      if (!active || choiceChanged.current) return;
      setCurrentChoice(market.current_user_choice);
      if (('status' in market && market.status !== 'open') || Date.parse(market.closes_at) <= Date.now()) setUnavailable(true);
    }).catch(() => {
      if (active && !choiceChanged.current) setForecastNotice('Could not load your saved prediction.');
    });
    return () => { active = false; };
  }, [externalId, marketId, interactive, initialChoice]);

  if (!item.event_type.startsWith('forecast_')) return null;

  async function choose(optionKey: string) {
    if (!marketId) return;
    choiceChanged.current = true;
    setSavingChoice(optionKey);
    setForecastNotice('');
    try {
      const market = await (externalId ? setExternalForecast(marketId, optionKey) : setForecastById(marketId, optionKey));
      setCurrentChoice(market.current_user_choice);
      setForecastNotice('Prediction saved. You can change it until this forecast closes.');
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : '';
      setForecastNotice(/401|not authenticated|authentication required/i.test(message)
        ? 'Sign in to save your prediction.'
        : (message || 'Prediction could not be saved.'));
    } finally {
      setSavingChoice('');
    }
  }

  return <section className="mt-4 rounded-lg border border-sky-400/30 bg-sky-400/[0.07] p-4 sm:p-5" aria-labelledby={`forecast-details-${item.id}`}>
    <h3 id={`forecast-details-${item.id}`} className="text-base font-bold text-white sm:text-lg">{movement ? 'What moved' : item.event_type === 'forecast_resolved' ? 'Forecast result' : 'Civic forecast'}</h3>
    {item.forecast_question && item.forecast_question !== item.headline && <p className="mt-2 text-sm leading-6 text-[#DDE2F4] sm:text-base">{item.forecast_question}</p>}
    {interactive && item.forecast_options && item.forecast_options.length > 0 && <div role="group" aria-label={`Predict: ${item.forecast_question || item.headline}`} aria-busy={Boolean(savingChoice)} className="mt-3 grid grid-cols-2 gap-2">
      {item.forecast_options.map((option, index) => {
        const optionKey = option.key || option.label || `option-${index + 1}`;
        const label = option.label || option.key || `Option ${index + 1}`;
        const selected = currentChoice === optionKey;
        const yes = /^(yes|yea|aye)$/i.test(optionKey) || /^(yes|yea|aye)$/i.test(label);
        const no = /^(no|nay)$/i.test(optionKey) || /^(no|nay)$/i.test(label);
        const tone = yes
          ? selected ? 'border-emerald-300 bg-emerald-500 text-white shadow-[0_0_0_2px_rgba(52,211,153,.22)]' : 'border-emerald-400/55 bg-emerald-400/10 text-emerald-100 hover:border-emerald-300 hover:bg-emerald-400/20'
          : no
            ? selected ? 'border-rose-300 bg-rose-500 text-white shadow-[0_0_0_2px_rgba(251,113,133,.22)]' : 'border-rose-400/55 bg-rose-400/10 text-rose-100 hover:border-rose-300 hover:bg-rose-400/20'
            : selected ? 'border-sky-300 bg-sky-500 text-white' : 'border-white/10 bg-[#0D131F]/80 text-sky-100 hover:border-sky-300/50';
        return <button key={`${optionKey}-${index}`} type="button" aria-label={`Predict ${label}`} aria-pressed={selected} disabled={Boolean(savingChoice)} onClick={() => choose(optionKey)} className={`min-h-[72px] rounded-lg border px-3 py-3 text-left outline-none transition disabled:cursor-wait disabled:opacity-70 focus-visible:ring-2 focus-visible:ring-sky-300 ${tone}`}>
          <span className={`text-[11px] font-semibold uppercase tracking-[0.08em] ${selected ? 'text-white' : yes ? 'text-emerald-200' : no ? 'text-rose-200' : 'text-[#94A3B8]'}`}>{label}</span>
          {externalId && typeof option.probability === 'number' && <span className="block text-xs">Polymarket {probability(option.probability)}</span>}
          <span className="mt-1 block text-sm font-bold sm:text-base">{selected ? 'Your prediction' : 'Choose this answer'}</span>
        </button>;
      })}
    </div>}
    {item.forecast_options && item.forecast_options.length > 0 && !interactive && <dl className="mt-3 grid gap-2 sm:grid-cols-2">
      {item.forecast_options.map((option, index) => <div key={`${option.key || option.label}-${index}`} className="rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3">
        <dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">{option.label || option.key || `Option ${index + 1}`}</dt>
        <dd className="mt-1 text-sm font-bold text-sky-100 sm:text-base">
          {movement ? `${probability(option.probability_before)} → ${probability(option.probability_after)}` : typeof option.probability === 'number' ? probability(option.probability) : item.forecast_resolved_option === (option.label || option.key) ? 'Resolved outcome' : 'Available choice'}
        </dd>
      </div>)}
    </dl>}
    {forecastNotice && <p role="status" className="mt-3 text-xs font-semibold text-[#DDE2F4]">{forecastNotice} {forecastNotice.startsWith('Sign in') && <Link className="text-sky-200 underline" to={`/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`}>Sign in</Link>}</p>}
    {item.forecast_closes_at && <p className="mt-3 text-xs text-[#94A3B8]"><span className="font-bold text-[#CBD5E1]">{closed ? 'Predictions closed:' : 'Predictions close:'}</span> {postedDate(item.forecast_closes_at)}</p>}
    <p className="mt-3 border-t border-white/10 pt-3 text-xs leading-5 text-[#94A3B8]">Civic forecasts use changeable predictions only. No money, purchases, prizes, payouts, or transferable points.</p>
  </section>;
}

const promiseStatusLabel: Record<string, string> = {
  pending: 'Pending',
  in_progress: 'In progress',
  partially_fulfilled: 'Partially fulfilled',
  fulfilled: 'Kept',
  broken: 'Broken',
};

const promiseActionTone: Record<string, string> = {
  kept: 'text-emerald-200',
  broken: 'text-rose-200',
  mixed: 'text-amber-200',
  pending: 'text-[#CBD5E1]',
};

function PromiseDetails({ item }: { item: GovernmentFeedEvent }) {
  const [expanded, setExpanded] = useState(false);
  if (!item.event_type.startsWith('promise_')) return null;
  const promises = item.promise_items || [];
  const visible = expanded ? promises : promises.slice(0, 3);
  const hasActionRecords = Boolean(item.promise_action_record || promises.some((promise) => promise.action_record));
  return <section className="mt-4 rounded-lg border border-violet-400/30 bg-violet-400/[0.07] p-4 sm:p-5" aria-labelledby={`promise-details-${item.id}`}>
    <h3 id={`promise-details-${item.id}`} className="text-base font-bold text-white sm:text-lg">Promise tracker update</h3>
    {(item.promise_status || item.promise_action_record) && <dl className="mt-3 grid gap-2 sm:grid-cols-2">
      {item.promise_status && <div className="rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3">
        <dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">Overall promise status</dt>
        <dd className="mt-1 text-sm font-bold text-violet-100 sm:text-base">{promiseStatusLabel[item.promise_status] || item.promise_status.replaceAll('_', ' ')}</dd>
      </div>}
      {item.promise_action_record && <div className="rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3">
        <dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">Legislative action record</dt>
        <dd className={`mt-1 text-sm font-bold sm:text-base ${promiseActionTone[item.promise_action_record.verdict] || 'text-violet-100'}`}>{item.promise_action_record.label}</dd>
      </div>}
    </dl>}
    {item.promise_evidence_title && <p className="mt-3 rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3 text-sm font-semibold text-[#E2E8F0]">{item.promise_evidence_title}</p>}
    {visible.length > 0 && <ul className="mt-3 grid gap-2" aria-label="Documented representative promises">
      {visible.map((promise) => <li key={promise.id} className="rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3">
        <Link to={promise.path} className="text-sm font-bold text-[#E2E8F0] hover:underline sm:text-base">{promise.title}</Link>
        <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs font-semibold">
          {promise.status && <span className="text-violet-200"><span className="text-[#94A3B8]">Outcome:</span> {promiseStatusLabel[promise.status] || promise.status.replaceAll('_', ' ')}</span>}
          {promise.action_record && <span className={promiseActionTone[promise.action_record.verdict] || 'text-violet-100'}><span className="text-[#94A3B8]">Actions:</span> {promise.action_record.label}</span>}
        </div>
      </li>)}
    </ul>}
    {promises.length > 3 && <button type="button" aria-expanded={expanded} onClick={() => setExpanded((value) => !value)} className="mt-2 inline-flex min-h-11 w-full items-center justify-center gap-1.5 rounded-lg border border-violet-300/25 bg-[#0D131F] px-3 text-sm font-bold text-violet-100 outline-none transition hover:border-violet-300/50 focus-visible:ring-2 focus-visible:ring-violet-300">
      <Users aria-hidden="true" className="h-4 w-4" />
      {expanded ? 'Show fewer promises' : `View all ${promises.length} promises`}
      <ChevronDown aria-hidden="true" className={`h-4 w-4 transition-transform ${expanded ? 'rotate-180' : ''}`} />
    </button>}
    {hasActionRecords && <p className="mt-3 text-xs leading-5 text-[#94A3B8]">Overall status tracks whether the promised result occurred. The action record measures approved votes and bill sponsorship separately.</p>}
  </section>;
}

function RecallSummary({ item }: { item: GovernmentFeedEvent }) {
  if (item.event_type !== 'product_recall') return null;
  const facts = [
    { label: 'Agency', value: item.recall_agency },
    { label: item.recall_agency === 'NHTSA' ? 'Campaign' : 'Recall number', value: item.recall_number },
    { label: 'Classification', value: item.recall_classification },
    { label: 'Status', value: item.recall_status },
    { label: 'Component', value: item.recall_component },
  ].filter((fact) => fact.value);
  return <section className="mt-4 rounded-lg border border-rose-400/30 bg-rose-400/[0.07] p-4 sm:p-5" aria-labelledby={`recall-details-${item.id}`}>
    <h3 id={`recall-details-${item.id}`} className="text-base font-bold text-white sm:text-lg">Official recall record</h3>
    {facts.length > 0 && <dl className="mt-3 grid gap-2 sm:grid-cols-2">
      {facts.map((fact) => <div key={fact.label} className="rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3">
        <dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">{fact.label}</dt>
        <dd className="mt-1 text-sm font-bold text-[#FDE7EA] sm:text-base">{fact.value}</dd>
      </div>)}
    </dl>}
    {item.recall_product && <p className="mt-3 text-sm leading-6 text-[#E2E8F0]"><span className="font-bold text-rose-200">Affected product:</span> {item.recall_product}</p>}
  </section>;
}

function RecallDetails({ item }: { item: GovernmentFeedEvent }) {
  if (item.event_type !== 'product_recall' || !(item.recall_reason || item.recall_consequence || item.recall_remedy)) return null;
  return <div className="mt-3 rounded-lg border border-rose-400/30 bg-rose-400/[0.07] px-4 pb-4 pt-2 sm:px-5">
    {item.recall_reason && <p className="mt-2 text-sm leading-6 text-[#DDE2F4]"><span className="font-bold text-rose-200">What happened:</span> {item.recall_reason}</p>}
    {item.recall_consequence && <p className="mt-2 text-sm leading-6 text-[#DDE2F4]"><span className="font-bold text-rose-200">Risk:</span> {item.recall_consequence}</p>}
    {item.recall_remedy && <p className="mt-2 text-sm leading-6 text-[#DDE2F4]"><span className="font-bold text-emerald-200">Remedy:</span> {item.recall_remedy}</p>}
  </div>;
}

function SanctionDetails({ item }: { item: GovernmentFeedEvent }) {
  if (item.event_type !== 'sanctions_match') return null;
  const facts = [
    { label: 'Authority', value: item.sanction_authority },
    { label: 'List status', value: item.sanction_status },
    { label: 'Source record name', value: item.sanction_record_name },
    { label: 'Checked', value: item.sanction_checked_at ? postedDate(item.sanction_checked_at) : null },
  ].filter((fact) => fact.value);
  return <section className="mt-4 rounded-lg border border-rose-400/30 bg-rose-400/[0.07] p-4 sm:p-5" aria-labelledby={`sanction-details-${item.id}`}>
    <h3 id={`sanction-details-${item.id}`} className="text-base font-bold text-white sm:text-lg">Official sanctions record</h3>
    {facts.length > 0 && <dl className="mt-3 grid gap-2 sm:grid-cols-2">
      {facts.map((fact) => <div key={fact.label} className="rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3">
        <dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">{fact.label}</dt>
        <dd className="mt-1 text-sm font-bold text-[#FDE7EA] sm:text-base">{fact.value}</dd>
      </div>)}
    </dl>}
    {item.sanction_programs && <p className="mt-3 text-sm leading-6 text-[#DDE2F4]"><span className="font-bold text-rose-200">Programs or lists:</span> {item.sanction_programs}</p>}
    <p className="mt-3 text-xs leading-5 text-[#94A3B8]">This reports an official-source list match. It does not independently establish wrongdoing, and name-only matches are not published.</p>
  </section>;
}

function SecFilingDetails({ item }: { item: GovernmentFeedEvent }) {
  const [expanded, setExpanded] = useState(false);
  if (item.event_type !== 'sec_filing_batch') return null;
  const filings = item.sec_filings || [];
  const visibleFilings = expanded ? filings : filings.slice(0, 3);
  const forms = item.sec_form_types || [];
  return <section className="mt-4 rounded-lg border border-amber-400/30 bg-amber-400/[0.07] p-4 sm:p-5" aria-labelledby={`sec-details-${item.id}`}>
    <h3 id={`sec-details-${item.id}`} className="text-base font-bold text-white sm:text-lg">SEC EDGAR disclosure</h3>
    <dl className="mt-3 grid gap-2 sm:grid-cols-3">
      <div className="rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3">
        <dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">Filed</dt>
        <dd className="mt-1 text-sm font-bold text-amber-100 sm:text-base">{item.sec_filing_date ? postedDate(item.sec_filing_date) : 'Date unavailable'}</dd>
      </div>
      <div className="rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3">
        <dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">Filings</dt>
        <dd className="mt-1 text-sm font-bold text-amber-100 sm:text-base">{item.sec_filing_count || filings.length}</dd>
      </div>
      <div className="rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3">
        <dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">Forms</dt>
        <dd className="mt-1 text-sm font-bold text-amber-100 sm:text-base">{forms.join(', ') || 'SEC filing'}</dd>
      </div>
    </dl>
    {filings.length > 0 && <div className="mt-4 border-t border-white/10 pt-3">
      <ul className="grid gap-2" aria-label="SEC filings">
        {visibleFilings.map((filing) => <li key={filing.accession_number} className="rounded-lg bg-[#0D131F]/70 px-3 py-3 text-sm">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <strong className="text-amber-100">Form {filing.form_type}</strong>
              <p className="mt-1 break-all text-xs text-[#94A3B8]">{filing.accession_number}</p>
            </div>
            <a href={filing.filing_url} target="_blank" rel="noreferrer" className="inline-flex min-h-9 shrink-0 items-center gap-1 rounded-lg border border-amber-300/25 px-2.5 text-xs font-bold text-amber-100 hover:border-amber-300/50"><ExternalLink className="h-3.5 w-3.5" />View</a>
          </div>
          {filing.description && <p className="mt-2 leading-5 text-[#DDE2F4]">{filing.description}</p>}
        </li>)}
      </ul>
      {filings.length > 3 && <button type="button" aria-expanded={expanded} onClick={() => setExpanded((value) => !value)} className="mt-2 inline-flex min-h-11 w-full items-center justify-center gap-1.5 rounded-lg border border-amber-300/25 bg-[#0D131F] px-3 text-sm font-bold text-amber-100 outline-none transition hover:border-amber-300/50 focus-visible:ring-2 focus-visible:ring-amber-300">
        <FileText aria-hidden="true" className="h-4 w-4" />
        {expanded ? 'Show fewer filings' : `View all ${filings.length} filings`}
        <ChevronDown aria-hidden="true" className={`h-4 w-4 transition-transform ${expanded ? 'rotate-180' : ''}`} />
      </button>}
    </div>}
    <p className="mt-3 text-xs leading-5 text-[#94A3B8]">These are public company disclosures. A filing does not by itself establish wrongdoing.</p>
  </section>;
}

function EmissionsDetails({ item }: { item: GovernmentFeedEvent }) {
  const [expanded, setExpanded] = useState(false);
  if (item.event_type !== 'emissions_report') return null;
  const facilities = item.emission_facilities || [];
  const visibleFacilities = expanded ? facilities : facilities.slice(0, 3);
  const formatTons = (value?: number | null) => value == null ? 'Unavailable' : `${Math.round(value).toLocaleString()} tCO2e`;
  const changePct = item.emission_yoy_change_pct == null ? null : Math.abs(item.emission_yoy_change_pct * 100);
  return <section className="mt-4 rounded-lg border border-emerald-400/30 bg-emerald-400/[0.07] p-4 sm:p-5" aria-labelledby={`emissions-details-${item.id}`}>
    <h3 id={`emissions-details-${item.id}`} className="text-base font-bold text-white sm:text-lg">EPA greenhouse gas report</h3>
    <dl className="mt-3 grid gap-2 sm:grid-cols-3">
      <div className="rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3"><dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">Reporting year</dt><dd className="mt-1 text-sm font-bold text-emerald-100 sm:text-base">{item.emission_reporting_year || 'Unavailable'}</dd></div>
      <div className="rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3"><dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">Reported total</dt><dd className="mt-1 text-sm font-bold text-emerald-100 sm:text-base">{formatTons(item.emission_total_co2e)}</dd></div>
      <div className="rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3"><dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">Year over year</dt><dd className="mt-1 text-sm font-bold text-emerald-100 sm:text-base">{changePct == null ? 'Unavailable' : `${item.emission_direction} ${changePct.toFixed(1)}%`}</dd></div>
    </dl>
    {facilities.length > 0 && <div className="mt-4 border-t border-white/10 pt-3">
      <h4 className="text-sm font-bold text-white">Reporting facilities</h4>
      <ul className="mt-2 grid gap-2" aria-label="EPA reporting facilities">{visibleFacilities.map((facility, index) => <li key={`${facility.facility_id || facility.facility_name}-${index}`} className="flex items-center justify-between gap-3 rounded-lg bg-[#0D131F]/70 px-3 py-3 text-sm"><div className="min-w-0"><strong className="text-emerald-100">{facility.facility_name}</strong>{facility.state && <p className="mt-1 text-xs text-[#94A3B8]">{facility.state}</p>}</div><span className="shrink-0 font-bold text-emerald-100">{formatTons(facility.total_co2e)}</span></li>)}</ul>
      {facilities.length > 3 && <button type="button" aria-expanded={expanded} onClick={() => setExpanded((value) => !value)} className="mt-2 inline-flex min-h-11 w-full items-center justify-center gap-1.5 rounded-lg border border-emerald-300/25 bg-[#0D131F] px-3 text-sm font-bold text-emerald-100 outline-none transition hover:border-emerald-300/50 focus-visible:ring-2 focus-visible:ring-emerald-300"><BarChart3 aria-hidden="true" className="h-4 w-4" />{expanded ? 'Show fewer facilities' : `View all ${facilities.length} facilities`}<ChevronDown aria-hidden="true" className={`h-4 w-4 transition-transform ${expanded ? 'rotate-180' : ''}`} /></button>}
    </div>}
    <p className="mt-3 text-xs leading-5 text-[#94A3B8]">Facility totals reflect EPA-reported emissions and are not ownership-adjusted. The record does not by itself establish a violation.</p>
  </section>;
}

function FaraDetails({ item }: { item: GovernmentFeedEvent }) {
  const [expanded, setExpanded] = useState(false);
  if (item.event_type !== 'fara_registration_batch') return null;
  const principals = item.fara_foreign_principals || [];
  const visiblePrincipals = expanded ? principals : principals.slice(0, 3);
  return <section className="mt-4 rounded-lg border border-cyan-400/30 bg-cyan-400/[0.07] p-4 sm:p-5" aria-labelledby={`fara-details-${item.id}`}>
    <h3 id={`fara-details-${item.id}`} className="text-base font-bold text-white sm:text-lg">DOJ FARA disclosure</h3>
    <dl className="mt-3 grid gap-2 sm:grid-cols-3">
      <div className="rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3"><dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">Registration</dt><dd className="mt-1 text-sm font-bold text-cyan-100 sm:text-base">{item.fara_registration_number || 'Unavailable'}</dd></div>
      <div className="rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3"><dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">Registered</dt><dd className="mt-1 text-sm font-bold text-cyan-100 sm:text-base">{item.fara_registration_date ? postedDate(item.fara_registration_date) : 'Unavailable'}</dd></div>
      <div className="rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3"><dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">Active agents</dt><dd className="mt-1 text-sm font-bold text-cyan-100 sm:text-base">{item.fara_agent_count ?? 'Unavailable'}</dd></div>
    </dl>
    {principals.length > 0 && <div className="mt-4 border-t border-white/10 pt-3">
      <h4 className="text-sm font-bold text-white">Foreign principals</h4>
      <ul className="mt-2 grid gap-2" aria-label="FARA foreign principals">
        {visiblePrincipals.map((principal, index) => <li key={`${principal.name}-${principal.country || ''}-${index}`} className="flex items-center justify-between gap-3 rounded-lg bg-[#0D131F]/70 px-3 py-3 text-sm"><strong className="min-w-0 text-cyan-100">{principal.name}</strong><span className="shrink-0 text-xs font-semibold text-[#94A3B8]">{principal.country || 'Country unavailable'}</span></li>)}
      </ul>
      {principals.length > 3 && <button type="button" aria-expanded={expanded} onClick={() => setExpanded((value) => !value)} className="mt-2 inline-flex min-h-11 w-full items-center justify-center gap-1.5 rounded-lg border border-cyan-300/25 bg-[#0D131F] px-3 text-sm font-bold text-cyan-100 outline-none transition hover:border-cyan-300/50 focus-visible:ring-2 focus-visible:ring-cyan-300"><Landmark aria-hidden="true" className="h-4 w-4" />{expanded ? 'Show fewer principals' : `View all ${principals.length} principals`}<ChevronDown aria-hidden="true" className={`h-4 w-4 transition-transform ${expanded ? 'rotate-180' : ''}`} /></button>}
    </div>}
    <p className="mt-3 text-xs leading-5 text-[#94A3B8]">FARA registration is a public disclosure requirement. It does not by itself establish illegal conduct or wrongdoing.</p>
  </section>;
}

function VoteResultDetails({ item }: { item: GovernmentFeedEvent }) {
  const [expanded, setExpanded] = useState(false);
  if (item.event_type !== 'member_vote' && item.event_type !== 'roll_call_vote') return null;

  const counts = [
    { label: 'Yea', value: item.vote_yea_count, tone: 'text-emerald-200' },
    { label: 'Nay', value: item.vote_nay_count, tone: 'text-rose-200' },
    { label: 'Present', value: item.vote_present_count, tone: 'text-sky-200' },
    { label: 'Not voting', value: item.vote_not_voting_count, tone: 'text-slate-300' },
  ].filter((entry) => entry.value !== null && entry.value !== undefined);
  const chamber = item.vote_chamber
    ? item.vote_chamber[0].toUpperCase() + item.vote_chamber.slice(1)
    : null;
  const rollCall = chamber && item.vote_roll_number
    ? `${chamber} roll call ${item.vote_roll_number}`
    : chamber || (item.vote_roll_number ? `Roll call ${item.vote_roll_number}` : null);
  const question = item.vote_question?.trim() || item.summary?.trim();
  const members = item.vote_members || [];
  const visibleMembers = expanded ? members : members.slice(0, 3);

  return <section className="mt-4 rounded-lg border border-sky-400/30 bg-sky-400/[0.07] p-4 sm:p-5" aria-labelledby={`vote-result-${item.id}`}>
    <h3 id={`vote-result-${item.id}`} className="text-base font-bold text-white sm:text-lg">Official vote result</h3>
    <div className="mt-3 flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        {question && <p className="text-sm leading-6 text-[#DDE2F4] sm:text-base">{question}</p>}
        {rollCall && <p className="mt-1 text-xs font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">{rollCall}{item.vote_congress ? ` · ${item.vote_congress}th Congress` : ''}</p>}
      </div>
      {item.vote_result && <strong className="rounded-full border border-sky-300/35 bg-sky-300/10 px-3 py-1.5 text-sm text-sky-100">{item.vote_result}</strong>}
    </div>
    {counts.length > 0 && <dl aria-label="Official vote count" className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
      {counts.map((entry) => <div key={entry.label} className="rounded-lg border border-white/10 bg-[#0D131F]/80 px-3 py-3 text-center">
        <dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">{entry.label}</dt>
        <dd className={`mt-1 text-xl font-bold ${entry.tone}`}>{entry.value}</dd>
      </div>)}
    </dl>}
    {members.length > 0 && <div className="mt-4 border-t border-white/10 pt-3">
      <h4 className="text-sm font-bold text-white">Representative votes</h4>
      <ul className="mt-2 grid gap-2" aria-label="Representative roll call positions">
        {visibleMembers.map((member) => <li key={`${member.person_id}-${member.position}`} className="flex items-center justify-between gap-3 rounded-lg bg-[#0D131F]/70 px-3 py-2.5 text-sm">
          <span className="min-w-0">
            <Link to={`/politics/people/${encodeURIComponent(member.person_id)}`} className="font-bold text-[#E2E8F0] hover:underline">{member.display_name}</Link>
            <span className="ml-2 text-xs text-[#94A3B8]">{representativeIdentity(member)}</span>
          </span>
          <strong className={`shrink-0 rounded-full border px-2.5 py-1 text-xs ${/^(yea|yes|aye)$/i.test(member.position) ? 'border-emerald-400/35 bg-emerald-400/10 text-emerald-200' : /^(nay|no)$/i.test(member.position) ? 'border-rose-400/35 bg-rose-400/10 text-rose-200' : 'border-slate-400/35 bg-slate-400/10 text-slate-200'}`}>{member.position}</strong>
        </li>)}
      </ul>
      {members.length > 3 && <button type="button" aria-expanded={expanded} onClick={() => setExpanded((value) => !value)} className="mt-2 inline-flex min-h-11 w-full items-center justify-center gap-1.5 rounded-lg border border-sky-300/25 bg-[#0D131F] px-3 text-sm font-bold text-sky-100 outline-none transition hover:border-sky-300/50 focus-visible:ring-2 focus-visible:ring-sky-300">
        <Users aria-hidden="true" className="h-4 w-4" />
        {expanded ? 'Show fewer votes' : `View all ${members.length} votes`}
        <ChevronDown aria-hidden="true" className={`h-4 w-4 transition-transform ${expanded ? 'rotate-180' : ''}`} />
      </button>}
    </div>}
  </section>;
}

function VoteBillDetails({ item, billPath }: { item: GovernmentFeedEvent; billPath: string | null }) {
  if ((item.event_type !== 'member_vote' && item.event_type !== 'roll_call_vote') || !item.bill_display) return null;
  const content = <>
    <span className="text-[11px] font-bold uppercase tracking-[0.12em] text-[#F5B800]">Bill voted on</span>
    <strong className="mt-1 block text-base leading-6 text-white sm:text-lg">
      {item.bill_display}{item.bill_title ? `: ${item.bill_title}` : ''}
    </strong>
  </>;

  return <section className="mt-4 rounded-lg border border-[#F5B800]/35 bg-[#F5B800]/[0.06] px-4 py-3 sm:px-5">
    {billPath ? <Link to={billPath} className="block rounded-sm outline-none hover:underline focus-visible:ring-2 focus-visible:ring-[#F5B800]">{content}</Link> : content}
  </section>;
}

export default function OfficialFeedCard({ item, topics, onReaction, onSave, onComments, onHideType, onAddAgenda }: Props) {
  const [busy, setBusy] = useState('');
  const [detailsExpanded, setDetailsExpanded] = useState(false);
  const isVoteEvent = item.event_type === 'member_vote' || item.event_type === 'roll_call_vote';
  const isMoneyEvent = ['political_donation', 'donation_batch', 'congressional_trade_batch', 'lobbying_filing', 'government_contract_award', 'enforcement_action'].includes(item.event_type);
  const forecastPath = item.forecast_external_id ? `/forecasts/external/${item.forecast_external_id}`
    : item.forecast_market_id ? `/forecasts/market/${item.forecast_market_id}` : item.forecast_path;
  const isForecastEvent = item.event_type.startsWith('forecast_');
  const isPromiseEvent = item.event_type.startsWith('promise_');
  const isPetitionEvent = item.event_type.startsWith('petition_');
  const publicSignalAuthorities: Partial<Record<GovernmentFeedEvent['event_type'], string>> = {
    major_insider_trade: 'U.S. Securities and Exchange Commission',
    health_safety_alert: 'U.S. Food and Drug Administration',
    consumer_complaint_spike: 'Consumer Financial Protection Bureau',
    major_court_event: item.source_label.replace(/\s+court record$/i, ''),
  };
  const publicSignalAuthority = publicSignalAuthorities[item.event_type];
  const isAccountabilityEvent = Boolean(publicSignalAuthority) || item.event_type === 'product_recall' || item.event_type === 'sanctions_match' || item.event_type === 'sec_filing_batch' || item.event_type === 'emissions_report' || item.event_type === 'fara_registration_batch' || item.event_type === 'regulatory_comment' || item.event_type === 'state_bill_update' || item.event_type === 'anomaly_detected' || item.event_type === 'closed_influence_loop';
  const sourceDescriptor = publicSignalAuthority ? item.source_label : item.event_type === 'congressional_trade_batch' ? 'Official STOCK Act disclosure'
    : item.event_type === 'lobbying_filing' ? 'Senate LDA filing'
      : item.event_type === 'government_contract_award' ? 'USASpending.gov award'
        : item.event_type === 'enforcement_action' ? `${item.influence_agency || 'Official'} enforcement record`
          : isMoneyEvent ? 'Federal Election Commission filing'
            : isForecastEvent ? 'Forecast update'
              : isPromiseEvent ? 'Promise tracker'
                : isPetitionEvent ? 'Community petition'
                : item.event_type === 'sanctions_match' ? `${item.sanction_authority || 'Official'} sanctions record`
                  : item.event_type === 'sec_filing_batch' ? 'SEC EDGAR disclosure'
                    : item.event_type === 'emissions_report' ? 'EPA greenhouse gas report'
                      : item.event_type === 'fara_registration_batch' ? 'DOJ FARA disclosure'
                        : item.event_type === 'regulatory_comment' ? 'Regulations.gov comment'
                          : item.event_type === 'state_bill_update' ? 'OpenStates bill record'
                            : item.event_type === 'anomaly_detected' ? 'Evidence review'
                              : item.event_type === 'closed_influence_loop' ? 'Source-linked influence analysis'
                                : isAccountabilityEvent ? `${item.recall_agency || 'Official'} recall record`
                                  : 'Official congressional update';
  const billPath = item.bill_id ? `/politics/bill/${encodeURIComponent(item.bill_id)}` : null;
  const personPath = item.person ? `/politics/people/${encodeURIComponent(item.person.person_id)}` : null;
  const shareUrl = governmentFeedShareUrl(item.id);
  const personMeta = item.person ? representativeIdentity(item.person) : '';
  // Published cards can still carry the topic slug stored before the rename.
  const currentTopic = item.issue?.slug === 'government-reform'
    ? { slug: 'government-corruption', title: 'Government Corruption & Fraud' }
    : item.issue || legislationTopic;
  const billContext = item.bill_id && item.bill_display ? {
    issueSlug: currentTopic.slug,
    billId: item.bill_id,
    billNumber: item.bill_display,
    billTitle: item.bill_title || '',
  } : null;
  const representativeActivityContext = item.person && !billContext ? {
    id: item.id,
    label: isPromiseEvent ? 'Promise tracker update' : isPetitionEvent ? 'Petition update' : isMoneyEvent ? 'Money and influence update' : isForecastEvent ? 'Forecast update' : isAccountabilityEvent ? 'Accountability update' : 'Official update',
    title: item.headline,
    path: item.petition_path || item.promise_path || forecastPath || personPath,
  } : null;
  const feedType = isVoteEvent ? 'votes' : isMoneyEvent ? 'money' : isForecastEvent ? 'forecasts' : isPromiseEvent ? 'promises' : isPetitionEvent ? 'petitions' : isAccountabilityEvent ? 'accountability' : 'legislation';
  const compactSourceLabel = item.source_label.toLowerCase().includes('roll call') ? 'Roll call' : 'Source';
  const run = async (key: string, task?: () => Promise<void> | void) => {
    if (!task) return;
    setBusy(key);
    try { await task(); } finally { setBusy(''); }
  };

  return <article data-official-event-id={item.id} className="feed-theme-card w-full min-w-0 max-w-full scroll-mt-28 overflow-hidden rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-1)] shadow-[0_16px_40px_rgba(0,0,0,.10)]">
    <div className="min-w-0 max-w-full p-4 sm:p-5">
      <div className="grid min-w-0 max-w-full grid-cols-[minmax(0,1fr)_minmax(0,48%)] items-start gap-x-2 gap-y-2 sm:flex sm:justify-between sm:gap-3">
        <div className="contents sm:flex sm:min-w-0 sm:flex-col sm:items-start sm:gap-0.5">
          <FeedTypePicker currentType={feedType} onHideType={onHideType} />
          <div data-official-card-topic className="col-span-2 row-start-2 min-w-0 sm:block">
            <FeedTopicPicker currentTopic={currentTopic} topics={topics} onAddAgenda={onAddAgenda} />
          </div>
        </div>
        <div data-official-card-top-actions className="col-start-2 row-start-1 flex min-w-0 max-w-full flex-col items-end gap-2 overflow-hidden sm:shrink-0 sm:overflow-visible">
          <span title={item.label} className={`block max-w-full truncate rounded-full border px-3 py-1.5 text-[11px] font-bold ${voteLabelClass(item)}`}>{item.label}</span>
          {/* Cross-phase invariant: every representative-specific system card exposes both actions. */}
          {item.person ? <>
            <FollowButton entityType="person" entityId={item.person.person_id} entityName={item.person.display_name} compact />
            <div className="max-w-full overflow-hidden"><RepresentativeActPanel
              personId={item.person.person_id}
              displayName={item.person.display_name}
              issueSlug={currentTopic.slug}
              billContext={billContext}
              activityContext={representativeActivityContext}
              buttonLabel="Contact office"
              buttonVariant="compact"
            /></div>
          </> : item.bill_id && <FollowButton entityType="bill" entityId={item.bill_id} entityName={item.bill_display || item.bill_title || item.bill_id} compact />}
        </div>
      </div>

      <div className="mt-3 flex items-center gap-3">
        <span aria-hidden="true" className="grid h-10 w-10 shrink-0 place-content-center rounded-full bg-[#242D3F] text-[#F5B800]"><EventIcon item={item} /></span>
        <div className="min-w-0">
          <p className="truncate text-sm font-bold">{publicSignalAuthority || item.petition_target_name || item.accountability_entity_name || item.influence_entity_name || item.money_entity_name || item.person?.display_name || (isForecastEvent ? item.forecast_provider?.replace(/^./, (value) => value.toUpperCase()) || 'Civic Forecasts' : 'United States Congress')}</p>
          <p className="text-[11px] text-[#94A3B8]">{sourceDescriptor} · {postedDate(item.occurred_at)}</p>
          {personMeta && <p className="mt-0.5 text-[11px] text-[#64748B]">{personMeta}</p>}
        </div>
      </div>


      <h2 className={`mt-4 break-words text-xl font-bold leading-7 [overflow-wrap:anywhere] sm:text-2xl ${detailsExpanded ? '' : 'line-clamp-3 sm:line-clamp-4'}`}>{item.headline}</h2>
      <ForecastDetails key={item.id} item={item} />
      <RecallSummary item={item} />
      <VoteResultDetails item={item} />
      <VoteBillDetails item={item} billPath={billPath} />
      <OfficialSummaryPoints item={item} />
      <button
        type="button"
        aria-expanded={detailsExpanded}
        aria-controls={`official-details-${item.id}`}
        onClick={() => setDetailsExpanded((expanded) => !expanded)}
        className="mt-2 inline-flex min-h-11 w-full items-center justify-center gap-1.5 rounded-lg border border-[#334155] bg-[#0D131F] px-3 text-sm font-bold text-[#CBD5E1] outline-none transition hover:border-[#64748B] hover:bg-[#1D2433] hover:text-white focus-visible:ring-2 focus-visible:ring-[#38BDF8]"
      >
        {detailsExpanded ? 'View less' : 'View more'}
        <ChevronDown aria-hidden="true" className={`h-4 w-4 transition-transform ${detailsExpanded ? 'rotate-180' : ''}`} />
      </button>
      <div id={`official-details-${item.id}`} hidden={!detailsExpanded}>
        {detailsExpanded && <>
          <RecallDetails item={item} />
          <MoneyDetails item={item} />
          <InfluenceDetails item={item} />
          <PromiseDetails item={item} />
          <SanctionDetails item={item} />
          <SecFilingDetails item={item} />
          <EmissionsDetails item={item} />
          <FaraDetails item={item} />
          {item.bill_summary?.trim() && <SummaryPoints itemId={item.id} label="What this bill does" text={item.bill_summary} suffix="-bill" />}
          <BillNextStep item={item} />
          <OfficialPostVisual item={item} />
        </>}
      </div>

      <div className="mt-4 grid w-full grid-cols-3 gap-2">
        <Link to={`/issues/${currentTopic.slug}`} aria-label={`View ${currentTopic.title} agenda`} className="feed-topic-action inline-flex min-h-12 min-w-0 items-center justify-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.03] px-2 text-xs font-bold text-slate-200 outline-none transition hover:border-white/20 hover:bg-white/[0.07] focus-visible:ring-2 focus-visible:ring-white/50 sm:min-h-16 sm:flex-col sm:gap-1 sm:px-4 sm:text-sm"><span className="inline-flex items-center justify-center gap-1.5"><Zap className="h-4 w-4 shrink-0 fill-current" /><span>Agenda</span></span><span className="hidden w-full text-center text-[11px] font-semibold leading-tight text-slate-400 sm:line-clamp-1">{currentTopic.title}</span></Link>
        <Link to={`/issues/${currentTopic.slug}#federal-jobs`} aria-label={`View ${currentTopic.title} jobs`} className="feed-topic-action inline-flex min-h-12 min-w-0 items-center justify-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.03] px-2 text-xs font-bold text-slate-200 outline-none transition hover:border-white/20 hover:bg-white/[0.07] focus-visible:ring-2 focus-visible:ring-white/50 sm:min-h-16 sm:flex-col sm:gap-1 sm:px-4 sm:text-sm"><span className="inline-flex items-center justify-center gap-1.5"><BriefcaseBusiness className="h-4 w-4 shrink-0" /><span>Jobs</span></span><span className="hidden w-full text-center text-[11px] font-semibold leading-tight text-slate-400 sm:line-clamp-1">{currentTopic.title}</span></Link>
        <Link to={actPetitionSearchPath(currentTopic.slug, currentTopic.title)} aria-label={`Act on ${currentTopic.title}`} className="group inline-flex min-h-12 min-w-0 items-center justify-center gap-1.5 rounded-lg border border-[#F5B800]/45 bg-[#F5B800]/[0.04] px-2 text-xs font-bold text-[#F8C21A] outline-none transition hover:border-[#F5B800] hover:bg-[#F5B800] hover:text-[#080E1A] focus-visible:ring-2 focus-visible:ring-[#38BDF8] active:bg-[#F5B800] active:text-[#080E1A] sm:min-h-16 sm:flex-col sm:gap-1 sm:px-4 sm:text-sm"><span className="inline-flex items-center justify-center gap-1.5"><Vote className="h-4 w-4 shrink-0" /><span>ACT</span></span><span className="hidden w-full text-center text-[11px] font-semibold leading-tight text-[#F8C21A]/70 group-hover:text-[#080E1A]/70 group-active:text-[#080E1A]/70 sm:line-clamp-1">{currentTopic.title}</span></Link>
      </div>

      <div data-official-card-links className={`mt-4 items-center gap-2 border-t border-[#263042] pt-3 ${isVoteEvent || isPromiseEvent || isAccountabilityEvent ? 'grid grid-cols-3 sm:flex sm:flex-wrap' : 'flex flex-wrap'}`}>
        {billPath && <Link to={billPath} aria-label="View bill" className={`${actionClass} min-w-0 gap-1 px-1 text-[11px] sm:w-auto sm:gap-2 sm:px-3 sm:text-xs border-[#F5B800]/50 text-[#F8C21A]`}><FileText className="h-4 w-4 shrink-0" /><span className="sm:hidden">Bill</span><span className="hidden sm:inline">View bill</span></Link>}
        {forecastPath && <Link to={forecastPath} aria-label="View forecast" className={`${actionClass} min-w-0 gap-1 px-2 text-[11px] sm:w-auto sm:gap-2 sm:px-3 sm:text-xs border-sky-400/40 text-sky-200`}><BarChart3 className="h-4 w-4 shrink-0" /><span>View forecast</span></Link>}
        {item.promise_path && <Link to={item.promise_path} aria-label="View promise record" className={`${actionClass} min-w-0 gap-1 px-1 text-[11px] sm:w-auto sm:gap-2 sm:px-3 sm:text-xs border-violet-400/40 text-violet-200`}><FileText className="h-4 w-4 shrink-0" /><span className="sm:hidden">Promise</span><span className="hidden sm:inline">View promise</span></Link>}
        {item.petition_path && <Link to={item.petition_path} aria-label="View petition" className={`${actionClass} min-w-0 gap-1 px-2 text-[11px] sm:w-auto sm:gap-2 sm:px-3 sm:text-xs border-amber-400/40 text-amber-200`}><Users className="h-4 w-4 shrink-0" /><span>View petition</span></Link>}
        {item.accountability_path && <Link to={item.accountability_path} aria-label="View company record" className={`${actionClass} min-w-0 gap-1 px-2 text-[11px] sm:w-auto sm:gap-2 sm:px-3 sm:text-xs border-rose-400/40 text-rose-200`}><ShieldAlert className="h-4 w-4 shrink-0" /><span>View company</span></Link>}
        {item.influence_path && <Link to={item.influence_path} aria-label="View organization" className={`${actionClass} min-w-0 gap-1 px-2 text-[11px] sm:w-auto sm:gap-2 sm:px-3 sm:text-xs border-emerald-400/40 text-emerald-200`}><Landmark className="h-4 w-4 shrink-0" /><span>View organization</span></Link>}
        {personPath && <Link to={personPath} aria-label="View member" className={`${actionClass} min-w-0 gap-1 px-1 text-[11px] sm:w-auto sm:gap-2 sm:px-3 sm:text-xs`}><UserRound className="h-4 w-4 shrink-0" /><span className="sm:hidden">Member</span><span className="hidden sm:inline">View member</span></Link>}
        <a href={item.source_url} target="_blank" rel="noreferrer" aria-label={item.source_label} className={`${actionClass} min-w-0 gap-1 px-1 text-[11px] sm:w-auto sm:gap-2 sm:px-3 sm:text-xs`}><ExternalLink className="h-4 w-4 shrink-0" /><span className="sm:hidden">{compactSourceLabel}</span><span className="hidden sm:inline">{item.source_label}</span></a>
      </div>
      <div className="mt-3">
        <FeedActionBar contentType="official update" likeCount={item.like_count || 0} dislikeCount={item.dislike_count || 0} commentCount={item.comment_count || 0} liked={Boolean(item.liked)} disliked={Boolean(item.disliked)} saved={Boolean(item.saved)} likeBusy={busy === 'like'} dislikeBusy={busy === 'disagree'} saveBusy={busy === 'save'} onLike={() => void run('like', () => onReaction?.('like', !item.liked))} onDislike={() => void run('disagree', () => onReaction?.('disagree', !item.disliked))} onComments={() => onComments?.()} onSave={() => void run('save', () => onSave?.(!item.saved))} shareUrl={shareUrl} shareTitle={item.headline} shareText={item.summary} />
      </div>
      <FeedCommentPreview kind="official" id={item.id} count={item.comment_count || 0} onComments={() => onComments?.()} />
    </div>
  </article>;
}


