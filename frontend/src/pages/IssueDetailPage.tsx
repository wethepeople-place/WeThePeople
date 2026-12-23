import { type FormEvent, useEffect, useRef, useState } from 'react';
import {
  ArrowLeft, ArrowRight, ChevronDown, ChevronUp, ExternalLink, FileText,
  Landmark, LoaderCircle, MessageCircle, Play, Search, TrendingUp, Users, Vote,
} from 'lucide-react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import {
  fetchIssueBills,
  fetchIssueEvidence,
  fetchIssueFederalJobs,
  fetchIssueMoney,
  fetchIssueSummary,
  fetchIssueVideos,
  type EvidenceSeries,
  type FederalJob,
  type IssueBill,
  type IssueSource,
  type IssueSummary,
  type IssueVideo,
} from '../api/issues';
import { getApiBaseUrl } from '../api/client';
import IssueVideoDialog from '../components/IssueVideoDialog';
import BillSummaryPoints from '../components/BillSummaryPoints';
import { ISSUE_TRENDS } from '../data/issueTrends';
import { buildRepresentativeLookupPath, formatBillNumber, normalizeZip } from '../lib/billActionContext';
import { useProfileZip } from '../hooks/useProfileZip';

type State = {
  summary: IssueSummary;
  evidence: EvidenceSeries[];
  moneySeries: EvidenceSeries | null;
  bills: IssueBill[];
  billTotal: number;
  videos: IssueVideo[];
  videoTotal: number;
  federalJobs: FederalJob[];
  federalJobTotal: number;
  federalJobsSource: IssueSource | null;
  availability: { evidence: boolean; money: boolean; bills: boolean; videos: boolean; federalJobs: boolean };
};

type LoadingState = { evidence: boolean; money: boolean; bills: boolean; videos: boolean; federalJobs: boolean };

function LoadingStatus({ label, className = '' }: { label: string; className?: string }) {
  return <p role="status" className={`flex items-center justify-center gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-2)] p-4 text-sm font-bold text-[var(--color-text-2)] ${className}`}>
    <LoaderCircle className="h-5 w-5 animate-spin text-[var(--color-accent)]" aria-hidden="true" />
    <span>{label}</span>
  </p>;
}

const date = (value: string) => new Intl.DateTimeFormat('en-US', {
  year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC',
}).format(new Date(value));
const number = (value: number) => new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 }).format(value);
const compactNumber = (value: number) => new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 }).format(value);
const phaseLabel = { past: 'Resolved', current: 'In progress', upcoming: 'Upcoming', enacted: 'Enacted' } as const;

function videoThumbnail(video: IssueVideo) {
  const poster = video.delivery?.poster_url;
  if (poster) return poster.startsWith('/') ? `${getApiBaseUrl()}${poster}` : poster;
  if (video.delivery?.provider === 'youtube' && video.delivery.provider_video_id) return `https://i.ytimg.com/vi/${video.delivery.provider_video_id}/hqdefault.jpg`;
  return null;
}

function facebookPreviewUrl(video: IssueVideo) {
  if (video.delivery?.provider !== 'facebook' || !video.delivery.canonical_url) return null;
  try {
    const source = new URL(video.delivery.canonical_url);
    if (source.protocol !== 'https:' || !['facebook.com', 'www.facebook.com', 'm.facebook.com', 'web.facebook.com'].includes(source.hostname.toLowerCase())) return null;
    return `https://www.facebook.com/plugins/video.php?href=${encodeURIComponent(source.toString())}&show_text=false&autoplay=0&muted=1`;
  } catch {
    return null;
  }
}

function IssueVideoPreview({ video, eager = false }: { video: IssueVideo; eager?: boolean }) {
  const thumbnail = videoThumbnail(video);
  const [failedThumbnail, setFailedThumbnail] = useState<string | null>(null);
  if (thumbnail && thumbnail !== failedThumbnail) {
    return <img src={thumbnail} alt="" className="aspect-video w-full bg-[var(--color-surface-2)] object-cover" loading={eager ? 'eager' : 'lazy'} fetchPriority={eager ? 'high' : 'auto'} onError={() => setFailedThumbnail(thumbnail)} />;
  }
  const facebookPreview = facebookPreviewUrl(video);
  if (facebookPreview) {
    return <span aria-hidden="true" className="relative block aspect-video w-full overflow-hidden bg-slate-950">
      <iframe
        src={facebookPreview}
        title=""
        tabIndex={-1}
        loading="lazy"
        referrerPolicy="strict-origin-when-cross-origin"
        allow="autoplay; encrypted-media; picture-in-picture"
        className="pointer-events-none absolute inset-0 h-full w-full border-0"
      />
    </span>;
  }
  return <span aria-hidden="true" className="grid aspect-video w-full place-items-center bg-[var(--color-surface-2)] text-[var(--color-text-3)]"><Play className="h-10 w-10" /></span>;
}

function valueLabel(series: EvidenceSeries, value: number) {
  return series.unit.toLowerCase().includes('percent') ? `${number(value)}%` : `${number(value)} ${series.unit}`;
}

function evidenceExplanation(series: EvidenceSeries, issueTitle: string) {
  if (series.key.startsWith('census-net-international-migration')) {
    return 'People added to the U.S. population through international migration, minus people who left, during each annual estimate period. This is not a count of border encounters.';
  }
  if (series.unit.toLowerCase().includes('percent') && series.title.toLowerCase().includes('government priority')) {
    return `Share of U.S. adults who named ${issueTitle.toLowerCase()} as a 2026 government priority in the cited survey.`;
  }
  return `The latest sourced measure connected to ${issueTitle.toLowerCase()}.`;
}

function SourceLink({ source, checkedLabel = 'Source checked' }: { source: IssueSource; checkedLabel?: string }) {
  return <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs leading-5 text-slate-600">
    <a className="inline-flex min-h-8 items-center gap-1 font-bold text-[#164d78] underline decoration-[#164d78]/30 underline-offset-2 hover:decoration-[#164d78]" href={source.url} target="_blank" rel="noreferrer">
      {source.publisher}<ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
    </a>
    <span>{checkedLabel} {date(source.retrieved_at)}</span>
  </div>;
}

function moneyLabel(value: number) {
  return `$${number(value)}B`;
}

function jobDate(value?: string) {
  if (!value) return 'Not listed';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : date(value);
}

function jobSalary(job: FederalJob) {
  const minimum = job.salary_min ? Number(job.salary_min) : Number.NaN;
  const maximum = job.salary_max ? Number(job.salary_max) : Number.NaN;
  const currency = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 });
  if (!Number.isFinite(minimum) && !Number.isFinite(maximum)) return 'See USAJOBS';
  const range = Number.isFinite(minimum) && Number.isFinite(maximum) && minimum !== maximum
    ? `${currency.format(minimum)}–${currency.format(maximum)}`
    : currency.format(Number.isFinite(minimum) ? minimum : maximum);
  return job.salary_frequency ? `${range} · ${job.salary_frequency}` : range;
}

function jobGrade(job: FederalJob) {
  const grade = job.grade_low && job.grade_high && job.grade_low !== job.grade_high
    ? `${job.grade_low}–${job.grade_high}`
    : job.grade_low || job.grade_high;
  return [job.pay_plan, grade].filter(Boolean).join(' ') || 'Not listed';
}

function JobFact({ label, value, important = false }: { label: string; value: string; important?: boolean }) {
  return <div className={`rounded-xl border p-3 ${important ? 'border-sky-200 bg-sky-50' : 'border-slate-200 bg-slate-50'}`}>
    <p className="text-xs font-black uppercase tracking-[.1em] text-slate-500">{label}</p>
    <p className={`mt-1 text-sm font-bold leading-5 ${important ? 'text-[#075b9b]' : 'text-slate-900'}`}>{value}</p>
  </div>;
}

function shortJobSentence(value: string) {
  const clean = value
    .replace(/^[\s•*-]+/, '')
    .replace(/\s+/g, ' ')
    .trim();
  if (!clean) return '';
  const words = clean.split(' ');
  if (words.length > 24) return `${words.slice(0, 24).join(' ')}…`;
  return /[.!?]$/.test(clean) ? clean : `${clean}.`;
}

function jobSentences(value?: string) {
  if (!value) return [];
  return value
    .replace(/\r/g, '\n')
    .split(/\n+|(?<=[.!?])\s+(?=[A-Z0-9])/)
    .map(shortJobSentence)
    .filter((sentence) => sentence.length >= 18)
    .filter((sentence) => !/^(the responsibilities described|the qualifications for this position must be met|please read the following)/i.test(sentence));
}

function jobHighlights(job: FederalJob) {
  const candidates = [
    ...jobSentences(job.job_summary).slice(0, 1),
    ...jobSentences(job.major_duties).slice(0, 3),
    ...(job.key_requirements || []).flatMap((item) => jobSentences(item)).slice(0, 2),
    ...jobSentences(job.qualifications).slice(0, 2),
    ...jobSentences(job.requirements).slice(0, 2),
  ];
  const seen = new Set<string>();
  return candidates.filter((sentence) => {
    const key = sentence.toLowerCase();
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  }).slice(0, 6);
}

type JobDetailBlock = { kind: 'heading' | 'bullet'; text: string };

const JOB_DETAIL_LABEL = /^(GS-\d{1,2}|typical assignments include|salary|duty locations|note|experience|specialized experience|education|conditions of employment|requirements|required documents|how you will be evaluated|how to apply|what to expect next)$/i;
const JOB_DUTY_START = /\s+(?=(?:Analyzing|Completing|Conducting|Detecting|Developing|Ensuring|Evaluating|Exercising|Identifying|Interpreting|Maintaining|Patrolling|Performing|Planning|Preparing|Preventing|Providing|Researching|Reviewing|Serving|Upholding|Using|Writing)\b)/g;

function jobDetailBlocks(text: string): JobDetailBlock[] {
  const prepared = text
    .replace(/\r/g, '\n')
    .replace(/\s+(?=(?:GS-\d{1,2}|Typical assignments include|Salary|Duty Locations|NOTE|Conditions of Employment|Required Documents|How You Will Be Evaluated|How to Apply|What to Expect Next):)/g, '\n')
    .replace(JOB_DUTY_START, '\n');
  const pieces = prepared
    .split(/\n+|(?<=[.!?])\s+(?=[A-Z0-9*$])|(?<=;)\s+(?=[A-Za-z])/)
    .map((piece) => piece.replace(/\s+/g, ' ').trim())
    .filter(Boolean);
  const blocks: JobDetailBlock[] = [];

  for (const piece of pieces) {
    const labeled = piece.match(/^([^.!?]{2,70}):\s*(.*)$/);
    if (labeled && (JOB_DETAIL_LABEL.test(labeled[1].trim()) || labeled[1].trim().split(/\s+/).length <= 7)) {
      blocks.push({ kind: 'heading', text: labeled[1].trim() });
      if (labeled[2].trim()) blocks.push({ kind: 'bullet', text: labeled[2].trim() });
      continue;
    }
    blocks.push({ kind: 'bullet', text: piece });
  }
  return blocks;
}

function JobTextSection({
  title,
  text,
  expanded,
  onToggle,
}: {
  title: string;
  text: string;
  expanded: boolean;
  onToggle: () => void;
}) {
  const blocks = jobDetailBlocks(text);
  return <section className="border-t border-slate-200 first:border-t-0">
    <button
      type="button"
      aria-expanded={expanded}
      className="flex min-h-12 w-full items-center justify-between gap-3 py-3 text-left text-sm font-black text-[#164d78] outline-none focus-visible:ring-4 focus-visible:ring-inset focus-visible:ring-sky-200"
      onClick={onToggle}
    >
      <span>{title}</span>
      {expanded ? <ChevronUp className="h-4 w-4 shrink-0" aria-hidden="true" /> : <ChevronDown className="h-4 w-4 shrink-0" aria-hidden="true" />}
    </button>
    {expanded && <div className="space-y-2 pb-4" aria-label={`${title} official text`}>
      {blocks.map((block, index) => block.kind === 'heading'
        ? <h5 key={`${block.text}-${index}`} className="pt-2 text-sm font-black text-slate-950 first:pt-0">{block.text}</h5>
        : <div key={`${block.text}-${index}`} className="flex items-start gap-2.5 text-sm leading-6 text-slate-700">
          <span className="mt-[.65rem] h-1.5 w-1.5 shrink-0 rounded-full bg-[#245b87]" aria-hidden="true" />
          <p>{block.text}</p>
        </div>)}
    </div>}
  </section>;
}

function FederalJobCard({
  job,
  expanded,
  onToggle,
}: {
  job: FederalJob;
  expanded: boolean;
  onToggle: () => void;
}) {
  const [openSection, setOpenSection] = useState<string | null>(null);
  useEffect(() => {
    if (!expanded) setOpenSection(null);
  }, [expanded]);

  const fullSections = [
    ['Locations', job.locations?.length > 1 ? job.locations.join('\n') : ''],
    ['Key requirements', job.key_requirements?.join('\n')],
    ['Job summary', job.job_summary],
    ['Major duties', job.major_duties],
    ['Qualifications and experience', job.qualifications],
    ['Education', job.education],
    ['Conditions of employment', job.requirements],
    ['Required documents', job.required_documents],
    ['How candidates are evaluated', job.evaluations],
    ['Benefits', job.benefits],
    ['How to apply', job.how_to_apply],
    ['What happens next', job.what_to_expect_next],
    ['Other information', job.other_information],
  ]
    .filter((section): section is [string, string] => Boolean(section[1]));
  const highlights = jobHighlights(job);
  const extraFacts = [
    job.remote ? 'Remote position' : '',
    job.telework_eligible === true ? 'Telework eligible' : job.telework_eligible === false ? 'Not telework eligible' : '',
    job.openings ? `${job.openings} opening${job.openings === '1' ? '' : 's'}` : '',
    job.travel_required ? `Travel: ${job.travel_required}` : '',
    job.security_clearance ? `Clearance: ${job.security_clearance}` : '',
    job.promotion_potential ? `Promotion potential: ${job.promotion_potential}` : '',
    job.drug_test_required === true ? 'Drug test required' : '',
    job.relocation_reimbursed === true ? 'Relocation reimbursed' : '',
  ].filter(Boolean);

  return <article className="w-full rounded-2xl border border-slate-200 bg-white p-5 shadow-[0_12px_32px_rgba(15,23,42,.06)] sm:p-6">
    <p className="text-xs font-bold uppercase tracking-wider text-[#245b87]">{job.organization_name || job.department_name}</p>
    <h3 className="mt-2 text-xl font-black leading-7 text-slate-950">{job.position_title}</h3>
    <p className="mt-2 text-sm leading-6 text-slate-600">{job.location || 'Location listed on USAJOBS'}</p>

    <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
      <JobFact label="Pay" value={jobSalary(job)} important />
      <JobFact label="Apply by" value={jobDate(job.end_date)} important />
      <div className="hidden sm:contents">
        <JobFact label="Work schedule" value={job.schedule_type || 'Not listed'} />
        <JobFact label="Appointment" value={job.appointment_type || 'Not listed'} />
        <JobFact label="Who may apply" value={job.who_may_apply || job.hiring_paths?.join(', ') || 'Open to the public'} />
        <JobFact label="Pay plan / grade" value={jobGrade(job)} />
      </div>
    </div>

    {extraFacts.length > 0 && <div className="mt-3 hidden flex-wrap gap-2 sm:flex">{extraFacts.map((fact) => <span key={fact} className="rounded-full border border-slate-200 bg-white px-3 py-1.5 text-xs font-bold text-slate-700">{fact}</span>)}</div>}

    <button
      type="button"
      aria-expanded={expanded}
      className="mt-4 flex min-h-12 w-full items-center justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50 px-4 py-3.5 text-left text-sm font-black text-[#164d78] outline-none hover:bg-slate-100 focus-visible:ring-4 focus-visible:ring-sky-200"
      onClick={onToggle}
    >
      <span>{expanded ? 'Hide job details' : 'View full job details'}</span>
      {expanded ? <ChevronUp className="h-5 w-5 shrink-0" aria-hidden="true" /> : <ChevronDown className="h-5 w-5 shrink-0" aria-hidden="true" />}
    </button>

    {expanded && <div className="mt-2 rounded-xl border border-slate-200 bg-white px-4 py-4">
      <div className="grid gap-2 sm:hidden">
        <JobFact label="Work schedule" value={job.schedule_type || 'Not listed'} />
        <JobFact label="Appointment" value={job.appointment_type || 'Not listed'} />
        <JobFact label="Who may apply" value={job.who_may_apply || job.hiring_paths?.join(', ') || 'Open to the public'} />
        <JobFact label="Pay plan / grade" value={jobGrade(job)} />
        {extraFacts.length > 0 && <div className="mt-1 flex flex-wrap gap-2">{extraFacts.map((fact) => <span key={fact} className="rounded-full border border-slate-200 bg-white px-3 py-1.5 text-xs font-bold text-slate-700">{fact}</span>)}</div>}
      </div>
      {highlights.length > 0 && <section className="rounded-xl border border-sky-100 bg-sky-50 p-4">
        <h4 className="text-sm font-black text-slate-950">Quick plain-language highlights</h4>
        <ul className="mt-2 space-y-2 pl-5 text-sm leading-5 text-slate-700">
          {highlights.map((highlight) => <li key={highlight} className="list-disc">{highlight}</li>)}
        </ul>
        <p className="mt-3 text-xs font-semibold text-slate-500">Condensed from the official announcement. Open a section below for the complete wording.</p>
      </section>}

      <div className="mt-4 grid gap-2 text-sm sm:grid-cols-2">
        {job.announcement_number && <p><span className="font-black text-slate-950">Announcement:</span> <span className="text-slate-700">{job.announcement_number}</span></p>}
        {job.job_series?.length > 0 && <p><span className="font-black text-slate-950">Job series:</span> <span className="text-slate-700">{job.job_series.join(', ')}</span></p>}
        {job.service_type && <p><span className="font-black text-slate-950">Federal service:</span> <span className="text-slate-700">{job.service_type}</span></p>}
        {job.position_status && <p><span className="font-black text-slate-950">Hiring status:</span> <span className="text-slate-700">{job.position_status}</span></p>}
        {job.supervisory !== null && job.supervisory !== undefined && <p><span className="font-black text-slate-950">Supervisory:</span> <span className="text-slate-700">{job.supervisory ? 'Yes' : 'No'}</span></p>}
        {job.drug_test_required !== null && job.drug_test_required !== undefined && <p><span className="font-black text-slate-950">Drug test:</span> <span className="text-slate-700">{job.drug_test_required ? 'Required' : 'Not required'}</span></p>}
        {job.relocation_reimbursed !== null && job.relocation_reimbursed !== undefined && <p><span className="font-black text-slate-950">Relocation expenses:</span> <span className="text-slate-700">{job.relocation_reimbursed ? 'May be reimbursed' : 'Not reimbursed'}</span></p>}
      </div>

      <div className="mt-4 border-y border-slate-200" aria-label="Official job detail sections">
        {fullSections.length > 0 ? fullSections.map(([title, text]) => <JobTextSection
          key={title}
          title={title}
          text={text}
          expanded={openSection === title}
          onToggle={() => setOpenSection((current) => current === title ? null : title)}
        />) : <p className="py-4 text-sm leading-6 text-slate-600">Additional official details are available on USAJOBS.</p>}
      </div>

      {job.benefits_url && <a className="mt-4 inline-flex min-h-10 items-center text-sm font-bold text-[#164d78] underline" href={job.benefits_url} target="_blank" rel="noreferrer">Official federal benefits information <ExternalLink className="ml-1 h-4 w-4" /></a>}
    </div>}

    <div className="mt-4 flex flex-wrap gap-3">
      <a className="inline-flex min-h-11 items-center rounded-lg bg-[#245b87] px-4 text-sm font-black text-white hover:bg-[#164d78]" href={job.url} target="_blank" rel="noreferrer">View official listing <ExternalLink className="ml-1 h-4 w-4" /></a>
      {job.apply_url && job.apply_url !== job.url && <a className="inline-flex min-h-11 items-center rounded-lg border border-[#245b87] bg-white px-4 text-sm font-black text-[#164d78] hover:bg-sky-50" href={job.apply_url} target="_blank" rel="noreferrer">Apply on USAJOBS <ExternalLink className="ml-1 h-4 w-4" /></a>}
    </div>
  </article>;
}

function EvidenceVisual({ series, moneySeries }: { series: EvidenceSeries; moneySeries: EvidenceSeries | null }) {
  const observations = series.observations.slice(-6);
  const money = moneySeries?.observations.slice(-6) || [];
  if (!observations.length) return <div className="rounded-2xl border border-slate-200 bg-slate-50 p-5 text-sm text-slate-600">No observations are available yet.</div>;

  const max = Math.max(...observations.map((item) => item.value)) || 1;
  const latest = observations.at(-1)!;
  const previous = observations.length > 1 ? observations.at(-2)! : null;
  const change = previous?.value ? Math.round(((latest.value - previous.value) / previous.value) * 100) : null;
  const moneyMin = money.length ? Math.min(...money.map((item) => item.value)) : 0;
  const moneyRange = money.length ? Math.max(...money.map((item) => item.value)) - moneyMin || 1 : 1;
  const moneyPoints = money.map((item, index) => ({
    ...item,
    x: 52 + (index * (516 / Math.max(1, money.length - 1))),
    y: 82 - (((item.value - moneyMin) / moneyRange) * 46),
  }));
  const accessibleStats = observations.map((item) => `${new Date(item.date).getUTCFullYear()}: ${valueLabel(series, item.value)}`).join(', ');
  const accessibleMoney = moneySeries && money.length
    ? ` ${moneySeries.title}, ${money.map((item) => `${new Date(item.date).getUTCFullYear()}: ${moneyLabel(item.value)}`).join(', ')}.`
    : '';

  return <div className="min-w-0 rounded-[1.4rem] border border-[var(--color-border)] bg-[var(--color-surface)] p-4 shadow-[0_18px_55px_rgba(0,0,0,.22)] ring-1 ring-[var(--color-border)] sm:p-5" role="img" aria-label={`${series.title}, ${accessibleStats}.${accessibleMoney}`}>
    <div className="mb-5 flex flex-wrap items-center justify-between gap-2">
      <div className="min-w-0 max-w-full flex-1 flex-wrap items-center gap-3 sm:flex"><p className="mb-2 text-sm font-bold text-slate-700 sm:mb-0">Statistics + federal dollars</p><span className="flex min-w-0 max-w-full items-start gap-1.5 text-xs font-bold text-slate-500"><span className="mt-0.5 h-2.5 w-2.5 shrink-0 rounded-sm bg-[#0A84FF]" /><span className="min-w-0 break-words">{series.title}</span></span>{moneySeries && <span className="mt-2 flex min-w-0 max-w-full items-start gap-1.5 text-xs font-bold text-slate-500 sm:mt-0"><span className="relative mt-1 h-[3px] w-6 shrink-0 rounded-full bg-[#30D158]"><span className="absolute left-2 top-1/2 h-2.5 w-2.5 -translate-y-1/2 rounded-full border-2 border-white bg-[#30D158] shadow-sm" /></span><span className="min-w-0 break-words">{moneySeries.title}</span></span>}</div>
      {change !== null && previous && <p className={`rounded-full px-3 py-1 text-xs font-black ${change < 0 ? 'bg-[#d9fbe8] text-[#08783e]' : 'bg-sky-100 text-sky-900'}`}>{Math.abs(change)}% {change < 0 ? 'lower' : 'higher'} than {new Date(previous.date).getUTCFullYear()}</p>}
    </div>
    <div className="min-w-0 space-y-3">
      {moneySeries && money.length > 0 && <section aria-label={`${moneySeries.title} trend`} className="min-w-0 rounded-2xl border border-emerald-400/30 bg-[var(--color-surface-2)] px-3 pb-2 pt-3">
        <div className="flex min-w-0 flex-wrap items-center justify-between gap-2 px-1"><p className="min-w-0 break-words text-xs font-black uppercase tracking-[.12em] text-emerald-800">{moneySeries.title}</p><p className="shrink-0 text-[11px] font-bold text-emerald-700">$ billions</p></div>
        {money.length > 1 ? <svg aria-hidden="true" className="mt-1 block h-[98px] w-full min-w-0 overflow-visible" viewBox="0 0 620 98" preserveAspectRatio="none">
          <polyline fill="none" stroke="#30D158" strokeLinecap="round" strokeLinejoin="round" strokeWidth="5" points={moneyPoints.map((point) => `${point.x},${point.y}`).join(' ')} />
          {moneyPoints.map((point) => <g key={point.date}><circle cx={point.x} cy={point.y} r="7" fill="#30D158" stroke="white" strokeWidth="3" /><text x={point.x} y={Math.max(15, point.y - 13)} textAnchor="middle" fill="#08783e" fontSize="12" fontWeight="800">{moneyLabel(point.value)}</text><text x={point.x} y="96" textAnchor="middle" fill="#47705b" fontSize="11" fontWeight="700">{new Date(point.date).getUTCFullYear()}</text></g>)}
        </svg> : <p className="px-1 py-5 text-3xl font-black text-emerald-800">{moneyLabel(money[0].value)}</p>}
      </section>}
      <section aria-label={`${series.title} statistics`} className="min-w-0 rounded-2xl border border-sky-400/30 bg-[var(--color-surface-2)] px-3 pb-1 pt-3">
        <div className="flex min-w-0 flex-wrap items-center justify-between gap-2 px-1"><p className="min-w-0 break-words text-xs font-black uppercase tracking-[.12em] text-[#075b9b]">{series.title}</p><p className="shrink-0 text-[11px] font-bold text-[#075b9b]">{series.unit}</p></div>
        {observations.length > 1 ? <div className="mt-2 grid min-w-0 items-end gap-1 border-b border-slate-300 pt-3 sm:gap-3 sm:px-2" style={{ gridTemplateColumns: `repeat(${observations.length}, minmax(0, 1fr))` }}>
          {observations.map((item) => <div key={item.date} className="flex min-w-0 flex-col items-center justify-end"><span className="mb-2 whitespace-nowrap text-[10px] font-black text-[#0b2745] sm:hidden">{compactNumber(item.value)}</span><span className="mb-2 hidden whitespace-nowrap text-xs font-black text-[#0b2745] sm:inline">{number(item.value)}</span><div className="w-full max-w-12 rounded-t-lg bg-gradient-to-t from-[#006EDC] to-[#2c9cff] shadow-[0_10px_24px_rgba(10,132,255,.2)] sm:max-w-16 sm:rounded-t-xl" style={{ height: `${Math.max(18, (item.value / max) * 130)}px` }} /><span className="py-2 text-[10px] font-black text-slate-600 sm:text-xs">{new Date(item.date).getUTCFullYear()}</span></div>)}
        </div> : <div className="px-1 py-4"><p className="text-4xl font-black tracking-[-.04em] text-[var(--color-text-1)]">{valueLabel(series, observations[0].value)}</p>{series.unit.toLowerCase().includes('percent') && <><div className="mt-4 h-5 overflow-hidden rounded-full bg-slate-200"><div className="h-full rounded-full bg-[#0A84FF]" style={{ width: `${Math.max(0, Math.min(100, observations[0].value))}%` }} /></div><div className="mt-1 flex justify-between text-[11px] font-semibold text-slate-500"><span>0%</span><span>50%</span><span>100%</span></div></>}</div>}
      </section>
    </div>
    {moneySeries?.context_note && <p className="mt-3 break-words text-xs leading-5 text-slate-500">{moneySeries.context_note}</p>}
  </div>;
}

function GuidanceStep({ number: stepNumber, label, text, icon: Icon }: { number: number; label: string; text: string; icon: typeof Play }) {
  return <div className="flex gap-3 rounded-2xl border border-white/80 bg-white/72 p-3 shadow-[0_12px_30px_rgba(15,23,42,.06)] ring-1 ring-slate-200/70 backdrop-blur-xl">
    <span className="relative grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-[#e8f3ff] text-[#0071e3]"><Icon className="h-4.5 w-4.5" aria-hidden="true" /><span className="absolute -right-1.5 -top-1.5 grid h-5 w-5 place-items-center rounded-full bg-[#0071e3] text-[10px] font-black text-white">{stepNumber}</span></span>
    <div><p className="font-black text-slate-950">{label}</p><p className="mt-0.5 text-xs leading-5 text-slate-600">{text}</p></div>
  </div>;
}

function ActionCard({ icon: Icon, title, text, to, accent = false }: { icon: typeof Users; title: string; text: string; to: string; accent?: boolean }) {
  return <Link to={to} className={`group flex min-h-52 flex-col rounded-[1.35rem] border border-[var(--color-border)] bg-[var(--color-surface)] p-5 text-[var(--color-text-1)] shadow-[0_18px_45px_rgba(0,0,0,.22)] ring-1 outline-none transition duration-200 hover:-translate-y-1 hover:border-[var(--color-border-hover)] hover:bg-[var(--color-surface-2)] hover:shadow-[0_24px_60px_rgba(0,0,0,.3)] focus-visible:ring-4 focus-visible:ring-[var(--color-ring)] ${accent ? 'ring-[var(--color-accent)]/40' : 'ring-[var(--color-border)]'}`}>
    <span className={`grid h-11 w-11 place-items-center rounded-full shadow-sm ${accent ? 'bg-[var(--color-accent)] text-[#18191A]' : 'bg-[var(--color-surface-2)] text-[var(--color-accent-text)] ring-1 ring-[var(--color-border)]'}`}><Icon className="h-5 w-5" aria-hidden="true" /></span>
    <span className="mt-4 flex flex-1 flex-col">
      <span className="font-black leading-6 md:min-h-12">{title}</span>
      <span className="mt-1 text-sm leading-5 text-[var(--color-text-2)]">{text}</span>
    </span>
    <span className="mt-5 flex min-h-12 items-center justify-between rounded-xl bg-[var(--color-accent)] px-4 text-sm font-black text-[#18191A] shadow-[0_10px_24px_rgba(197,160,40,.2)] transition group-hover:brightness-110">Start <ArrowRight className="h-4 w-4 transition group-hover:translate-x-0.5" aria-hidden="true" /></span>
  </Link>;
}

function BillRepresentativeAction({ bill, issueSlug }: { bill: IssueBill; issueSlug: string }) {
  const navigate = useNavigate();
  const profileZip = useProfileZip();
  const [zip, setZip] = useState(profileZip);
  const [zipError, setZipError] = useState('');
  const billNumber = formatBillNumber(bill.bill_type, bill.bill_number);

  useEffect(() => {
    if (profileZip) setZip((current) => current || profileZip);
  }, [profileZip]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const validZip = normalizeZip(zip);
    if (zip.trim() && !validZip) {
      setZipError('Enter a valid 5-digit ZIP code, or leave it blank to continue.');
      return;
    }
    navigate(buildRepresentativeLookupPath({
      issueSlug,
      billId: bill.bill_id,
      billNumber,
      billTitle: bill.title || '',
    }, validZip));
  };

  return <section aria-label={`Contact representatives about ${billNumber}`} className="mt-4 rounded-xl border border-[#b9d0e2] bg-[#eef6fb] p-4">
    <div className="flex items-start gap-3">
      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-[#245b87] text-white"><Users className="h-4 w-4" aria-hidden="true" /></span>
      <div><p className="font-black text-slate-950">Contact your reps about this bill</p><p className="mt-1 text-xs leading-5 text-slate-600">Enter your ZIP to load your House representative and two senators immediately, or continue without it.</p></div>
    </div>
    <form onSubmit={submit} className="mt-3 flex flex-col gap-2 sm:flex-row">
      <label className="sr-only" htmlFor={`bill-zip-${bill.bill_id}`}>ZIP code for {billNumber}</label>
      <input id={`bill-zip-${bill.bill_id}`} aria-describedby={zipError ? `bill-zip-error-${bill.bill_id}` : undefined} inputMode="numeric" autoComplete="postal-code" maxLength={5} value={zip} onChange={(event) => { setZip(event.target.value.replace(/\D/g, '').slice(0, 5)); setZipError(''); }} placeholder="ZIP code (optional)" className="min-h-11 min-w-0 flex-1 rounded-lg border border-slate-300 bg-white px-3 font-mono text-base tracking-wider text-slate-950 outline-none focus-visible:ring-4 focus-visible:ring-sky-200" />
      <button type="submit" className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-[#245b87] px-4 text-sm font-black text-white outline-none hover:bg-[#164d78] focus-visible:ring-4 focus-visible:ring-sky-200">Contact your reps about this bill <ArrowRight className="h-4 w-4" aria-hidden="true" /></button>
    </form>
    {zipError && <p id={`bill-zip-error-${bill.bill_id}`} role="alert" className="mt-2 text-xs font-bold text-red-700">{zipError}</p>}
  </section>;
}

export default function IssueDetailPage() {
  const { slug = 'housing-rent' } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const { hash } = location;
  const [data, setData] = useState<State | null>(null);
  const [showAllVideos, setShowAllVideos] = useState(false);
  const [showAllBills, setShowAllBills] = useState(false);
  const [visibleJobCount, setVisibleJobCount] = useState(3);
  const [openJobKey, setOpenJobKey] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState<LoadingState>({ evidence: true, money: true, bills: true, videos: true, federalJobs: true });
  const videoTriggerRef = useRef<HTMLButtonElement | null>(null);
  const restoreVideoFocusRef = useRef(false);
  const selectedVideoId = new URLSearchParams(location.search).get('video');
  const loadedSlug = data?.summary.slug;

  useEffect(() => {
    let active = true;
    setData(null);
    setError('');
    setShowAllVideos(false);
    setShowAllBills(false);
    setVisibleJobCount(3);
    setOpenJobKey(null);
    setLoading({ evidence: true, money: true, bills: true, videos: true, federalJobs: true });

    fetchIssueSummary(slug)
      .then((summary) => {
        if (!active) return;
        setData({
          summary,
          evidence: [],
          moneySeries: null,
          bills: [],
          billTotal: 0,
          videos: [],
          videoTotal: 0,
          federalJobs: [],
          federalJobTotal: 0,
          federalJobsSource: null,
          availability: { evidence: true, money: true, bills: true, videos: true, federalJobs: true },
        });

        const finish = (key: keyof LoadingState) => {
          if (active) setLoading((current) => ({ ...current, [key]: false }));
        };
        void fetchIssueEvidence(slug)
          .then((value) => active && setData((current) => current ? { ...current, evidence: value.series } : current))
          .catch(() => active && setData((current) => current ? { ...current, availability: { ...current.availability, evidence: false } } : current))
          .finally(() => finish('evidence'));
        void fetchIssueMoney(slug)
          .then((value) => active && setData((current) => current ? { ...current, moneySeries: value.series } : current))
          .catch(() => active && setData((current) => current ? { ...current, availability: { ...current.availability, money: false } } : current))
          .finally(() => finish('money'));
        void fetchIssueBills(slug)
          .then((value) => active && setData((current) => current ? { ...current, bills: value.bills, billTotal: value.total || value.bills.length } : current))
          .catch(() => active && setData((current) => current ? { ...current, availability: { ...current.availability, bills: false } } : current))
          .finally(() => finish('bills'));
        void fetchIssueVideos(slug)
          .then((value) => active && setData((current) => current ? { ...current, videos: value.videos, videoTotal: value.total } : current))
          .catch(() => active && setData((current) => current ? { ...current, availability: { ...current.availability, videos: false } } : current))
          .finally(() => finish('videos'));
        void fetchIssueFederalJobs(slug)
          .then((value) => active && setData((current) => current ? { ...current, federalJobs: value.jobs, federalJobTotal: value.total, federalJobsSource: value.source } : current))
          .catch(() => active && setData((current) => current ? { ...current, availability: { ...current.availability, federalJobs: false } } : current))
          .finally(() => finish('federalJobs'));
      })
      .catch((reason) => {
        if (active) {
          setLoading({ evidence: false, money: false, bills: false, videos: false, federalJobs: false });
          setError(reason instanceof Error ? reason.message : 'Issue data is unavailable');
        }
      });
    return () => { active = false; };
  }, [slug]);

  useEffect(() => {
    if (!data?.availability.bills || !data.bills.some((bill) => !bill.summary_text?.trim())) return;

    let active = true;
    let timer: number | undefined;
    const refreshSummaries = async (attempt: number) => {
      try {
        const response = await fetchIssueBills(slug);
        if (!active) return;

        const updates = new Map(response.bills.map((bill) => [bill.bill_id, bill]));
        setData((current) => current ? {
          ...current,
          billTotal: response.total || current.billTotal,
          bills: current.bills.map((bill) => {
            const updated = updates.get(bill.bill_id);
            return updated?.summary_text?.trim() ? { ...bill, ...updated } : bill;
          }),
        } : current);

        const stillPreparing = response.bills.some((bill) => !bill.summary_text?.trim());
        if (stillPreparing && attempt < 12) {
          timer = window.setTimeout(() => { void refreshSummaries(attempt + 1); }, 4000);
        }
      } catch {
        if (active && attempt < 12) {
          timer = window.setTimeout(() => { void refreshSummaries(attempt + 1); }, 4000);
        }
      }
    };

    void refreshSummaries(1);
    return () => {
      active = false;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [slug, data?.availability.bills, data?.bills.map((bill) => bill.summary_text?.trim() ? '' : bill.bill_id).join(',')]);

  useEffect(() => {
    if (!loadedSlug) return;
    if (hash) document.getElementById(hash.slice(1))?.scrollIntoView({ block: 'start' });
    else window.scrollTo({ top: 0, left: 0, behavior: 'auto' });
  }, [hash, loadedSlug]);

  useEffect(() => {
    if (selectedVideoId || !restoreVideoFocusRef.current) return;
    restoreVideoFocusRef.current = false;
    videoTriggerRef.current?.focus();
  }, [selectedVideoId]);

  if (error) return <main className="min-h-screen bg-[#edede9] px-6 py-16 text-slate-950"><div className="mx-auto max-w-3xl rounded-2xl border border-slate-200 bg-white p-8"><h1 className="text-3xl font-black">Issue guide</h1><p className="mt-3 text-slate-600">We could not load this issue right now. Please try again. Your other pages are still available.</p></div></main>;
  if (!data) return <main className="modern-theme-page grid min-h-screen place-items-center bg-[var(--color-bg)] p-6"><LoadingStatus label="Loading sourced issue data…" /></main>;

  const leadSeries = ISSUE_TRENDS[slug] || data.evidence.find((series) => series.observations.length > 1) || data.evidence[0];
  const moneySeries = data.moneySeries;
  const issueName = data.summary.title;
  const issueLower = issueName.toLowerCase();
  const selectedVideo = data.videos.find((video) => video.video_id === selectedVideoId) || null;
  const openVideo = (video: IssueVideo) => {
    const params = new URLSearchParams(location.search); params.set('video', video.video_id);
    navigate({ pathname: location.pathname, search: params.toString(), hash: location.hash });
  };
  const closeVideo = () => {
    restoreVideoFocusRef.current = true;
    const params = new URLSearchParams(location.search); params.delete('video');
    navigate({ pathname: location.pathname, search: params.toString(), hash: location.hash }, { replace: true });
  };
  const updateVideo = (next: IssueVideo) => setData((current) => current ? { ...current, videos: current.videos.map((item) => item.video_id === next.video_id ? next : item) } : current);

  return <main id="main-content" className="modern-theme-page issue-detail-page min-h-screen w-full min-w-0 max-w-full overflow-x-hidden bg-[var(--color-bg)] pb-40 text-[var(--color-text-1)] md:pb-28">
    <header className="w-full min-w-0 max-w-full overflow-x-hidden border-b border-white/10 bg-[radial-gradient(circle_at_80%_0%,#17395f_0,#0b1727_36%,#070b12_100%)] px-5 py-7 text-white shadow-[0_18px_55px_rgba(2,8,23,.2)] md:py-11">
      <div className="mx-auto w-full min-w-0 max-w-4xl">
        <Link to="/agenda" className="inline-flex min-h-11 items-center gap-1 text-sm font-bold text-[#8ec5ff] transition hover:text-white"><ArrowLeft className="h-4 w-4" />Agenda</Link>
        <p className="mt-1 text-xs font-bold uppercase tracking-[.18em] text-[#8ec5ff]">Issue guide</p>
        <h1 className="mt-1 min-w-0 break-words text-3xl font-black tracking-[-.045em] sm:text-4xl md:text-5xl">{issueName}</h1>
        <p className="mt-3 max-w-2xl text-base leading-7 text-slate-300">{data.summary.summary || `Facts, perspectives, legislation, and ways to act on ${issueLower}.`}</p>
      </div>
    </header>

    <div className="mx-auto w-full min-w-0 max-w-4xl space-y-14 overflow-x-hidden px-4 py-7 sm:px-6 md:py-11">
      <section id="evidence" aria-labelledby="facts-heading" className="scroll-mt-24 rounded-[1.75rem] border border-white/90 bg-white/80 p-5 shadow-[0_20px_65px_rgba(15,23,42,.08)] ring-1 ring-slate-200/70 backdrop-blur-2xl sm:p-7">
        <div className="flex min-w-0 items-start gap-3"><span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-[#e8f3ff] text-[#0071e3]"><TrendingUp className="h-5 w-5" aria-hidden="true" /></span><div className="min-w-0"><p className="text-xs font-black uppercase tracking-[.16em] text-[#006edc]">Step 1 · Understand the data</p><h2 id="facts-heading" className="mt-1 break-words text-2xl font-black tracking-[-.025em]">{issueName} facts &amp; trends</h2><p className="mt-2 text-sm leading-6 text-slate-600">Start with the numbers and the money. Every published measure includes its date and original source.</p></div></div>
        {loading.evidence && <LoadingStatus label="Loading sourced trends…" className="mt-6" />}
        {!loading.evidence && !data.availability.evidence && <p className="mt-6 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">Sourced data is temporarily unavailable. You can still watch videos, review legislation, and act below.</p>}
        {!loading.evidence && data.availability.evidence && !leadSeries && <p className="mt-6 rounded-2xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-600">No sourced measures are connected yet. Continue below for reviewed videos, official bills, and actions.</p>}
        {leadSeries && <article className="mt-6"><h3 className="text-xl font-black text-slate-950">{leadSeries.title}</h3><p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">{evidenceExplanation(leadSeries, issueName)}</p>{loading.money && <LoadingStatus label="Loading federal-dollar context…" className="mt-4" />}{!loading.money && !data.availability.money && <p className="mt-4 rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-950">Federal-dollar context is temporarily unavailable.</p>}<div className="mt-4"><EvidenceVisual series={leadSeries} moneySeries={moneySeries} /></div><div className="mt-3 space-y-1"><SourceLink source={leadSeries.source} />{moneySeries && <SourceLink source={moneySeries.source} />}</div></article>}
      </section>

      <section id="watch" aria-labelledby="watch-heading" className="scroll-mt-24">
        <div className="flex items-start gap-3"><span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-[#e8f3ff] text-[#0071e3]"><Play className="h-5 w-5" aria-hidden="true" /></span><div><p className="text-xs font-black uppercase tracking-[.16em] text-[#006edc]">Step 2 · Learn and discuss</p><h2 id="watch-heading" className="mt-1 text-2xl font-black tracking-[-.025em]">Watch and discuss {issueLower}</h2><p className="mt-2 text-sm leading-6 text-slate-600">Use each video to understand a perspective, examine its claims, and join the conversation attached to that video.</p></div></div>
        <div aria-label="How to use these videos" className="mt-5 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          <GuidanceStep number={1} icon={Play} label="Watch" text="Hear the argument and note its sources." />
          <GuidanceStep number={2} icon={Search} label="Think" text="Ask what is supported, missing, or disputed." />
          <GuidanceStep number={3} icon={MessageCircle} label="Comment" text="Ask questions and respond on the video page." />
          <GuidanceStep number={4} icon={Users} label="Act" text="Contact officials or follow a bill." />
        </div>
        {loading.videos ? <LoadingStatus label="Loading reviewed videos…" className="mt-5" />
          : !data.availability.videos ? <p className="mt-5 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">Videos are temporarily unavailable. You can still review legislation and take action below.</p>
          : data.videos.length === 0 ? <p className="mt-5 rounded-2xl border border-slate-200 bg-white p-4 text-sm text-slate-600">No reviewed videos are connected to {issueLower} yet. Continue below for official bills and actions.</p>
            : <><div className="mt-5 grid gap-4 md:grid-cols-3">{data.videos.slice(0, showAllVideos ? data.videos.length : 6).map((video, index) => <button type="button" key={video.video_id} className="group flex min-h-full flex-col overflow-hidden rounded-[1.35rem] border border-white/90 bg-white/80 text-left shadow-[0_16px_42px_rgba(15,23,42,.09)] ring-1 ring-slate-200/70 outline-none transition duration-200 hover:-translate-y-1 hover:shadow-[0_22px_54px_rgba(15,23,42,.14)] focus-visible:ring-4 focus-visible:ring-sky-200" onClick={(event) => { videoTriggerRef.current = event.currentTarget; openVideo(video); }} aria-label={`Watch and discuss: ${video.caption}`}>
              <span className="block p-4 pb-3 md:h-[12rem] md:overflow-hidden"><span className="block text-[11px] font-black uppercase tracking-[.14em] text-[var(--color-accent-text)]">{video.content_origin === 'community' ? 'Shared by a community member' : 'Reviewed source'}</span><span className="mt-2 line-clamp-3 text-base font-black leading-6 text-[var(--color-text-1)]">{video.caption}</span><span className="mt-2 line-clamp-1 text-sm text-[var(--color-text-2)]">{video.creator_label}</span><span className="mt-1 block text-xs text-[var(--color-text-3)]">Posted {video.published_at ? date(video.published_at) : 'Date unavailable'}</span></span>
              <IssueVideoPreview video={video} eager={index < 3} />
              <span className="mt-auto block p-4"><span className="flex min-h-11 items-center justify-between rounded-xl bg-[#0878e8] px-4 text-sm font-black text-white shadow-[0_9px_22px_rgba(10,132,255,.25)] transition group-hover:bg-[#006edc]">Watch and comment <ArrowRight className="h-4 w-4" /></span></span>
            </button>)}</div>
            {data.videos.length > 6 && <button type="button" aria-expanded={showAllVideos} className="mt-5 flex w-full items-center justify-center gap-2 rounded-2xl border border-white/80 bg-white/[.82] px-4 py-3.5 font-black text-[#006edc] shadow-[0_12px_34px_rgba(15,23,42,.07)] ring-1 ring-slate-200/80 outline-none transition hover:bg-white hover:shadow-[0_16px_40px_rgba(15,23,42,.11)] focus-visible:ring-4 focus-visible:ring-sky-200" onClick={() => setShowAllVideos((current) => !current)}>{showAllVideos ? <><ChevronUp className="h-5 w-5" />Show fewer videos</> : <><ChevronDown className="h-5 w-5" />Show {data.videos.length - 6} more videos</>}</button>}
            {data.videoTotal > data.videos.length && <div className="mt-3 flex flex-wrap items-center justify-between gap-3"><p className="text-sm text-slate-600">Showing {data.videos.length} recent videos from {data.videoTotal} connected to {issueLower}.</p>{data.videos[0] && <Link className="font-bold text-[#164d78] underline" to={`/videos/${data.videos[0].video_id}?issue=${encodeURIComponent(slug)}&play=1`}>View all {issueLower} videos</Link>}</div>}</>}
      </section>

      <section id="federal-jobs" className="scroll-mt-24">
        <div className="flex flex-wrap items-center justify-between gap-3"><div className="flex items-center gap-3"><Users className="text-[#245b87]" /><h2 className="text-2xl font-black">{slug === 'jobs-unemployment' ? 'Federal jobs now open' : `Federal jobs related to ${issueName}`}</h2></div><Link className="font-bold text-[#164d78] underline underline-offset-4" to={slug === 'jobs-unemployment' ? '/jobs' : `/jobs?topic=${encodeURIComponent(slug)}`}>Browse and sort all jobs</Link></div>
        {loading.federalJobs && <LoadingStatus label="Loading current federal jobs…" className="mt-5" />}
        {!loading.federalJobs && !data.availability.federalJobs && <p className="mt-5 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">USAJOBS is temporarily unavailable.</p>}
        {!loading.federalJobs && data.availability.federalJobs && data.federalJobs.length === 0 && <p className="mt-5 rounded-2xl border border-slate-200 bg-white p-4 text-sm text-slate-600">No matching public federal jobs are open right now.</p>}
        {!loading.federalJobs && data.availability.federalJobs && data.federalJobs.length > 0 && <>
          <p className="mt-2 text-sm text-slate-600">{slug === 'jobs-unemployment'
            ? `${data.federalJobTotal.toLocaleString()} current USAJOBS listings. Showing ${Math.min(visibleJobCount, data.federalJobs.length)} of ${data.federalJobs.length} loaded official listings.`
            : `${data.federalJobs.length} current public USAJOBS listings automatically matched to this feed topic by job title and agency. Showing ${Math.min(visibleJobCount, data.federalJobs.length)} at a time.`}</p>
          <details className="group mt-3 max-w-3xl rounded-xl border border-slate-200 bg-white/80 shadow-sm">
            <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 rounded-xl px-4 py-3 text-sm font-black text-[#164d78] outline-none marker:hidden hover:bg-slate-50 focus-visible:ring-4 focus-visible:ring-sky-200">
              <span>How to read these listings</span>
              <ChevronDown className="h-4 w-4 shrink-0 transition-transform group-open:rotate-180" aria-hidden="true" />
            </summary>
            <p className="border-t border-slate-200 px-4 py-3 text-sm leading-6 text-slate-700">These roles show how federal agencies turn {issueLower} policy into day-to-day public service. Depending on the agency, the work may include research, program administration, inspections, compliance, grants, or direct services. A match means the job title or hiring agency is relevant; it does not mean every duty is solely about this topic. Review the official qualifications, location, pay, security requirements, and closing date on USAJOBS before applying.</p>
          </details>
          <div className="mt-5 space-y-4" aria-label="Open federal job listings">{data.federalJobs.slice(0, visibleJobCount).map((job, index) => {
            const jobKey = `${job.url || job.position_title}-${index}`;
            return <FederalJobCard
              key={jobKey}
              job={job}
              expanded={openJobKey === jobKey}
              onToggle={() => setOpenJobKey((current) => current === jobKey ? null : jobKey)}
            />;
          })}</div>
          {visibleJobCount < data.federalJobs.length && <button
            type="button"
            className="mt-4 flex w-full items-center justify-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-3 font-bold text-[#164d78] outline-none hover:bg-slate-50 focus-visible:ring-4 focus-visible:ring-sky-200"
            onClick={() => setVisibleJobCount((current) => Math.min(current + 3, data.federalJobs.length))}
          >
            <ChevronDown className="h-5 w-5" aria-hidden="true" />
            Show {Math.min(3, data.federalJobs.length - visibleJobCount)} more {data.federalJobs.length - visibleJobCount === 1 ? 'job' : 'jobs'}
            <span className="text-sm font-semibold text-slate-500">({data.federalJobs.length - visibleJobCount} remaining)</span>
          </button>}
          {data.federalJobsSource && <div className="mt-3"><SourceLink source={data.federalJobsSource} /></div>}
        </>}
      </section>

      <section id="legislation" aria-labelledby="legislation-heading" className="scroll-mt-24">
        <div className="flex items-start gap-3"><span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-[#e8f3ff] text-[#0071e3]"><Landmark className="h-5 w-5" aria-hidden="true" /></span><div><p className="text-xs font-black uppercase tracking-[.16em] text-[#006edc]">Step 3 · Follow the decisions</p><h2 id="legislation-heading" className="mt-1 text-2xl font-black tracking-[-.025em]">{issueName} legislation</h2><p className="mt-2 text-sm leading-6 text-slate-600">See what each bill addresses, where it stands, and its latest official action before deciding what you think.</p></div></div>
        {loading.bills && <LoadingStatus label="Loading current legislation…" className="mt-5" />}
        {!loading.bills && !data.availability.bills && <p className="mt-5 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">Legislation is temporarily unavailable. You can still contact representatives or prepare to vote below.</p>}
        {!loading.bills && data.availability.bills && data.bills.length === 0 && <p className="mt-5 rounded-2xl border border-slate-200 bg-white p-4 text-sm text-slate-600">No official bills are connected yet. You can still contact representatives or prepare to vote below.</p>}
        <div className="mt-5 space-y-4">{data.bills.slice(0, showAllBills ? data.bills.length : 3).map((bill) => <article key={bill.bill_id} className="rounded-[1.4rem] border border-white/90 bg-white/82 p-5 shadow-[0_16px_45px_rgba(15,23,42,.08)] ring-1 ring-slate-200/70 backdrop-blur-xl sm:p-6">
          <div className="flex flex-col justify-between gap-3 sm:flex-row"><div><p className="text-xs font-black uppercase tracking-[.12em] text-[#245b87]">{bill.bill_type.toUpperCase()} {bill.bill_number} · {bill.congress}th Congress</p><h3 className="mt-2 text-xl font-black text-slate-950">{bill.title || bill.bill_id}</h3></div><span className="h-fit w-fit shrink-0 rounded-full bg-[#e8f0f7] px-3 py-1 text-xs font-black text-[#164d78]">{phaseLabel[bill.phase]}</span></div>
          <div className="mt-4 rounded-xl border border-sky-100 bg-[#f3f8fc] p-4">
            {bill.summary_text?.trim() ? <>
              <BillSummaryPoints
                summary={bill.summary_text}
                title={bill.title || ''}
                subjects={bill.subjects_json || []}
                label="What this bill would do"
                containerStyle={{ margin: 0, padding: 0, borderLeft: 0, borderRadius: 0, background: 'transparent' }}
                labelStyle={{ color: 'var(--color-accent-text)', letterSpacing: '.12em' }}
                listStyle={{ marginTop: 8, gap: 7, paddingLeft: 20 }}
                itemStyle={{ color: 'var(--color-text-2)', fontSize: 14, lineHeight: 1.5 }}
                collapsedCount={2}
              />
              <p className="mt-2 text-[11px] font-bold text-slate-500">{bill.summary_source === 'crs'
                ? 'Official Congressional Research Service summary'
                : 'Plain-English points generated from official bill text and metadata'}</p>
            </> : <div role="status" className="py-1">
              <p className="text-xs font-black uppercase tracking-[.12em] text-[#245b87]">What this bill would do</p>
              <p className="mt-2 text-sm leading-6 text-slate-600">Preparing a plain-English summary from the official bill text.</p>
              <p className="mt-1 text-[11px] font-bold text-slate-500">This card will update automatically.</p>
            </div>}
          </div>
          <details className="mt-3 rounded-xl border border-slate-200 bg-white px-4 py-3"><summary className="cursor-pointer text-sm font-black text-[#164d78]">Status and official details</summary>{bill.relevance_note && <div className="mt-3"><p className="text-xs font-black uppercase tracking-[.12em] text-slate-500">Why it appears here</p><p className="mt-1 text-sm leading-6 text-slate-700">{bill.relevance_note}</p></div>}{bill.latest_action_text && <div className="mt-3"><p className="text-xs font-black uppercase tracking-[.12em] text-slate-500">Latest official action{bill.latest_action_date ? ` · ${date(bill.latest_action_date)}` : ''}</p><p className="mt-1 text-sm leading-6 text-slate-700">{bill.latest_action_text}</p></div>}</details>
          <BillRepresentativeAction bill={bill} issueSlug={slug} />
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3"><SourceLink source={bill.source} /><Link className="inline-flex min-h-10 items-center gap-1 rounded-lg bg-[#245b87] px-4 text-sm font-black text-white outline-none hover:bg-[#164d78] focus-visible:ring-4 focus-visible:ring-sky-200" to={`/politics/bill/${bill.bill_id}`}>View bill <FileText className="h-4 w-4" /></Link></div>
        </article>)}</div>
        {data.bills.length > 3 && <button type="button" aria-expanded={showAllBills} className="mt-4 flex w-full items-center justify-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-3 font-bold text-[#164d78] outline-none hover:bg-slate-50 focus-visible:ring-4 focus-visible:ring-sky-200" onClick={() => setShowAllBills((current) => !current)}>{showAllBills ? <><ChevronUp className="h-5 w-5" />Show fewer bills</> : <><ChevronDown className="h-5 w-5" />Show {data.bills.length - 3} more bills</>}</button>}
        {data.billTotal > data.bills.length && <p className="mt-3 text-sm text-slate-600">Showing {data.bills.length} recent bills from {data.billTotal} connected through the official Congress.gov policy area. Relevance is not an endorsement.</p>}
      </section>

      <section aria-labelledby="action-heading" className="rounded-[1.75rem] border border-white/90 bg-white/[.62] p-5 shadow-[0_20px_60px_rgba(15,23,42,.07)] ring-1 ring-slate-200/70 backdrop-blur-2xl sm:p-7">
        <p className="text-xs font-black uppercase tracking-[.16em] text-[#006edc]">Step 4 · Choose an action</p><h2 id="action-heading" className="mt-1 text-2xl font-black tracking-[-.025em]">Take action on {issueLower}</h2><p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">Choose one specific task. Each option opens the tool you selected and keeps this issue in context.</p>
        <div className="mt-5 grid gap-3 md:grid-cols-3"><ActionCard icon={Users} title="Contact your representatives" text={`Find your officials and decide how to contact them about ${issueLower}.`} to={`/politics/find-rep?issue=${encodeURIComponent(slug)}`} accent /><ActionCard icon={Landmark} title="Review the legislation" text="Return to the bills above and choose one to examine in detail." to={`/issues/${slug}#legislation`} /><ActionCard icon={Vote} title="Prepare to vote" text="Check your ballot and polling information before the next election." to={`/act?target_type=issue&target_id=${encodeURIComponent(slug)}#act-option-vote`} /></div>
      </section>
    </div>
    {selectedVideo && <IssueVideoDialog video={selectedVideo} videos={data.videos} onSelect={openVideo} returnPath={`${location.pathname}${location.search}${location.hash}`} onClose={closeVideo} onChange={updateVideo} />}
  </main>;
}


