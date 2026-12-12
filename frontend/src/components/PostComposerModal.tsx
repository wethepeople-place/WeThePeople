import { Image as ImageIcon, Link2, LoaderCircle, Type, X } from 'lucide-react';
import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';

import { createAgendaProposal, createDiscussion, createImageDiscussion } from '../api/civic';
import { fetchIssueAgenda, type AgendaTopic } from '../api/issues';
import { useAuth } from '../contexts/AuthContext';

export type ComposerAction = 'photo' | 'video' | 'link' | '';
type Mode = 'text' | 'video-link' | 'image';
export type PublishedPostKind = 'post' | 'video';
type Props = { open: boolean; onClose: () => void; onPublished?: (postId: number, kind: PublishedPostKind, proposalSlug?: string) => void; initialAction?: ComposerAction };

const modeFromAction = (action: ComposerAction): Mode => action === 'photo' ? 'image' : 'video-link';

function isXLink(value: string) {
  try {
    const host = new URL(value).hostname.toLowerCase();
    return ['x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'].includes(host);
  } catch { return false; }
}

export default function PostComposerModal({ open, onClose, onPublished, initialAction = '' }: Props) {
  const { isAuthenticated } = useAuth();
  const [mode, setMode] = useState<Mode>('video-link');
  const [body, setBody] = useState('');
  const [videoUrl, setVideoUrl] = useState('');
  const [issueSlug, setIssueSlug] = useState('');
  const [issueConfirmed, setIssueConfirmed] = useState(false);
  const [proposeNewAgenda, setProposeNewAgenda] = useState(false);
  const [agendaTitle, setAgendaTitle] = useState('');
  const [agendaSummary, setAgendaSummary] = useState('');
  const [issues, setIssues] = useState<AgendaTopic[]>([]);
  const [image, setImage] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState('');
  const [altText, setAltText] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!open) return;
    setMode(modeFromAction(initialAction));
    setIssueConfirmed(false);
    fetchIssueAgenda().then((result) => {
      const topics = [...(result.items || []), ...(result.posting_topics || [])];
      setIssues(topics.filter((topic, index) => topics.findIndex((item) => item.slug === topic.slug) === index));
    }).catch(() => setIssues([]));
    const priorOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const closeOnEscape = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose(); };
    window.addEventListener('keydown', closeOnEscape);
    return () => { document.body.style.overflow = priorOverflow; window.removeEventListener('keydown', closeOnEscape); };
  }, [initialAction, onClose, open]);

  useEffect(() => () => { if (imagePreview) URL.revokeObjectURL(imagePreview); }, [imagePreview]);

  const resetAndClose = () => {
    if (imagePreview) URL.revokeObjectURL(imagePreview);
    setMode('video-link'); setBody(''); setVideoUrl(''); setIssueSlug(''); setIssueConfirmed(false); setProposeNewAgenda(false); setAgendaTitle(''); setAgendaSummary(''); setImage(null);
    setImagePreview(''); setAltText(''); setError(''); setSubmitting(false); onClose();
  };

  const chooseImage = (file: File | undefined) => {
    if (imagePreview) URL.revokeObjectURL(imagePreview);
    setImage(file || null);
    setImagePreview(file ? URL.createObjectURL(file) : '');
    setError('');
  };

  const selectedIssue = issues.find((issue) => issue.slug === issueSlug);
  const canPublish = useMemo(() => {
    if (!issueSlug || !issueConfirmed || submitting) return false;
    if (issueSlug === 'uncategorized' && proposeNewAgenda && (agendaTitle.trim().length < 3 || agendaSummary.trim().length < 20)) return false;
    if (mode === 'text') return Boolean(body.trim());
    if (mode === 'video-link') return Boolean(videoUrl.trim());
    return Boolean(image);
  }, [agendaSummary, agendaTitle, body, image, issueConfirmed, issueSlug, mode, proposeNewAgenda, submitting, videoUrl]);

  const publish = async (event: FormEvent) => {
    event.preventDefault();
    if (!canPublish) return;
    setSubmitting(true); setError('');
    try {
      const xPost = mode === 'video-link' && isXLink(videoUrl.trim());
      const result = mode === 'image' && image
        ? await createImageDiscussion({ file: image, body: body.trim(), issue_slug: issueSlug, alt_text: altText.trim() })
        : await createDiscussion({ body: body.trim(), issue_slug: issueSlug, ...(mode === 'video-link' ? xPost ? { link_url: videoUrl.trim() } : { video_url: videoUrl.trim() } : {}) });
      const proposal = issueSlug === 'uncategorized' && proposeNewAgenda
        ? await createAgendaProposal({ title: agendaTitle.trim(), summary: agendaSummary.trim(), source_post_id: result.id })
        : null;
      const publishedKind: PublishedPostKind = ('content_kind' in result ? result.content_kind : undefined)
        || (mode === 'video-link' && !xPost ? 'video' : 'post');
      resetAndClose();
      onPublished?.(result.id, publishedKind, proposal?.slug);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'The post could not be published.');
      setSubmitting(false);
    }
  };

  if (!open) return null;
  const modes: Array<{ id: Mode; label: string; icon: typeof Type }> = [
    { id: 'text', label: 'Text', icon: Type },
    { id: 'image', label: 'Image', icon: ImageIcon },
    { id: 'video-link', label: 'Video link', icon: Link2 },
  ];
  // Mobile browsers zoom focused form controls whose computed text is smaller
  // than 16px. Keep controls at 16px on phones, then restore the compact
  // desktop size at the sm breakpoint.
  const fieldClass = 'mt-2 w-full min-w-0 max-w-full rounded-lg border border-[#263042] bg-[#080E1A] px-3 py-3 text-base font-normal text-[#F1F5F9] outline-none placeholder:text-[#64748B] focus-visible:border-[#38BDF8] focus-visible:ring-2 focus-visible:ring-[#38BDF8]/30 sm:text-sm';

  return <div className="fixed inset-0 z-[100] flex items-end justify-center bg-black/75 p-0.5 backdrop-blur-sm sm:items-center sm:p-6" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) resetAndClose(); }}>
    <section role="dialog" aria-modal="true" aria-labelledby="feed-composer-title" className="max-h-[calc(100dvh-0.5rem)] w-full max-w-2xl min-w-0 overflow-x-hidden overflow-y-auto overscroll-contain rounded-t-xl border border-[#263042] bg-[#0D131F] text-[#F1F5F9] shadow-2xl sm:max-h-[94dvh] sm:rounded-xl">
      <header className="sticky top-0 z-10 flex items-center justify-between border-b border-[#263042] bg-[#0D131F] px-3 py-2 sm:px-5 sm:py-3">
        <button type="button" onClick={resetAndClose} aria-label="Close composer" className="grid h-11 w-11 place-content-center rounded-lg text-[#94A3B8] outline-none hover:bg-[#242D3F] hover:text-white focus-visible:ring-2 focus-visible:ring-[#38BDF8]"><X className="h-5 w-5" /></button>
        <h2 id="feed-composer-title" className="text-base font-bold sm:text-lg">Create a civic post</h2>
        <span className="h-11 w-11" aria-hidden="true" />
      </header>

      {!isAuthenticated ? <div className="p-8 text-center"><p className="text-lg font-bold">Sign in to publish.</p><Link className="mt-5 inline-flex min-h-11 items-center rounded-lg bg-[#F5B800] px-6 font-bold text-[#080E1A]" to={`/login?next=${encodeURIComponent('/videos?compose=1')}`}>Sign in</Link></div> : <form onSubmit={publish} className="min-w-0 p-3 pb-[max(1rem,env(safe-area-inset-bottom))] sm:p-5">
        <div className="grid min-w-0 grid-cols-3 gap-1.5 rounded-xl border border-[#263042] bg-[#161C28] p-1.5 sm:gap-2 sm:p-2" aria-label="Post type">
          {modes.map(({ id, label, icon: Icon }) => <button key={id} type="button" onClick={() => { setMode(id); setError(''); }} className={`flex min-h-12 min-w-0 flex-col items-center justify-center gap-1 rounded-lg px-1 py-2 text-xs font-bold outline-none focus-visible:ring-2 focus-visible:ring-[#38BDF8] sm:min-h-11 sm:flex-row sm:gap-2 sm:px-2 sm:py-0 sm:text-sm ${mode === id ? 'bg-[#242D3F] text-[#F5B800]' : 'text-[#DDE2F4] hover:bg-[#1D2433]'}`}><Icon className="h-4 w-4 shrink-0" /><span className="leading-tight">{label}</span></button>)}
        </div>

        {(mode === 'text' || mode === 'image') && <label className="mt-5 block text-sm font-bold">Commentary {mode === 'image' && <span className="font-normal text-[#94A3B8]">(optional)</span>}<textarea required={mode === 'text'} maxLength={10000} rows={mode === 'text' ? 6 : 4} value={body} onChange={(event) => setBody(event.target.value)} placeholder="Share useful context with the community." className={`${fieldClass} resize-y leading-6`} /></label>}

        {mode === 'video-link' && <><label className="mt-5 block text-sm font-bold">Video link or X post<input required type="url" value={videoUrl} onChange={(event) => setVideoUrl(event.target.value)} placeholder="YouTube, TikTok, Instagram, Facebook, or X" className={fieldClass} /></label><label className="mt-4 block text-sm font-bold">Commentary <span className="font-normal text-[#94A3B8]">(optional)</span><textarea maxLength={10000} rows={4} value={body} onChange={(event) => setBody(event.target.value)} className={`${fieldClass} resize-y`} /></label></>}

        {mode === 'image' && <div className="mt-4 rounded-xl border border-[#263042] bg-[#161C28] p-4">
          <label className="block text-sm font-bold">Attached image<input required type="file" accept="image/jpeg,image/png,image/webp" onChange={(event) => chooseImage(event.target.files?.[0])} className="mt-2 block w-full text-sm text-[#94A3B8] file:mr-3 file:rounded-lg file:border-0 file:bg-[#F5B800] file:px-4 file:py-2 file:font-bold file:text-[#080E1A]" /></label>
          {imagePreview && <img src={imagePreview} alt="Selected upload preview" className="mt-4 max-h-72 w-full rounded-lg bg-[#080E1A] object-contain" />}
          <label className="mt-4 block text-sm font-bold">Image description (Alt text)<input maxLength={500} value={altText} onChange={(event) => setAltText(event.target.value)} placeholder="Describe the image for people using screen readers" className={fieldClass} /></label>
        </div>}

        <fieldset className="mt-5 min-w-0 rounded-xl border border-[#263042] bg-[#161C28] p-3 sm:p-4">
          <div className="flex flex-col items-start gap-1 sm:flex-row sm:items-center sm:justify-between sm:gap-3"><legend className="text-sm font-bold">Civic issue (Required)</legend><span className="text-[11px] font-bold text-[#F5B800]">Choose and confirm</span></div>
          <select aria-label="Civic issue" required value={issueSlug} onChange={(event) => { const next = event.target.value; setIssueSlug(next); setIssueConfirmed(false); if (next !== 'uncategorized') setProposeNewAgenda(false); }} className={`${fieldClass} min-h-12`}><option value="">Choose the issue this belongs to</option>{issues.map((issue) => <option key={issue.slug} value={issue.slug}>{issue.title}</option>)}</select>
          {issueSlug === 'uncategorized' && <div className="mt-3 rounded-lg border border-[#38BDF8]/30 bg-[#0D2538] p-3 text-sm leading-5 text-[#BAE6FD]">
            <p>Use this when your post or video introduces a civic agenda that is not listed yet.</p>
            <label className="mt-3 flex cursor-pointer items-start gap-3 font-bold text-white"><input type="checkbox" checked={proposeNewAgenda} onChange={(event) => setProposeNewAgenda(event.target.checked)} className="mt-0.5 h-5 w-5 accent-[#F5B800]" /><span>Yes — create a proposed agenda from this post</span></label>
            {proposeNewAgenda && <div className="mt-3 rounded-lg border border-[#38BDF8]/25 bg-[#080E1A] p-3">
              <label className="block font-bold text-[#F1F5F9]">Proposed agenda name<input required minLength={3} maxLength={160} value={agendaTitle} onChange={(event) => setAgendaTitle(event.target.value)} placeholder="Example: Artificial Intelligence in Schools" className={fieldClass} /></label>
              <label className="mt-3 block font-bold text-[#F1F5F9]">Why this deserves its own agenda<textarea required minLength={20} maxLength={1000} rows={3} value={agendaSummary} onChange={(event) => setAgendaSummary(event.target.value)} placeholder="Briefly explain the civic issue and why people should be able to follow it." className={`${fieldClass} resize-y`} /></label>
              <p className="mt-3 text-xs leading-5 text-[#94A3B8]">A public Proposed Agenda page will be created immediately. Other users can support it while it awaits review.</p>
            </div>}
          </div>}
          {issueSlug && <label className="mt-4 flex cursor-pointer items-start gap-3 text-sm leading-5 text-[#DDE2F4]"><input type="checkbox" checked={issueConfirmed} onChange={(event) => setIssueConfirmed(event.target.checked)} className="mt-0.5 h-5 w-5 accent-[#F5B800]" /><span>I confirm this post belongs under <strong className="text-white">{selectedIssue?.title || issueSlug}</strong>.</span></label>}
        </fieldset>

        {error && <p role="alert" className="mt-4 rounded-lg border border-[#F87171]/40 bg-[#F87171]/10 p-3 text-sm text-[#FCA5A5]">{error}</p>}
        <div className="mt-5 flex justify-end gap-3 border-t border-[#263042] pt-4"><button type="button" onClick={resetAndClose} className="min-h-11 rounded-lg border border-[#475569] px-4 text-sm font-bold text-[#DDE2F4] hover:bg-[#242D3F]">Close</button><button type="submit" disabled={!canPublish} className="flex min-h-11 min-w-32 items-center justify-center gap-2 rounded-lg bg-[#F5B800] px-5 text-sm font-bold text-[#080E1A] outline-none hover:bg-[#FFCA28] focus-visible:ring-2 focus-visible:ring-[#38BDF8] disabled:cursor-not-allowed disabled:bg-[#2F394D] disabled:text-[#94A3B8]">{submitting && <LoaderCircle className="h-4 w-4 animate-spin" />}{!issueConfirmed && issueSlug ? 'Confirm issue first' : proposeNewAgenda ? 'Publish & propose agenda' : 'Publish'}</button></div>
      </form>}
    </section>
  </div>;
}


