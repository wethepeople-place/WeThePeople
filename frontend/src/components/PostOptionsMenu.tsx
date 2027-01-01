import { Copy, Flag, Link2, MoreHorizontal, Pencil, Trash2, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';

import {
  deleteDiscussionPost,
  reportDiscussionPost,
  updateDiscussionPost,
  type PublicDiscussionPost,
} from '../api/civic';
import { useAuth } from '../contexts/AuthContext';
import type { FeedTopic } from './FeedTopicPicker';
import { communityClipboardText } from '../utils/communityShare';

type Props = {
  postId: number;
  body: string;
  currentTopic?: FeedTopic | null;
  topics: FeedTopic[];
  shareUrl: string;
  isOwner: boolean;
  hasMedia?: boolean;
  onChanged: (post: PublicDiscussionPost) => void;
  onDeleted: () => void;
};

type Panel = '' | 'edit' | 'delete' | 'report';

export default function PostOptionsMenu({
  postId, body, currentTopic, topics, shareUrl, isOwner, hasMedia = false, onChanged, onDeleted,
}: Props) {
  const { isAuthenticated } = useAuth();
  const menu = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [panel, setPanel] = useState<Panel>('');
  const [draft, setDraft] = useState(body);
  const [topicSlug, setTopicSlug] = useState(currentTopic?.slug || '');
  const [reportReason, setReportReason] = useState('misinformation');
  const [reportDetails, setReportDetails] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const descriptionAndLink = communityClipboardText(body, shareUrl);

  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(''), 3000);
    return () => clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (menu.current && !menu.current.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [open]);

  const showPanel = (next: Panel) => {
    setOpen(false); setPanel(next); setError(''); setNotice('');
    if (next === 'edit') { setDraft(body); setTopicSlug(currentTopic?.slug || ''); }
  };

  const copyLink = async (includeDescription = false) => {
    setError('');
    setNotice('');
    try {
      await navigator.clipboard.writeText(includeDescription ? descriptionAndLink : shareUrl);
      setNotice(includeDescription ? 'Description and link copied. Paste into your post.' : 'Post link copied.');
      setOpen(false);
    } catch {
      setError('Could not copy. Check clipboard permissions and try again.');
    }
  };

  const saveEdit = async () => {
    const cleanBody = draft.trim();
    if (!cleanBody) { setError('Post text cannot be empty.'); return; }
    setBusy(true); setError('');
    try {
      const updated = await updateDiscussionPost(postId, { body: cleanBody, ...(topicSlug ? { issue_slug: topicSlug } : {}) });
      onChanged(updated); setPanel(''); setNotice('Post updated.');
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Post could not be updated.'); }
    finally { setBusy(false); }
  };

  const remove = async () => {
    setBusy(true); setError('');
    try { await deleteDiscussionPost(postId); setPanel(''); onDeleted(); }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Post could not be deleted.'); }
    finally { setBusy(false); }
  };

  const report = async () => {
    setBusy(true); setError('');
    try {
      await reportDiscussionPost(postId, reportReason, reportDetails.trim() || undefined);
      setPanel(''); setReportDetails(''); setNotice('Report sent privately for review.');
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Report could not be submitted.'); }
    finally { setBusy(false); }
  };

  const modal = panel && <div role="dialog" aria-modal="true" aria-label={panel === 'edit' ? 'Edit post' : panel === 'delete' ? 'Delete post' : 'Report post'} className="fixed inset-0 z-[130] grid place-items-center bg-black/75 p-4" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) setPanel(''); }}>
    <section className="w-full max-w-lg rounded-xl border border-[#263042] bg-[#161C28] p-5 text-[#F1F5F9] shadow-2xl">
      <div className="flex items-center justify-between gap-3"><h2 className="text-xl font-bold">{panel === 'edit' ? 'Edit post' : panel === 'delete' ? 'Delete post?' : 'Report post'}</h2><button type="button" disabled={busy} onClick={() => setPanel('')} aria-label="Close" className="grid h-10 w-10 place-items-center rounded-lg text-[#94A3B8] hover:bg-[#242D3F] hover:text-white"><X className="h-5 w-5" /></button></div>
      {panel === 'edit' && <>
        <label className="mt-5 block text-sm font-bold">Post text<textarea autoFocus rows={5} maxLength={10000} value={draft} onChange={(event) => setDraft(event.target.value)} className="mt-2 w-full resize-y rounded-lg border border-[#263042] bg-[#080E1A] px-3 py-3 text-[#F1F5F9] outline-none focus-visible:ring-2 focus-visible:ring-[#38BDF8]" /></label>
        <label className="mt-4 block text-sm font-bold">Topic<select value={topicSlug} onChange={(event) => setTopicSlug(event.target.value)} className="mt-2 min-h-11 w-full rounded-lg border border-[#263042] bg-[#080E1A] px-3 text-[#F1F5F9] outline-none focus-visible:ring-2 focus-visible:ring-[#38BDF8]"><option value="">No topic change</option>{topics.map((topic) => <option key={topic.slug} value={topic.slug}>{topic.title}</option>)}</select></label>
        {hasMedia && <p className="mt-3 text-xs leading-5 text-[#94A3B8]">The shared video or image stays unchanged. Delete and repost if you need different media.</p>}
        <button type="button" disabled={busy || !draft.trim()} onClick={() => void saveEdit()} className="mt-5 min-h-11 rounded-lg bg-[#F5B800] px-5 font-bold text-[#080E1A] disabled:opacity-50">{busy ? 'Saving.' : 'Save changes'}</button>
      </>}
      {panel === 'delete' && <><p className="mt-4 leading-6 text-[#DDE2F4]">This removes the post from the public feed. This cannot be undone from the app.</p><div className="mt-5 flex flex-wrap gap-3"><button type="button" disabled={busy} onClick={() => void remove()} className="min-h-11 rounded-lg bg-red-600 px-5 font-bold text-white">{busy ? 'Deleting.' : 'Delete post'}</button><button type="button" disabled={busy} onClick={() => setPanel('')} className="min-h-11 rounded-lg border border-[#475569] px-5 font-bold">Cancel</button></div></>}
      {panel === 'report' && <><label className="mt-5 block text-sm font-bold">Reason<select value={reportReason} onChange={(event) => setReportReason(event.target.value)} className="mt-2 min-h-11 w-full rounded-lg border border-[#263042] bg-[#080E1A] px-3 text-[#F1F5F9]"><option value="misinformation">Potential misinformation</option><option value="harassment">Harassment</option><option value="privacy">Private information</option><option value="spam">Spam</option><option value="other">Other</option></select></label><label className="mt-4 block text-sm font-bold">Optional details<textarea rows={3} maxLength={2000} value={reportDetails} onChange={(event) => setReportDetails(event.target.value)} className="mt-2 w-full rounded-lg border border-[#263042] bg-[#080E1A] px-3 py-3 text-[#F1F5F9]" /></label><button type="button" disabled={busy} onClick={() => void report()} className="mt-5 min-h-11 rounded-lg bg-[#F5B800] px-5 font-bold text-[#080E1A]">{busy ? 'Sending.' : 'Send private report'}</button></>}
      {error && <p role="alert" className="mt-4 text-sm text-red-400">{error}</p>}
    </section>
  </div>;

  return <>
    <div ref={menu} className="relative">
      <button type="button" aria-label="Post options" aria-expanded={open} onClick={() => setOpen((value) => !value)} className="grid min-h-10 min-w-10 place-items-center rounded-lg text-[#94A3B8] outline-none hover:bg-[#242D3F] hover:text-[#F1F5F9] focus-visible:ring-2 focus-visible:ring-[#38BDF8]"><MoreHorizontal className="h-5 w-5" /></button>
      {notice && <p role="status" className="absolute right-0 top-11 z-30 w-60 rounded-xl bg-[#161C28] p-3 text-left text-sm text-white shadow-xl">{notice}</p>}
      {open && <div className="absolute right-0 top-11 z-30 w-64 max-w-[80vw] overflow-hidden rounded-xl border border-[#263042] bg-[#161C28] p-1 text-[#F1F5F9] shadow-2xl">
        {descriptionAndLink !== shareUrl && <button type="button" onClick={() => void copyLink(true)} className="flex min-h-11 w-full items-center gap-3 rounded-lg px-3 text-left text-sm hover:bg-[#242D3F]"><Copy className="h-4 w-4 shrink-0" />Copy description and link</button>}
        <button type="button" onClick={() => void copyLink()} className="flex min-h-11 w-full items-center gap-3 rounded-lg px-3 text-left text-sm hover:bg-[#242D3F]"><Link2 className="h-4 w-4" />Copy post link</button>
        {error && !panel && <p role="alert" className="px-3 py-2 text-sm text-red-300">{error}</p>}
        {isOwner ? <><button type="button" onClick={() => showPanel('edit')} className="flex min-h-11 w-full items-center gap-3 rounded-lg px-3 text-left text-sm hover:bg-[#242D3F]"><Pencil className="h-4 w-4" />Edit post</button><button type="button" onClick={() => showPanel('delete')} className="flex min-h-11 w-full items-center gap-3 rounded-lg px-3 text-left text-sm text-red-400 hover:bg-[#242D3F]"><Trash2 className="h-4 w-4" />Delete post</button></> : isAuthenticated ? <button type="button" onClick={() => showPanel('report')} className="flex min-h-11 w-full items-center gap-3 rounded-lg px-3 text-left text-sm hover:bg-[#242D3F]"><Flag className="h-4 w-4" />Report post</button> : <Link to={`/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`} className="flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm hover:bg-[#242D3F]"><Flag className="h-4 w-4" />Sign in to report</Link>}
      </div>}
    </div>
    {modal}
  </>;
}

