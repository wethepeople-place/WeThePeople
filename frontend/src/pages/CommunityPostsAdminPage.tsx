import { type FormEvent, useEffect, useState } from 'react';
import { Link, Navigate } from 'react-router-dom';

import { getApiBaseUrl } from '../api/client';
import { useAuth } from '../contexts/AuthContext';

const ROUTE = '/admin/community-posts';
const API = '/discussions/admin/posts';
const PAGE_SIZE = 30;
const KINDS = { text: 'Text post', image: 'Image post', social_link: 'Social link', uploaded_video: 'Uploaded video' };
const STATUSES = {
  published: 'Published', pending: 'Pending', hidden: 'Hidden', removed: 'Removed',
  pending_review: 'Pending review', scheduled: 'Scheduled', rejected: 'Rejected',
};
const control = 'min-h-11 w-full rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-base';
const button = 'inline-flex min-h-11 items-center rounded-lg border border-[var(--color-border)] px-3 text-sm font-semibold disabled:opacity-40';
const actionLink = 'inline-flex min-h-11 items-center text-sm font-semibold text-amber-400 underline underline-offset-4';

interface Submission {
  post_id: number | null;
  upload_id: string | null;
  author_id: number;
  author_label: string;
  body: string;
  kind: keyof typeof KINDS;
  status: keyof typeof STATUSES;
  issue_label: string | null;
  source_url: string | null;
  has_image: boolean;
  created_at: string;
}

interface SubmissionPage {
  total: number;
  items: Submission[];
}

function sourceLink(url: string | null) {
  if (!url) return null;
  try {
    const source = new URL(url);
    return source.protocol === 'https:' || source.protocol === 'http:' ? source.href : null;
  } catch {
    return null;
  }
}

function PrivateImage({ postId }: { postId: number }) {
  const { authedFetch } = useAuth();
  const [src, setSrc] = useState('');
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    let objectUrl: string | undefined;
    async function load() {
      try {
        const response = await authedFetch(`${getApiBaseUrl()}${API}/${postId}/image`, { signal: controller.signal });
        if (!response.ok) throw new Error('Image unavailable');
        const blob = await response.blob();
        if (controller.signal.aborted) return;
        objectUrl = URL.createObjectURL(blob);
        setSrc(objectUrl);
      } catch {
        if (!controller.signal.aborted) setFailed(true);
      }
    }
    void load();
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [authedFetch, postId]);

  if (failed) return <p role="alert" className="text-sm">Image could not load.</p>;
  return src ? <img className="max-h-96 max-w-full rounded-lg object-contain" src={src} alt="Image submitted with this post" />
    : <p role="status" className="text-sm">Loading image…</p>;
}

function SubmissionCard({ item }: { item: Submission }) {
  const [showImage, setShowImage] = useState(false);
  const source = sourceLink(item.source_url);
  const published = item.status === 'published' && item.post_id !== null;
  const created = new Date(item.created_at);

  return <article className="space-y-3 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4 sm:p-5">
    <div className="flex flex-wrap items-start justify-between gap-2">
      <div className="min-w-0">
        <h2 className="break-words font-bold">{item.author_label}</h2>
        <p className="text-sm text-[var(--color-text-2)]">
          {KINDS[item.kind]} · <time dateTime={item.created_at}>{created.toLocaleString()}</time>
          {item.post_id !== null && <> · Post #{item.post_id}</>}
        </p>
      </div>
      <span className="rounded-full border border-[var(--color-border)] px-3 py-1 text-xs font-semibold">{STATUSES[item.status]}</span>
    </div>
    {item.issue_label && <p className="break-words text-sm font-medium text-[var(--color-text-2)]">{item.issue_label}</p>}
    {item.body && <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{item.body}</p>}
    <div className="flex flex-wrap gap-x-4">
      {published && <Link className={actionLink} to={`/?post=${item.post_id}`}>View in public feed</Link>}
      {source && <a className={actionLink} href={source} target="_blank" rel="noopener noreferrer">Open original link</a>}
      {item.upload_id && item.status === 'pending_review' && <Link className={actionLink} to="/admin/creator-videos">Open video review queue</Link>}
      {item.has_image && item.post_id !== null && <button type="button" className={actionLink} aria-expanded={showImage} onClick={() => setShowImage(!showImage)}>{showImage ? 'Hide image' : 'View image'}</button>}
    </div>
    {showImage && item.post_id !== null && <PrivateImage postId={item.post_id} />}
  </article>;
}

export default function CommunityPostsAdminPage() {
  const { user, loading: authLoading, authedFetch } = useAuth();
  const [draft, setDraft] = useState('');
  const [filters, setFilters] = useState({ q: '', kind: '', status: '', offset: 0 });
  const [page, setPage] = useState<SubmissionPage | null>(null);
  const [error, setError] = useState('');
  const [refresh, setRefresh] = useState(0);
  const isAdmin = !authLoading && user?.role === 'admin';

  useEffect(() => {
    if (!isAdmin) return;
    const controller = new AbortController();
    setPage(null);
    setError('');
    const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(filters.offset) });
    if (filters.q) params.set('q', filters.q);
    if (filters.kind) params.set('kind', filters.kind);
    if (filters.status) params.set('status', filters.status);
    async function load() {
      try {
        const response = await authedFetch(`${getApiBaseUrl()}${API}?${params}`, { signal: controller.signal });
        if (!response.ok) throw new Error('Community posts could not load.');
        const result: SubmissionPage = await response.json();
        if (!controller.signal.aborted) setPage(result);
      } catch {
        if (!controller.signal.aborted) setError('Community posts could not load.');
      }
    }
    void load();
    return () => controller.abort();
  }, [authedFetch, filters, isAdmin, refresh]);

  if (authLoading) return <p role="status" className="p-6">Checking administrator access…</p>;
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent(ROUTE)}`} replace />;
  if (!isAdmin) return <Navigate to="/" replace />;

  const search = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFilters({ ...filters, q: draft.trim(), offset: 0 });
  };
  const reload = () => setRefresh((current) => current + 1);
  const changePage = (offset: number) => setFilters({ ...filters, offset });

  return <main className="min-h-screen bg-[var(--color-bg)] px-4 pb-24 pt-8 text-[var(--color-text-1)] sm:px-6">
    <div className="mx-auto max-w-4xl space-y-5">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-3xl font-bold">Community posts</h1>
        <button type="button" className={button} onClick={reload}>Refresh</button>
      </header>
      <form onSubmit={search} className="grid gap-3 sm:grid-cols-2">
        <label className="flex flex-col gap-1 text-sm font-medium">Post type
          <select className={control} value={filters.kind} onChange={(event) => setFilters({ ...filters, kind: event.target.value, offset: 0 })}>
            <option value="">All types</option>
            {Object.entries(KINDS).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm font-medium">Status
          <select className={control} value={filters.status} onChange={(event) => setFilters({ ...filters, status: event.target.value, offset: 0 })}>
            <option value="">All statuses</option>
            {Object.entries(STATUSES).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
          </select>
        </label>
        <div className="flex items-end gap-2 sm:col-span-2">
          <label className="flex min-w-0 flex-1 flex-col gap-1 text-sm font-medium">Search by author or post text
            <input type="search" className={control} value={draft} maxLength={150} onChange={(event) => setDraft(event.target.value)} />
          </label>
          <button type="submit" className={button}>Search</button>
        </div>
      </form>
      {error ? <div role="alert" className="space-y-2"><p>{error}</p><button type="button" className={button} onClick={reload}>Try again</button></div>
        : !page ? <p role="status">Loading community posts…</p>
          : <>
            <p role="status" className="text-sm text-[var(--color-text-2)]">{page.items.length > 0
              ? `${filters.offset + 1}–${filters.offset + page.items.length} of ${page.total.toLocaleString()} posts · Newest first`
              : 'No posts on this page.'}</p>
            <div className="space-y-4">
              {page.items.map((item) => <SubmissionCard key={item.post_id ?? item.upload_id} item={item} />)}
            </div>
            {(filters.offset > 0 || page.total > PAGE_SIZE) && <nav className="flex gap-3" aria-label="Community posts pages">
              <button type="button" className={button} disabled={filters.offset === 0} onClick={() => changePage(Math.max(0, filters.offset - PAGE_SIZE))}>Previous</button>
              <button type="button" className={button} disabled={filters.offset + PAGE_SIZE >= page.total} onClick={() => changePage(filters.offset + PAGE_SIZE)}>Next</button>
            </nav>}
          </>}
    </div>
  </main>;
}
