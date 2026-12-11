import { ExternalLink, FileText, Landmark, UserRound, Vote } from 'lucide-react';
import { useEffect, useState, type CSSProperties } from 'react';
import { Link } from 'react-router-dom';

import type { GovernmentFeedEvent } from '../api/governmentFeed';
import { summaryToPoints } from '../utils/summaryPoints';
import FeedTopicPicker, { type FeedTopic } from './FeedTopicPicker';
import ShareButton from './ShareButton';

type Props = { item: GovernmentFeedEvent; topics: FeedTopic[] };

const actionClass = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-[#334155] bg-[#0D131F] px-3 text-xs font-semibold text-[#CBD5E1] shadow-sm outline-none transition hover:border-[#64748B] hover:bg-[#1D2433] hover:text-white focus-visible:ring-2 focus-visible:ring-[#38BDF8]';

function postedDate(value: string) {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? 'Date unavailable'
    : new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' }).format(parsed);
}

function EventIcon({ item }: { item: GovernmentFeedEvent }) {
  if (item.event_type === 'member_vote') return <Vote className="h-5 w-5" />;
  if (item.event_type === 'member_sponsored') return <UserRound className="h-5 w-5" />;
  return <Landmark className="h-5 w-5" />;
}

const visualPalettes = [
  ['#0B3B60', '#0D7490'],
  ['#243B6B', '#4F46A5'],
  ['#3F2C65', '#7C3D78'],
  ['#124E46', '#167065'],
  ['#5B321D', '#9A5A28'],
] as const;

function visualStyle(slug: string): CSSProperties {
  const index = [...slug].reduce((total, character) => total + character.charCodeAt(0), 0) % visualPalettes.length;
  const [from, to] = visualPalettes[index];
  return { backgroundImage: `linear-gradient(135deg, ${from}, ${to})` };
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
        {item.person.state && <span className="mt-1 text-sm text-[#CBD5E1]">{item.person.state} � {item.person.chamber ? item.person.chamber[0].toUpperCase() + item.person.chamber.slice(1) : 'Congress'}</span>}
      </figcaption>
    </figure>;
  }

  const topic = item.issue?.title || 'United States Congress';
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

function OfficialSummaryPoints({ item }: { item: GovernmentFeedEvent }) {
  const usesBillSummary = Boolean(item.bill_summary?.trim());
  const label = usesBillSummary ? 'What this bill does' : 'Official update';
  const points = summaryToPoints(item.bill_summary || item.summary, 4, 180);
  if (!points.length) return null;

  return <section className="mt-4 rounded-lg border border-[#334155] bg-[#0D131F] p-4 sm:p-5" aria-labelledby={`official-summary-${item.id}`}>
    <h3 id={`official-summary-${item.id}`} className="text-base font-bold text-white sm:text-lg">{label}</h3>
    <ul aria-label={label} className="mt-3 grid list-disc gap-2.5 pl-5 text-sm leading-6 text-[#DDE2F4] marker:text-[#F5B800] sm:text-base">
      {points.map((point, index) => <li key={`${index}-${point}`} className="pl-1">{point}</li>)}
    </ul>
  </section>;
}

export default function OfficialFeedCard({ item, topics }: Props) {
  const billPath = item.bill_id ? `/politics/bill/${encodeURIComponent(item.bill_id)}` : null;
  const personPath = item.person ? `/politics/person/${encodeURIComponent(item.person.person_id)}` : null;
  const sharePath = billPath || personPath || '/videos';
  const shareUrl = `${window.location.origin}${sharePath}`;
  const personMeta = item.person
    ? [item.person.party, item.person.state, item.person.chamber ? item.person.chamber[0].toUpperCase() + item.person.chamber.slice(1) : null].filter(Boolean).join(' � ')
    : '';

  return <article data-official-event-id={item.id} className="scroll-mt-28 overflow-hidden rounded-xl border border-[#263042] bg-[#161C28] text-[#F1F5F9] shadow-[0_16px_40px_rgba(0,0,0,.16)]">
    <div className="p-4 sm:p-5">
      <div className="flex items-start justify-between gap-3">
        {item.issue
          ? <FeedTopicPicker currentTopic={item.issue} topics={topics} />
          : <span className="inline-flex min-h-8 items-center rounded-full border border-[#334155] bg-[#0D131F] px-3 text-[11px] font-bold uppercase tracking-[0.08em] text-[#F8C21A]">Official record</span>}
        <span className="rounded-full border border-[#F5B800]/35 bg-[#F5B800]/10 px-3 py-1.5 text-[11px] font-bold text-[#F8C21A]">{item.label}</span>
      </div>

      <div className="mt-3 flex items-center gap-3">
        <span aria-hidden="true" className="grid h-10 w-10 shrink-0 place-content-center rounded-full bg-[#242D3F] text-[#F5B800]"><EventIcon item={item} /></span>
        <div className="min-w-0">
          <p className="truncate text-sm font-bold">{item.person?.display_name || 'United States Congress'}</p>
          <p className="text-[11px] text-[#94A3B8]">Official congressional update � {postedDate(item.occurred_at)}</p>
          {personMeta && <p className="mt-0.5 text-[11px] text-[#64748B]">{personMeta}</p>}
        </div>
      </div>

      <h2 className="mt-4 text-xl font-bold leading-7 sm:text-2xl">{item.headline}</h2>
      <OfficialSummaryPoints item={item} />

      <OfficialPostVisual item={item} />

      <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-[#263042] pt-3">
        {billPath && <Link to={billPath} className={`${actionClass} border-[#F5B800]/50 text-[#F8C21A]`}><FileText className="h-4 w-4" />View bill</Link>}
        {personPath && <Link to={personPath} className={actionClass}><UserRound className="h-4 w-4" />View member</Link>}
        <a href={item.source_url} target="_blank" rel="noreferrer" className={actionClass}><ExternalLink className="h-4 w-4" />{item.source_label}</a>
        <ShareButton feedAction ariaLabel="Share this official update" url={shareUrl} title={item.headline} text={item.summary} />
      </div>
    </div>
  </article>;
}


