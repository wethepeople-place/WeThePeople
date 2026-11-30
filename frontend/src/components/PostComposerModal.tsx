import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { Image as ImageIcon, Link2, LoaderCircle, Type, Video, X } from 'lucide-react';
import { Link } from 'react-router-dom';

import { createDiscussion, createImageDiscussion } from '../api/civic';
import { fetchIssueAgenda, type AgendaIssue } from '../api/issues';
import { useAuth } from '../contexts/AuthContext';

export type ComposerAction = 'photo' | 'video' | 'link' | '';
type Mode = 'text' | 'video-link' | 'image' | 'video-upload';
type Props = {
  open: boolean;
  onClose: () => void;
  onPublished?: (postId: number) => void;
  initialAction?: ComposerAction;
};

const modeFromAction = (action: ComposerAction): Mode => action === 'photo' ? 'image' : action === 'video' ? 'video-upload' : action === 'link' ? 'video-link' : 'text';

export default function PostComposerModal({ open, onClose, onPublished, initialAction = '' }: Props) {
  const { isAuthenticated } = useAuth();
  const [mode, setMode] = useState<Mode>('text');
  const [body, setBody] = useState('');
  const [videoUrl, setVideoUrl] = useState('');
  const [issueSlug, setIssueSlug] = useState('');
  const [issues, setIssues] = useState<AgendaIssue[]>([]);
  const [image, setImage] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState('');
  const [altText, setAltText] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!open) return;
    setMode(modeFromAction(initialAction));
    fetchIssueAgenda().then((result) => setIssues(result.items || [])).catch(() => setIssues([]));
    const priorOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const closeOnEscape = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose(); };
    window.addEventListener('keydown', closeOnEscape);
    return () => { document.body.style.overflow = priorOverflow; window.removeEventListener('keydown', closeOnEscape); };
  }, [initialAction, onClose, open]);

  useEffect(() => () => { if (imagePreview) URL.revokeObjectURL(imagePreview); }, [imagePreview]);

  const resetAndClose = () => {
    if (imagePreview) URL.revokeObjectURL(imagePreview);
    setMode('text'); setBody(''); setVideoUrl(''); setIssueSlug(''); setImage(null);
    setImagePreview(''); setAltText(''); setError(''); setSubmitting(false); onClose();
  };

  const chooseImage = (file: File | undefined) => {
    if (imagePreview) URL.revokeObjectURL(imagePreview);
    setImage(file || null);
    setImagePreview(file ? URL.createObjectURL(file) : '');
    setError('');
  };

  const canPublish = useMemo(() => {
    if (!issueSlug || submitting) return false;
    if (mode === 'text') return Boolean(body.trim());
    if (mode === 'video-link') return Boolean(videoUrl.trim());
    if (mode === 'image') return Boolean(image);
    return false;
  }, [body, image, issueSlug, mode, submitting, videoUrl]);

  const publish = async (event: FormEvent) => {
    event.preventDefault();
    if (!canPublish) return;
    setSubmitting(true); setError('');
    try {
      const result = mode === 'image' && image
        ? await createImageDiscussion({ file: image, body: body.trim(), issue_slug: issueSlug, alt_text: altText.trim() })
        : await createDiscussion({
            body: body.trim(),
            issue_slug: issueSlug,
            ...(mode === 'video-link' ? { video_url: videoUrl.trim() } : {}),
          });
      onPublished?.(result.id);
      resetAndClose();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'The post could not be published.');
      setSubmitting(false);
    }
  };

  if (!open) return null;
  const modes: Array<{ id: Mode; label: string; icon: typeof Type; disabled?: boolean }> = [
    { id: 'text', label: 'Text', icon: Type },
    { id: 'video-link', label: 'Video link', icon: Link2 },
    { id: 'image', label: 'Image', icon: ImageIcon },
    { id: 'video-upload', label: 'Video upload', icon: Video, disabled: true },
  ];

  return <div className="fixed inset-0 z-[100] flex items-end justify-center bg-black/75 p-0 backdrop-blur-sm sm:items-center sm:p-6" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) resetAndClose(); }}>
    <section role="dialog" aria-modal="true" aria-labelledby="feed-composer-title" className="max-h-[92dvh] w-full max-w-2xl overflow-y-auto rounded-t-3xl border border-white/15 bg-[#0d1422] text-white shadow-2xl sm:rounded-3xl">
      <header className="flex items-center justify-between border-b border-white/10 px-5 py-4">
        <div><h2 id="feed-composer-title" className="text-xl font-black">Share with the community</h2><p className="mt-1 text-sm text-slate-400">Your post will appear in this feed.</p></div>
        <button type="button" onClick={resetAndClose} aria-label="Close composer" className="grid h-11 w-11 place-content-center rounded-full bg-white/10 outline-none hover:bg-white/15 focus-visible:ring-4 focus-visible:ring-amber-300/70"><X className="h-5 w-5" /></button>
      </header>

      {!isAuthenticated ? <div className="p-8 text-center"><p className="text-lg font-bold">Sign in to publish.</p><Link className="mt-5 inline-flex min-h-12 items-center rounded-xl bg-amber-300 px-6 font-black text-slate-950" to={`/login?next=${encodeURIComponent('/videos?compose=1')}`}>Sign in</Link></div> : <form onSubmit={publish} className="p-5">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4" aria-label="Post type">
          {modes.map(({ id, label, icon: Icon, disabled }) => <button key={id} type="button" disabled={disabled} onClick={() => { setMode(id); setError(''); }} className={`flex min-h-12 items-center justify-center gap-2 rounded-xl border px-3 text-sm font-bold outline-none focus-visible:ring-4 focus-visible:ring-amber-300/70 disabled:cursor-not-allowed disabled:opacity-35 ${mode === id ? 'border-amber-300 bg-amber-300/15 text-amber-200' : 'border-white/15 bg-white/[.05] text-slate-200 hover:bg-white/10'}`}><Icon className="h-5 w-5" />{label}</button>)}
        </div>

        {mode === 'text' && <label className="mt-5 block font-bold">Your post<textarea autoFocus required maxLength={10000} rows={7} value={body} onChange={(event) => setBody(event.target.value)} placeholder="What should people know or discuss?" className="mt-2 w-full resize-y rounded-2xl border border-white/15 bg-white/[.06] p-4 text-lg font-normal leading-7 text-white outline-none placeholder:text-slate-500 focus-visible:ring-4 focus-visible:ring-amber-300/70" /></label>}

        {mode === 'video-link' && <><label className="mt-5 block font-bold">Paste a video link<input autoFocus required type="url" value={videoUrl} onChange={(event) => setVideoUrl(event.target.value)} placeholder="YouTube, TikTok, Instagram, or Facebook" className="mt-2 min-h-12 w-full rounded-xl border border-white/15 bg-white/[.06] px-4 text-white outline-none placeholder:text-slate-500 focus-visible:ring-4 focus-visible:ring-amber-300/70" /></label><label className="mt-4 block font-bold">Add your thoughts <span className="font-normal text-slate-400">(optional)</span><textarea maxLength={10000} rows={4} value={body} onChange={(event) => setBody(event.target.value)} className="mt-2 w-full resize-y rounded-2xl border border-white/15 bg-white/[.06] p-4 font-normal text-white outline-none focus-visible:ring-4 focus-visible:ring-amber-300/70" /></label></>}

        {mode === 'image' && <><label className="mt-5 block font-bold">Choose an image<input autoFocus required type="file" accept="image/jpeg,image/png,image/webp" onChange={(event) => chooseImage(event.target.files?.[0])} className="mt-2 block w-full rounded-xl border border-white/15 bg-white/[.06] p-3 text-sm file:mr-3 file:rounded-lg file:border-0 file:bg-amber-300 file:px-4 file:py-2 file:font-bold file:text-slate-950" /></label>{imagePreview && <img src={imagePreview} alt="Selected upload preview" className="mt-4 max-h-80 w-full rounded-2xl bg-black object-contain" />}<label className="mt-4 block font-bold">Caption <span className="font-normal text-slate-400">(optional)</span><textarea maxLength={10000} rows={3} value={body} onChange={(event) => setBody(event.target.value)} className="mt-2 w-full resize-y rounded-2xl border border-white/15 bg-white/[.06] p-4 font-normal text-white outline-none focus-visible:ring-4 focus-visible:ring-amber-300/70" /></label><label className="mt-4 block font-bold">Image description <span className="font-normal text-slate-400">(optional)</span><input maxLength={500} value={altText} onChange={(event) => setAltText(event.target.value)} placeholder="Describe the image for people using screen readers" className="mt-2 min-h-12 w-full rounded-xl border border-white/15 bg-white/[.06] px-4 font-normal text-white outline-none placeholder:text-slate-500 focus-visible:ring-4 focus-visible:ring-amber-300/70" /></label></>}

        <label className="mt-5 block font-bold">Issue<select required value={issueSlug} onChange={(event) => setIssueSlug(event.target.value)} className="mt-2 min-h-12 w-full rounded-xl border border-white/15 bg-[#172033] px-4 text-white outline-none focus-visible:ring-4 focus-visible:ring-amber-300/70"><option value="">Choose the issue this belongs to</option>{issues.map((issue) => <option key={issue.slug} value={issue.slug}>{issue.title}</option>)}</select></label>

        {mode === 'video-upload' && <p className="mt-5 rounded-2xl border border-white/10 bg-white/[.05] p-4 text-sm leading-6 text-slate-300">Direct video-file uploads will be enabled after this image and text placement test. Video links work now.</p>}
        {error && <p role="alert" className="mt-4 rounded-xl border border-rose-400/30 bg-rose-400/10 p-3 text-sm text-rose-200">{error}</p>}
        <button type="submit" disabled={!canPublish} className="mt-6 flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-amber-300 px-5 font-black text-slate-950 outline-none hover:bg-amber-200 focus-visible:ring-4 focus-visible:ring-white/70 disabled:cursor-not-allowed disabled:opacity-40">{submitting && <LoaderCircle className="h-5 w-5 animate-spin" />}Publish to feed</button>
      </form>}
    </section>
  </div>;
}

