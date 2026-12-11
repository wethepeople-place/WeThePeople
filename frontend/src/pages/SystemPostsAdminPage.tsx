import { ExternalLink, FileText, RefreshCw, Search, ShieldCheck } from 'lucide-react';
import { FormEvent, useEffect, useState } from 'react';
import { Link, Navigate } from 'react-router-dom';

import { fetchGovernmentAdminFeed, type GovernmentFeedEvent, type GovernmentFeedType } from '../api/governmentFeed';
import { getApiBaseUrl } from '../api/client';
import { useAuth } from '../contexts/AuthContext';

type Topic = { slug: string; title: string };

const PAGE_SIZE = 24;

function formatPublishedAt(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'Publish time unavailable';
  return new Intl.DateTimeFormat('en-US', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date);
}

function typeLabel(item: GovernmentFeedEvent) {
  if (item.event_type === 'member_vote') return 'Vote';
  if (item.event_type === 'member_sponsored') return 'Sponsorship';
  return 'Legislation';
}

export default function SystemPostsAdminPage() {
  const { user, loading: authLoading, authedFetch } = useAuth();
  const [items, setItems] = useState<GovernmentFeedEvent[]>([]);
  const [topics, setTopics] = useState<Topic[]>([]);
  const [feedType, setFeedType] = useState<GovernmentFeedType>('all');
  const [issueSlug, setIssueSlug] = useState('');
  const [searchDraft, setSearchDraft] = useState('');
  const [query, setQuery] = useState('');
  const [offset, setOffset] = useState(0);
  const [total, setTotal] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    if (user?.role !== 'admin') return;
    const controller = new AbortController();
    void authedFetch(`${getApiBaseUrl()}/issues`, { signal: controller.signal })
      .then((response) => response.ok ? response.json() : Promise.reject(new Error('Topics unavailable')))
      .then((payload: { items?: Topic[]; posting_topics?: Topic[] }) => {
        const combined = [...(payload.items || []), ...(payload.posting_topics || [])];
        setTopics(combined.filter((topic, index) => combined.findIndex((candidate) => candidate.slug === topic.slug) === index));
      })
      .catch((reason) => { if (reason?.name !== 'AbortError') setTopics([]); });
    return () => controller.abort();
  }, [authedFetch, user?.role]);

  useEffect(() => {
    if (user?.role !== 'admin') return;
    const controller = new AbortController();
    setLoading(true);
    setError('');
    void fetchGovernmentAdminFeed(authedFetch, {
      limit: PAGE_SIZE,
      offset,
      issueSlug: issueSlug || undefined,
      feedType,
      query,
      signal: controller.signal,
    }).then((page) => {
      setItems(page.items);
      setTotal(page.total);
      setHasMore(page.has_more);
    }).catch((reason) => {
      if (reason?.name !== 'AbortError') setError(reason instanceof Error ? reason.message : 'System posts could not be loaded.');
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [authedFetch, feedType, issueSlug, offset, query, revision, user?.role]);

  if (authLoading) return <main className="min-h-screen bg-[#0D131F] px-4 py-12 text-[#F1F5F9]"><p>Checking administrator access…</p></main>;
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent('/admin/system-posts')}`} replace />;
  if (user.role !== 'admin') return <Navigate to="/videos" replace />;

  const applySearch = (event: FormEvent) => {
    event.preventDefault();
    setOffset(0);
    setQuery(searchDraft.trim());
  };

  return <main className="min-h-screen bg-[#0D131F] px-3 py-8 text-[#F1F5F9] sm:px-6 lg:px-8">
    <div className="mx-auto max-w-6xl">
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <p className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-[#F8C21A]"><ShieldCheck className="h-4 w-4" />Administrator</p>
          <h1 className="mt-2 text-3xl font-black sm:text-4xl">System Posts</h1>
          <p className="mt-2 max-w-3xl text-sm leading-6 text-[#94A3B8]">Every official post currently published by the system. Each post must have a specific Agenda topic before it appears publicly.</p>
        </div>
        <button type="button" onClick={() => setRevision((value) => value + 1)} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-[#334155] bg-[#161C28] px-4 text-sm font-bold hover:border-[#64748B]"><RefreshCw className="h-4 w-4" />Refresh</button>
      </header>

      <section className="mt-7 rounded-xl border border-[#263042] bg-[#161C28] p-4 sm:p-5" aria-label="System post filters">
        <div className="grid gap-3 md:grid-cols-[1fr_1fr_2fr]">
          <label className="text-xs font-bold uppercase tracking-wider text-[#94A3B8]">Post type
            <select value={feedType} onChange={(event) => { setFeedType(event.target.value as GovernmentFeedType); setOffset(0); }} className="mt-2 min-h-11 w-full rounded-lg border border-[#334155] bg-[#0D131F] px-3 text-sm normal-case tracking-normal text-white">
              <option value="all">All system posts</option>
              <option value="legislation">Legislation and sponsorships</option>
              <option value="votes">Votes</option>
            </select>
          </label>
          <label className="text-xs font-bold uppercase tracking-wider text-[#94A3B8]">Agenda topic
            <select value={issueSlug} onChange={(event) => { setIssueSlug(event.target.value); setOffset(0); }} className="mt-2 min-h-11 w-full rounded-lg border border-[#334155] bg-[#0D131F] px-3 text-sm normal-case tracking-normal text-white">
              <option value="">All agendas</option>
              {topics.map((topic) => <option key={topic.slug} value={topic.slug}>{topic.title}</option>)}
            </select>
          </label>
          <form onSubmit={applySearch} className="text-xs font-bold uppercase tracking-wider text-[#94A3B8]">
            <label htmlFor="system-post-search">Search</label>
            <div className="mt-2 flex gap-2">
              <input id="system-post-search" value={searchDraft} onChange={(event) => setSearchDraft(event.target.value)} placeholder="Bill, member, topic…" className="min-h-11 min-w-0 flex-1 rounded-lg border border-[#334155] bg-[#0D131F] px-3 text-sm font-normal normal-case tracking-normal text-white placeholder:text-[#64748B]" />
              <button type="submit" aria-label="Search system posts" className="grid min-h-11 min-w-11 place-content-center rounded-lg bg-[#F5B800] text-[#080E1A]"><Search className="h-4 w-4" /></button>
            </div>
          </form>
        </div>
      </section>

      <div className="mt-6 flex items-center justify-between gap-3">
        <p className="text-sm font-semibold text-[#CBD5E1]">{loading ? 'Loading…' : `${total.toLocaleString()} published system post${total === 1 ? '' : 's'}`}</p>
        {(feedType !== 'all' || issueSlug || query) && <button type="button" onClick={() => { setFeedType('all'); setIssueSlug(''); setSearchDraft(''); setQuery(''); setOffset(0); }} className="text-sm font-bold text-[#F8C21A] underline">Clear filters</button>}
      </div>

      {error && <div role="alert" className="mt-5 rounded-xl border border-red-400/30 bg-red-400/10 p-4 text-red-200">{error}</div>}
      {!loading && !error && items.length === 0 && <section className="mt-5 rounded-xl border border-dashed border-[#334155] p-8 text-center"><FileText className="mx-auto h-8 w-8 text-[#64748B]" /><h2 className="mt-3 text-lg font-bold">No published system posts match these filters</h2></section>}

      <div className="mt-5 grid gap-4">
        {items.map((item) => <article key={item.id} className="rounded-xl border border-[#263042] bg-[#161C28] p-4 sm:p-5">
          <div className="flex flex-wrap items-center gap-2 text-[11px] font-bold uppercase tracking-wider">
            <span className="rounded-full bg-emerald-400/10 px-2.5 py-1 text-emerald-300">Published</span>
            <span className="rounded-full bg-[#F5B800]/10 px-2.5 py-1 text-[#F8C21A]">{typeLabel(item)}</span>
            <span className="rounded-full bg-sky-400/10 px-2.5 py-1 text-sky-300">{item.issue.title}</span>
          </div>
          <h2 className="mt-3 text-lg font-bold leading-6 sm:text-xl">{item.headline}</h2>
          <p className="mt-2 line-clamp-2 text-sm leading-6 text-[#94A3B8]">{item.summary}</p>
          <dl className="mt-4 grid gap-2 text-xs text-[#94A3B8] sm:grid-cols-2">
            <div><dt className="font-bold text-[#CBD5E1]">System published</dt><dd>{formatPublishedAt(item.published_at)}</dd></div>
            <div><dt className="font-bold text-[#CBD5E1]">Status</dt><dd>{item.label}</dd></div>
          </dl>
          <div className="mt-4 flex flex-wrap gap-2 border-t border-[#263042] pt-4">
            <Link to={`/videos?issue=${encodeURIComponent(item.issue.slug)}`} className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-[#334155] px-3 text-sm font-bold hover:border-[#64748B]"><FileText className="h-4 w-4" />View public feed</Link>
            <a href={item.source_url} target="_blank" rel="noreferrer" className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-[#334155] px-3 text-sm font-bold hover:border-[#64748B]"><ExternalLink className="h-4 w-4" />Original source</a>
          </div>
        </article>)}
      </div>

      {!loading && !error && (offset > 0 || hasMore) && <nav className="mt-7 flex items-center justify-between gap-3" aria-label="System post pages">
        <button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))} className="min-h-11 rounded-lg border border-[#334155] px-4 font-bold disabled:opacity-40">Previous</button>
        <span className="text-sm text-[#94A3B8]">{offset + 1}–{Math.min(offset + items.length, total)} of {total}</span>
        <button type="button" disabled={!hasMore} onClick={() => setOffset(offset + PAGE_SIZE)} className="min-h-11 rounded-lg border border-[#334155] px-4 font-bold disabled:opacity-40">Next</button>
      </nav>}
    </div>
  </main>;
}
