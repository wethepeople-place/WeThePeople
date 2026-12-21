import {
  BadgeCheck,
  Building2,
  CalendarClock,
  ChevronDown,
  ExternalLink,
  MapPin,
  Search,
} from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';

import {
  fetchFederalJobsDirectory,
  fetchIssueAgenda,
  type AgendaTopic,
  type FederalJob,
  type FederalJobsDirectory,
} from '../api/issues';

type SortChoice = 'newest' | 'oldest' | 'closing' | 'salary' | 'title';

const pageFont = { fontFamily: '"Instrument Sans", Inter, sans-serif' };
const headlineFont = { fontFamily: 'Jost, Inter, sans-serif' };
const monoFont = { fontFamily: '"Spline Sans Mono", "JetBrains Mono", monospace' };

const dateFormatter = new Intl.DateTimeFormat('en-US', {
  year: 'numeric',
  month: 'short',
  day: 'numeric',
  timeZone: 'UTC',
});

function timestamp(value?: string) {
  if (!value) return null;
  const result = Date.parse(value);
  return Number.isNaN(result) ? null : result;
}
function date(value?: string) {
  const valueTimestamp = timestamp(value);
  return valueTimestamp === null ? 'Not listed' : dateFormatter.format(new Date(valueTimestamp));
}

function numericSalary(value?: string) {
  if (!value?.trim()) return Number.NaN;
  return Number(value);
}

function salary(job: FederalJob) {
  const minimum = numericSalary(job.salary_min);
  const maximum = numericSalary(job.salary_max);
  if (!Number.isFinite(minimum) && !Number.isFinite(maximum)) return 'Not listed';
  const money = new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    maximumFractionDigits: 0,
  });
  const range = Number.isFinite(minimum) && Number.isFinite(maximum)
    ? `${money.format(minimum)}-${money.format(maximum)}`
    : money.format(Number.isFinite(minimum) ? minimum : maximum);
  return job.salary_frequency ? `${range} / ${job.salary_frequency.replace(/^Per\s+/i, '')}` : range;
}

function payGrade(job: FederalJob) {
  const grade = job.grade_low && job.grade_high && job.grade_low !== job.grade_high
    ? `${job.grade_low}-${job.grade_high}`
    : job.grade_low || job.grade_high;
  return [job.pay_plan, grade].filter(Boolean).join(' ') || 'Federal opening';
}

function bullets(value?: string, limit = 4) {
  if (!value) return [];
  const normalized = value
    .replace(/\r/g, '')
    .replace(/[\u2022\u25cf\u25aa\u25e6]/g, '\n')
    .replace(/\n\s*[-\u2013\u2014]\s*/g, '\n')
    .trim();
  if (!normalized) return [];
  let parts = normalized.split(/\n+/).map((item) => item.trim()).filter(Boolean);
  if (parts.length === 1 && parts[0].length > 180) {
    parts = parts[0].split(/(?<=[.!?])\s+(?=[A-Z0-9])/).map((item) => item.trim()).filter(Boolean);
  }
  return parts.slice(0, limit);
}

function DetailList({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return <div className="min-w-0">
    <h4 className="text-xs font-bold uppercase tracking-[.08em] text-[#8b91a0]">{title}</h4>
    <ul className="mt-2 min-w-0 space-y-2 text-sm leading-5 text-[#c0c6d6]">
      {items.map((item, index) => <li key={`${item}-${index}`} className="flex min-w-0 gap-2">
        <span className="mt-[.45rem] h-1.5 w-1.5 shrink-0 rounded-full bg-[#4fdbc8]" aria-hidden="true" />
        <span className="min-w-0 break-words [overflow-wrap:anywhere]">{item}</span>
      </li>)}
    </ul>
  </div>;
}

function JobCard({ job }: { job: FederalJob }) {
  const appointment = [
    job.schedule_type && `Work schedule: ${job.schedule_type}`,
    job.appointment_type && `Appointment: ${job.appointment_type}`,
    (job.pay_plan || job.grade_low || job.grade_high) && `Pay plan / grade: ${payGrade(job)}`,
    job.telework_eligible === true ? 'Telework eligible' : '',
  ].filter(Boolean) as string[];
  const responsibilities = bullets(job.major_duties || job.job_summary, 4);
  const qualifications = bullets(job.qualifications, 4);
  const education = bullets(job.education, 3);
  const requirements = bullets(job.requirements, 4);
  const requiredDocuments = bullets(job.required_documents, 4);
  const benefits = bullets(job.benefits, 4);
  const howToApply = bullets(job.how_to_apply, 4);
  const officialUrl = job.url || job.apply_url || 'https://www.usajobs.gov/';

  return <article className="min-w-0 overflow-hidden rounded-xl border border-[#414754] bg-[#161c25] p-4 transition-colors duration-150 hover:bg-[#1a2029] sm:p-6">
    <div className="grid gap-5 lg:grid-cols-12 lg:items-start">
      <div className="min-w-0 lg:col-span-7">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-[#414754] bg-[#242a34] px-2.5 py-1 text-xs font-semibold text-[#4fdbc8]">
            <BadgeCheck className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span className="truncate">{job.who_may_apply || payGrade(job)}</span>
          </span>
          <span className="text-xs text-[#8b91a0]" style={monoFont}>Posted {date(job.start_date)}</span>
        </div>

        <h3 className="mt-3 text-xl font-semibold leading-7 text-[#dde2f0]" style={headlineFont}>{job.position_title}</h3>
        <div className="mt-2 flex flex-col gap-1.5 text-sm text-[#c0c6d6] sm:flex-row sm:flex-wrap sm:gap-x-4">
          <span className="inline-flex min-w-0 items-center gap-1.5"><Building2 className="h-4 w-4 shrink-0 text-[#8b91a0]" aria-hidden="true" /><span>{job.organization_name || job.department_name || 'Federal agency'}</span></span>
          <span className="inline-flex min-w-0 items-center gap-1.5"><MapPin className="h-4 w-4 shrink-0 text-[#8b91a0]" aria-hidden="true" /><span>{job.location || 'Location listed on USAJOBS'}</span></span>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 border-t border-[#414754] pt-4 lg:col-span-5 lg:border-l lg:border-t-0 lg:pl-6 lg:pt-0">
        <div>
          <p className="text-xs font-semibold text-[#8b91a0]">Salary</p>
          <p className="mt-1 text-sm font-medium text-[#dde2f0]" style={monoFont}>{salary(job)}</p>
        </div>
        <div className="text-right">
          <p className="text-xs font-semibold text-[#8b91a0]">Apply by</p>
          <p className="mt-1 text-sm font-medium text-[#eac249]" style={monoFont}>{date(job.end_date)}</p>
        </div>
      </div>
    </div>

    <div className="mt-5 grid grid-cols-2 items-start gap-2 sm:flex sm:justify-end">
      <details className="group col-span-2 sm:relative">
        <summary className="flex min-h-11 cursor-pointer list-none items-center justify-center gap-2 rounded-lg border border-[#414754] bg-[#1a2029] px-3 text-sm font-semibold text-[#c0c6d6] outline-none transition hover:bg-[#242a34] hover:text-[#dde2f0] focus-visible:ring-2 focus-visible:ring-[#aac7ff]">
          <ChevronDown className="h-4 w-4 transition-transform group-open:rotate-180" aria-hidden="true" />
          Job details
        </summary>
        <div className="mt-3 min-w-0 w-full overflow-hidden rounded-lg border border-[#414754] bg-[#0e141d] p-4 sm:absolute sm:right-0 sm:z-10 sm:w-[min(680px,calc(100vw-3rem))] sm:shadow-2xl">
          <div className="grid min-w-0 gap-5 sm:grid-cols-2">
            <DetailList title="Appointment & schedule" items={appointment} />
            <DetailList title="Responsibilities" items={responsibilities} />
            <DetailList title="Qualifications" items={qualifications} />
            <DetailList title="Education" items={education} />
            <DetailList title="Requirements" items={requirements} />
            <DetailList title="Required documents" items={requiredDocuments} />
            <DetailList title="Benefits" items={benefits} />
            <DetailList title="How to apply" items={howToApply} />
          </div>
          {appointment.length === 0 && responsibilities.length === 0 && qualifications.length === 0 && education.length === 0 && requirements.length === 0 && requiredDocuments.length === 0 && benefits.length === 0 && howToApply.length === 0 && <p className="text-sm leading-6 text-[#c0c6d6]">Open the official listing for complete qualifications, education requirements, and application instructions.</p>}
        </div>
      </details>

      <a
        aria-label="View on USAJOBS"
        className="col-span-2 inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-[#3e90ff] px-4 text-sm font-semibold text-[#001e43] outline-none transition hover:bg-[#aac7ff] focus-visible:ring-2 focus-visible:ring-[#aac7ff]"
        href={officialUrl}
        target="_blank"
        rel="noreferrer"
      >
        <span className="hidden sm:inline">View on </span>USAJOBS
        <ExternalLink className="h-4 w-4" aria-hidden="true" />
      </a>
    </div>
  </article>;
}

export default function JobsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedTopic = searchParams.get('topic') || '';
  const urlJobQuery = searchParams.get('q') || '';
  const [agenda, setAgenda] = useState<AgendaTopic[]>([]);
  const [directory, setDirectory] = useState<FederalJobsDirectory | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [query, setQuery] = useState(() => urlJobQuery);
  const [sort, setSort] = useState<SortChoice>('newest');
  const [visible, setVisible] = useState(20);

  useEffect(() => {
    setQuery(urlJobQuery);
    setVisible(20);
  }, [urlJobQuery]);

  useEffect(() => {
    document.title = 'Federal Jobs | WeThePeople';
    fetchIssueAgenda().then((value) => setAgenda(value.items)).catch(() => setAgenda([]));
  }, []);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    setVisible(20);
    fetchFederalJobsDirectory(selectedTopic || undefined)
      .then((value) => { if (active) setDirectory(value); })
      .catch(() => { if (active) { setDirectory(null); setError('USAJOBS is temporarily unavailable. Please try again shortly.'); } })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [selectedTopic]);

  const topicLabel = directory?.topic?.title || 'All public jobs';
  const jobs = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const filtered = (directory?.jobs || []).filter((job) => !needle || [
      job.position_title,
      job.organization_name,
      job.department_name,
      job.location,
    ].some((value) => value?.toLowerCase().includes(needle)));
    return [...filtered].sort((left, right) => {
      if (sort === 'title') return left.position_title.localeCompare(right.position_title);
      if (sort === 'salary') return (numericSalary(right.salary_max) || numericSalary(right.salary_min) || 0) - (numericSalary(left.salary_max) || numericSalary(left.salary_min) || 0);
      if (sort === 'closing') return (timestamp(left.end_date) ?? Number.MAX_SAFE_INTEGER) - (timestamp(right.end_date) ?? Number.MAX_SAFE_INTEGER);
      const leftPosted = timestamp(left.start_date);
      const rightPosted = timestamp(right.start_date);
      if (leftPosted === null && rightPosted === null) return 0;
      if (leftPosted === null) return 1;
      if (rightPosted === null) return -1;
      return sort === 'oldest' ? leftPosted - rightPosted : rightPosted - leftPosted;
    });
  }, [directory, query, sort]);

  const loadedCount = directory?.jobs.length || 0;
  const shownCount = Math.min(visible, jobs.length);
  const syncedAt = directory?.source?.retrieved_at ? date(directory.source.retrieved_at) : 'Updated today';

  function changeTopic(topic: string) {
    const next = new URLSearchParams(searchParams);
    if (topic) next.set('topic', topic); else next.delete('topic');
    setSearchParams(next);
  }

  function clearFilters() {
    changeTopic('');
    setQuery('');
    setSort('newest');
    setVisible(20);
  }

  return <main className="modern-theme-page min-h-screen min-w-0 overflow-x-clip bg-[#0e141d] px-4 pb-32 pt-6 text-[#dde2f0] sm:px-6 sm:pt-8 lg:px-8" style={pageFont}>
    <div className="mx-auto flex max-w-[1120px] flex-col gap-5 sm:gap-6">
      <section aria-labelledby="jobs-hero-heading" className="rounded-2xl border border-[#414754] bg-[#161c25] p-5 sm:p-8">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="inline-flex items-center gap-2 rounded-full border border-[#414754] bg-[#242a34] px-3 py-1.5 text-xs font-semibold text-[#4fdbc8]">
            <BadgeCheck className="h-4 w-4" aria-hidden="true" />
            Official Federal Openings &middot; USAJOBS
          </span>
          <span className="inline-flex items-center gap-2 text-xs text-[#c0c6d6]" style={monoFont}>
            <span className="h-2 w-2 rounded-full bg-[#4fdbc8]" aria-hidden="true" />
            Synced {syncedAt}
          </span>
        </div>

        <div className="mt-5 max-w-3xl">
          <h1 id="jobs-hero-heading" className="text-[2rem] font-bold leading-[1.12] tracking-[-.02em] text-[#dde2f0] sm:text-[2.5rem]" style={headlineFont}>Find work that serves the public.</h1>
          <p className="mt-3 max-w-2xl text-sm leading-6 text-[#c0c6d6] sm:text-base">Browse current public USAJOBS listings. Narrow by civic topic, search loaded openings, and sort by posted date or application deadline.</p>
        </div>

        <div className="mt-5 grid grid-cols-2 gap-4 border-t border-[#414754] pt-5 md:grid-cols-4">
          <div><p className="text-xs font-semibold text-[#8b91a0]">Current public listings</p><p className="mt-1 text-sm font-semibold text-[#dde2f0]" style={monoFont}>{directory ? directory.total.toLocaleString() : '-'}</p></div>
          <div><p className="text-xs font-semibold text-[#8b91a0]">Loaded for browsing</p><p className="mt-1 text-sm font-semibold text-[#dde2f0]" style={monoFont}>{directory ? loadedCount.toLocaleString() : '-'}</p></div>
          <div><p className="text-xs font-semibold text-[#8b91a0]">Data source</p><p className="mt-1 text-sm font-semibold text-[#4fdbc8]">Official USAJOBS API</p></div>
          <div><p className="text-xs font-semibold text-[#8b91a0]">Freshness</p><p className="mt-1 text-sm text-[#dde2f0]" style={monoFont}>{syncedAt}</p></div>
        </div>
      </section>

      <section aria-label="Filter and sort listings" className="rounded-xl border border-[#414754] bg-[#1a2029]/95 p-4 shadow-xl backdrop-blur-xl md:sticky md:top-[60px] md:z-20">
        <div className="grid gap-3 md:grid-cols-12 md:items-end">
          <label className="md:col-span-5">
            <span className="text-xs font-semibold text-[#c0c6d6]">Search loaded jobs</span>
            <span className="relative mt-1.5 block">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#8b91a0]" aria-hidden="true" />
              <input aria-label="Search jobs" type="search" value={query} onChange={(event) => { setQuery(event.target.value); setVisible(20); }} placeholder="Title, agency, or location" className="min-h-11 w-full rounded-lg border border-[#414754] bg-[#080e17] py-2 pl-10 pr-3 text-sm text-[#dde2f0] outline-none placeholder:text-[#8b91a0] focus:border-[#aac7ff] focus:ring-1 focus:ring-[#aac7ff]" />
            </span>
          </label>
          <label className="md:col-span-3">
            <span className="text-xs font-semibold text-[#c0c6d6]">Topic</span>
            <select aria-label="Filter jobs by topic" value={selectedTopic} onChange={(event) => changeTopic(event.target.value)} className="mt-1.5 min-h-11 w-full rounded-lg border border-[#414754] bg-[#080e17] px-3 text-sm text-[#dde2f0] outline-none focus:border-[#aac7ff] focus:ring-1 focus:ring-[#aac7ff]"><option value="">All topics</option>{agenda.map((item) => <option key={item.slug} value={item.slug}>{item.title}</option>)}</select>
          </label>
          <label className="md:col-span-3">
            <span className="text-xs font-semibold text-[#c0c6d6]">Sort by</span>
            <select aria-label="Sort jobs" value={sort} onChange={(event) => setSort(event.target.value as SortChoice)} className="mt-1.5 min-h-11 w-full rounded-lg border border-[#414754] bg-[#080e17] px-3 text-sm text-[#dde2f0] outline-none focus:border-[#aac7ff] focus:ring-1 focus:ring-[#aac7ff]"><option value="newest">Newest posted first</option><option value="oldest">Oldest posted first</option><option value="closing">Closing soonest</option><option value="salary">Highest salary first</option><option value="title">Job title A-Z</option></select>
          </label>
          <button type="button" onClick={clearFilters} className="min-h-11 rounded-lg border border-[#414754] bg-[#242a34] px-3 text-sm font-semibold text-[#c0c6d6] outline-none transition hover:bg-[#343944] hover:text-[#dde2f0] focus-visible:ring-2 focus-visible:ring-[#aac7ff] md:col-span-1">Clear</button>
        </div>
      </section>

      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <h2 className="text-xl font-semibold text-[#dde2f0]" style={headlineFont}>{topicLabel}</h2>
          {!loading && !error && <span className="inline-flex min-w-7 items-center justify-center rounded-full border border-[#414754] bg-[#242a34] px-2 py-1 text-xs text-[#eac249]" style={monoFont}>{jobs.length.toLocaleString()}</span>}
        </div>
        {directory && <p className="text-xs text-[#c0c6d6]">Showing {shownCount.toLocaleString()} of {jobs.length.toLocaleString()} loaded listings{' \u00b7 '}{directory.total.toLocaleString()} current public openings</p>}
      </div>

      {loading && <div className="rounded-xl border border-[#414754] bg-[#161c25] p-8 text-center text-sm font-semibold text-[#c0c6d6]" role="status">Loading current USAJOBS listings.</div>}
      {error && <div className="rounded-xl border border-[#8a6800] bg-[#281e00] p-5 text-sm font-semibold text-[#ffeed1]" role="alert">{error}</div>}
      {!loading && !error && jobs.length === 0 && <div className="rounded-xl border border-[#414754] bg-[#161c25] p-8 text-center"><CalendarClock className="mx-auto h-7 w-7 text-[#8b91a0]" aria-hidden="true" /><p className="mt-3 font-semibold text-[#dde2f0]">No matching loaded listings</p><p className="mt-2 text-sm text-[#c0c6d6]">Try clearing your keyword or selecting another civic topic.</p><button type="button" onClick={clearFilters} className="mt-4 min-h-10 rounded-lg border border-[#414754] bg-[#242a34] px-4 text-sm font-semibold text-[#dde2f0]">Reset filters</button></div>}
      {!loading && !error && jobs.length > 0 && <section aria-label="Federal job listings" className="space-y-4">{jobs.slice(0, visible).map((job) => <JobCard key={job.control_number || job.announcement_number || job.url} job={job} />)}</section>}

      {visible < jobs.length && <button type="button" onClick={() => setVisible((current) => current + 20)} className="min-h-12 w-full rounded-lg border border-[#414754] bg-[#1a2029] px-4 font-semibold text-[#dde2f0] outline-none transition hover:bg-[#242a34] focus-visible:ring-2 focus-visible:ring-[#aac7ff]">Show 20 more jobs</button>}
      {directory?.source && <div className="border-t border-[#414754] pt-5 text-xs leading-5 text-[#8b91a0]">WeThePeople surfaces live public federal openings from the official USAJOBS feed. Verify final eligibility, required documents, and application deadlines on <a className="font-semibold text-[#4fdbc8] underline underline-offset-4" href={directory.source.url} target="_blank" rel="noreferrer">USAJOBS.gov</a> before applying.</div>}
    </div>
  </main>;
}

