import { BriefcaseBusiness, Filter, Search } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import {
  fetchFederalJobsDirectory,
  fetchIssueAgenda,
  type AgendaIssue,
  type FederalJobsDirectory,
} from '../api/issues';
import FederalJobCard from '../components/FederalJobCard';
import { PoliticsSectorHeader } from '../components/SectorHeader';

type SortChoice = 'newest' | 'oldest' | 'closing' | 'title';

const date = (value: string) => new Intl.DateTimeFormat('en-US', {
  year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC',
}).format(new Date(value));

function timestamp(value: string) {
  const result = Date.parse(value);
  return Number.isNaN(result) ? null : result;
}

export default function JobsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedTopic = searchParams.get('topic') || '';
  const [agenda, setAgenda] = useState<AgendaIssue[]>([]);
  const [directory, setDirectory] = useState<FederalJobsDirectory | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState<SortChoice>('newest');
  const [visible, setVisible] = useState(20);
  const [openJobKey, setOpenJobKey] = useState<string | null>(null);

  useEffect(() => {
    document.title = 'Federal Jobs | WeThePeople';
    fetchIssueAgenda().then((value) => setAgenda(value.items)).catch(() => setAgenda([]));
  }, []);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    setVisible(20);
    setOpenJobKey(null);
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
      job.position_title, job.organization_name, job.department_name, job.location,
    ].some((value) => value?.toLowerCase().includes(needle)));
    return [...filtered].sort((left, right) => {
      if (sort === 'title') return left.position_title.localeCompare(right.position_title);
      if (sort === 'closing') return (timestamp(left.end_date) ?? Number.MAX_SAFE_INTEGER) - (timestamp(right.end_date) ?? Number.MAX_SAFE_INTEGER);
      const leftPosted = timestamp(left.start_date);
      const rightPosted = timestamp(right.start_date);
      if (leftPosted === null && rightPosted === null) return 0;
      if (leftPosted === null) return 1;
      if (rightPosted === null) return -1;
      return sort === 'oldest' ? leftPosted - rightPosted : rightPosted - leftPosted;
    });
  }, [directory, query, sort]);

  function changeTopic(topic: string) {
    const next = new URLSearchParams(searchParams);
    if (topic) next.set('topic', topic); else next.delete('topic');
    setSearchParams(next);
  }

  return <div className="min-h-screen bg-[#f3f6f9] text-slate-950">
    <PoliticsSectorHeader />
    <main className="px-4 pb-32 pt-8 sm:px-6 lg:px-8">
    <div className="mx-auto max-w-5xl">
      <header className="overflow-hidden rounded-[2rem] bg-[#081525] px-6 py-8 text-white shadow-[0_24px_70px_rgba(8,21,37,.24)] sm:px-9 sm:py-10">
        <div className="flex items-start gap-4"><span className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-sky-400/15 text-sky-300"><BriefcaseBusiness className="h-6 w-6" aria-hidden="true" /></span><div><p className="text-xs font-black uppercase tracking-[.18em] text-sky-300">Official federal openings</p><h1 className="mt-2 text-3xl font-black sm:text-5xl">Find federal jobs</h1><p className="mt-3 max-w-3xl text-sm leading-6 text-slate-300 sm:text-base">Browse current public USAJOBS listings. Narrow by civic topic, search the loaded listings, and sort by the date posted or application deadline.</p></div></div>
      </header>

      <section aria-labelledby="job-filters" className="sticky top-2 z-20 mt-5 rounded-[1.35rem] border border-slate-200 bg-white/95 p-4 shadow-[0_12px_38px_rgba(15,23,42,.1)] backdrop-blur sm:p-5">
        <div className="flex items-center gap-2"><Filter className="h-5 w-5 text-[#245b87]" aria-hidden="true" /><h2 id="job-filters" className="font-black">Filter and sort</h2></div>
        <div className="mt-4 grid gap-3 md:grid-cols-[1fr_1fr_1.2fr]">
          <label className="text-xs font-black uppercase tracking-[.1em] text-slate-600">Topic<select aria-label="Filter jobs by topic" value={selectedTopic} onChange={(event) => changeTopic(event.target.value)} className="mt-1 min-h-11 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm font-bold normal-case tracking-normal text-slate-950 outline-none focus-visible:ring-4 focus-visible:ring-sky-200"><option value="">All topics</option>{agenda.map((item) => <option key={item.slug} value={item.slug}>{item.title}</option>)}</select></label>
          <label className="text-xs font-black uppercase tracking-[.1em] text-slate-600">Date and order<select aria-label="Sort jobs" value={sort} onChange={(event) => setSort(event.target.value as SortChoice)} className="mt-1 min-h-11 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm font-bold normal-case tracking-normal text-slate-950 outline-none focus-visible:ring-4 focus-visible:ring-sky-200"><option value="newest">Newest posted first</option><option value="oldest">Oldest posted first</option><option value="closing">Closing soon</option><option value="title">Job title A-Z</option></select></label>
          <label className="text-xs font-black uppercase tracking-[.1em] text-slate-600">Search loaded jobs<span className="relative mt-1 block"><Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" aria-hidden="true" /><input aria-label="Search jobs" value={query} onChange={(event) => { setQuery(event.target.value); setVisible(20); }} placeholder="Title, agency, or location" className="min-h-11 w-full rounded-xl border border-slate-300 bg-white pl-10 pr-3 text-sm font-semibold normal-case tracking-normal text-slate-950 outline-none placeholder:text-slate-500 focus-visible:ring-4 focus-visible:ring-sky-200" /></span></label>
        </div>
      </section>

      <div className="mt-6 flex flex-wrap items-end justify-between gap-3"><div><h2 className="text-2xl font-black">{topicLabel}</h2>{directory && <p className="mt-1 text-sm text-slate-600">{directory.total.toLocaleString()} current public listings. {jobs.length.toLocaleString()} loaded for browsing.</p>}</div>{selectedTopic && <Link to="/jobs" className="text-sm font-black text-[#164d78] underline underline-offset-4">Clear topic</Link>}</div>

      {loading && <div className="mt-5 rounded-2xl border border-slate-200 bg-white p-8 text-center font-bold text-slate-600" role="status">Loading current USAJOBS listings.</div>}
      {error && <div className="mt-5 rounded-2xl border border-amber-200 bg-amber-50 p-5 text-sm font-bold text-amber-950" role="alert">{error}</div>}
      {!loading && !error && jobs.length === 0 && <div className="mt-5 rounded-2xl border border-slate-200 bg-white p-8 text-center"><p className="font-black">No loaded jobs match these filters.</p><p className="mt-2 text-sm text-slate-600">Try another topic or clear the search.</p></div>}
      {!loading && !error && jobs.length > 0 && <div className="mt-5 space-y-4">{jobs.slice(0, visible).map((job, index) => {
        const jobKey = job.control_number || job.announcement_number || job.url || `job-${index}`;
        return <FederalJobCard
          key={jobKey}
          job={job}
          expanded={openJobKey === jobKey}
          onToggle={() => setOpenJobKey((current) => current === jobKey ? null : jobKey)}
          topicLabel={topicLabel}
          showPosted
        />;
      })}</div>}
      {visible < jobs.length && <button type="button" onClick={() => setVisible((current) => current + 20)} className="mt-5 min-h-12 w-full rounded-xl border border-slate-300 bg-white px-4 font-black text-[#164d78] outline-none hover:bg-slate-50 focus-visible:ring-4 focus-visible:ring-sky-200">Show 20 more jobs</button>}
      {directory?.source && <p className="mt-5 text-xs leading-5 text-slate-600">Listings are provided by <a className="font-black text-[#164d78] underline" href={directory.source.url} target="_blank" rel="noreferrer">USAJOBS</a>. Always confirm qualifications, closing dates, and application instructions on the official listing.</p>}
    </div>
    </main>
  </div>;
}
