import { Check, ChevronDown, Image as ImageIcon, Link2, LoaderCircle, Search, Type, Upload, X } from 'lucide-react';
import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';

import { isRedditHost } from './RedditPostCard';
import { createAgendaProposal, createDiscussion, createImageDiscussion, suggestDiscussionIssue } from '../api/civic';
import {
  completeCreatorVideoUpload,
  createCreatorVideoUpload,
  newClientUploadId,
  prepareCreatorVideoUpload,
} from '../api/creatorVideos';
import { fetchIssueAgenda, type AgendaTopic } from '../api/issues';
import { DuplicateLink, useDuplicateLink } from './DuplicateLink';
import { useAuth } from '../contexts/AuthContext';
import CreatorVideoDrafts from './CreatorVideoDrafts';

export type ComposerAction = 'photo' | 'video' | 'link' | 'agenda' | '';
type Mode = 'text' | 'video-link' | 'video-upload' | 'image';
export type PublishedPostKind = 'post' | 'video';
type Props = { open: boolean; onClose: () => void; onPublished?: (postId: number, kind: PublishedPostKind, proposalSlug?: string) => void; initialAction?: ComposerAction };

const NATIVE_VIDEO_UPLOADS_ENABLED = import.meta.env.VITE_ENABLE_CREATOR_VIDEO_UPLOADS === 'true';
const modeFromAction = (action: ComposerAction): Mode => action === 'agenda' ? 'text' : action === 'photo' ? 'image' : action === 'video' && NATIVE_VIDEO_UPLOADS_ENABLED ? 'video-upload' : 'video-link';
const agendaDescription = (title: string, context: string) => {
  const cleanedContext = context.trim().replace(/\s+/g, ' ');
  if (cleanedContext.length >= 20) return cleanedContext.slice(0, 1000);
  return `Community agenda topic: ${title.trim()}.`;
};

function isExternalPost(value: string) {
  try {
    const host = new URL(value).hostname.toLowerCase();
    return isRedditHost(host) || ['x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'].includes(host);
  } catch { return false; }
}

export default function PostComposerModal({ open, onClose, onPublished, initialAction = '' }: Props) {
  const { isAuthenticated, user } = useAuth();
  const [mode, setMode] = useState<Mode>('video-link');
  const [body, setBody] = useState('');
  const [videoUrl, setVideoUrl] = useState('');
  const [issueSlug, setIssueSlug] = useState('');
  const [issuePickerOpen, setIssuePickerOpen] = useState(false);
  const [issueSearch, setIssueSearch] = useState('');
  const [proposeNewAgenda, setProposeNewAgenda] = useState(false);
  const [agendaTitle, setAgendaTitle] = useState('');
  const [issues, setIssues] = useState<AgendaTopic[]>([]);
  const [topicStatus, setTopicStatus] = useState<'loading' | 'ready' | 'error'>('loading');
  const [topicAttempt, setTopicAttempt] = useState(0);
  const topicPanel = useRef<HTMLDivElement>(null);
  const [image, setImage] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState('');
  const [altText, setAltText] = useState('');
  const [videoFile, setVideoFile] = useState<File | null>(null);
  const [videoPreview, setVideoPreview] = useState('');
  const [rightsConfirmed, setRightsConfirmed] = useState(false);
  const [scheduleFor, setScheduleFor] = useState('');
  const [clientUploadId, setClientUploadId] = useState(() => newClientUploadId());
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadStage, setUploadStage] = useState('');
  const [uploadComplete, setUploadComplete] = useState<'submitted' | 'draft' | null>(null);
  const [showDrafts, setShowDrafts] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!open) return;
    setMode(modeFromAction(initialAction));
    setIssueSlug(initialAction === 'agenda' ? 'uncategorized' : '');
    setProposeNewAgenda(initialAction === 'agenda');
    setIssuePickerOpen(false);
    setIssueSearch('');
  }, [initialAction, open]);

  useEffect(() => {
    if (!open || initialAction === 'agenda' || !isAuthenticated) return;
    let active = true;
    setTopicStatus('loading');
    setIssues([]);
    fetchIssueAgenda().then((result) => {
      if (!active) return;
      const topics = [...(result.items || []), ...(result.posting_topics || [])];
      setIssues(topics.filter((topic, index) => topics.findIndex((item) => item.slug === topic.slug) === index));
      setTopicStatus(topics.length ? 'ready' : 'error');
    }).catch(() => { if (active) setTopicStatus('error'); });
    return () => { active = false; };
  }, [initialAction, isAuthenticated, open, topicAttempt]);

  useEffect(() => {
    if (issuePickerOpen) topicPanel.current?.scrollIntoView?.({ block: 'nearest' });
  }, [issuePickerOpen, topicStatus]);

  useEffect(() => {
    if (!open) return;
    const priorOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const closeOnEscape = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose(); };
    window.addEventListener('keydown', closeOnEscape);
    return () => { document.body.style.overflow = priorOverflow; window.removeEventListener('keydown', closeOnEscape); };
  }, [onClose, open]);

  useEffect(() => () => { if (imagePreview) URL.revokeObjectURL(imagePreview); }, [imagePreview]);
  useEffect(() => () => { if (videoPreview) URL.revokeObjectURL(videoPreview); }, [videoPreview]);

  const resetAndClose = () => {
    if (imagePreview) URL.revokeObjectURL(imagePreview);
    if (videoPreview) URL.revokeObjectURL(videoPreview);
    setMode('video-link'); setBody(''); setVideoUrl(''); setDraft(null); setDraftEdited(false); setIssueSlug(''); setIssuePickerOpen(false); setIssueSearch(''); setProposeNewAgenda(false); setAgendaTitle(''); setImage(null);
    setImagePreview(''); setAltText(''); setVideoFile(null); setVideoPreview(''); setRightsConfirmed(false); setScheduleFor(''); setClientUploadId(newClientUploadId()); setUploadProgress(0); setUploadStage(''); setUploadComplete(null); setShowDrafts(false); setError(''); setSubmitting(false); onClose();
  };

  const chooseImage = (file: File | undefined) => {
    if (imagePreview) URL.revokeObjectURL(imagePreview);
    setImage(file || null);
    setImagePreview(file ? URL.createObjectURL(file) : '');
    setError('');
  };

  const chooseVideo = (file: File | undefined) => {
    if (videoPreview) URL.revokeObjectURL(videoPreview);
    if (!file) { setVideoFile(null); setVideoPreview(''); return; }
    if (!['video/mp4', 'video/quicktime'].includes(file.type)) {
      setVideoFile(null); setVideoPreview(''); setError('Choose an MP4 or MOV video.'); return;
    }
    if (file.size > 2_147_483_648) {
      setVideoFile(null); setVideoPreview(''); setError('Video exceeds the 2 GB upload limit.'); return;
    }
    setClientUploadId(newClientUploadId());
    setRightsConfirmed(false);
    setUploadProgress(0); setUploadStage('');
    setVideoFile(file); setVideoPreview(URL.createObjectURL(file)); setError('');
  };

  const agendaFlow = initialAction === 'agenda';
  const selectedIssue = issues.find((issue) => issue.slug === issueSlug);
  const normalizedIssueSearch = issueSearch.trim().toLowerCase();
  const filteredIssues = useMemo(() => normalizedIssueSearch
    ? issues.filter((issue) => `${issue.title} ${issue.slug}`.toLowerCase().includes(normalizedIssueSearch))
    : issues, [issues, normalizedIssueSearch]);
  const exactIssueMatch = issues.some((issue) => issue.title.toLowerCase() === normalizedIssueSearch);
  const chooseIssue = (slug: string) => {
    setIssueSlug(slug);
    setIssuePickerOpen(false);
    setIssueSearch('');
    if (slug !== 'uncategorized') setProposeNewAgenda(false);
  };
  const beginNewAgenda = () => {
    const suggestedTitle = issueSearch.trim();
    setIssueSlug('uncategorized');
    setProposeNewAgenda(true);
    if (suggestedTitle.length >= 3) setAgendaTitle(suggestedTitle);
    setIssuePickerOpen(false);
    setIssueSearch('');
  };
  const { duplicate, handleConflict } = useDuplicateLink(
    !open || !isAuthenticated || mode === 'video-upload' ? '' : mode === 'video-link' ? videoUrl : body,
  );
  const [draft, setDraft] = useState<{ url: string; text: string } | null>(null);
  const [draftEdited, setDraftEdited] = useState(false);
  const draftUrl = videoUrl.trim();
  const linkText = body || (draft?.url === draftUrl && !draftEdited ? draft.text : '');
  useEffect(() => {
    if (!open || !isAuthenticated || agendaFlow || mode !== 'video-link' || duplicate || submitting ||
        body || draftEdited || !draftUrl.startsWith('https://') || isExternalPost(draftUrl)) return;
    let active = true;
    const timer = window.setTimeout(async () => {
      try {
        const result = await suggestDiscussionIssue(draftUrl, true);
        if (active && result.description) setDraft({ url: draftUrl, text: result.description });
      } catch { /* Submission can still generate a description. */ }
    }, 650);
    return () => { active = false; window.clearTimeout(timer); };
  }, [open, isAuthenticated, agendaFlow, mode, duplicate, submitting, body, draftEdited, draftUrl]);

  const canPublish = useMemo(() => {
    if (duplicate || !issueSlug || submitting) return false;
    if (agendaFlow) return agendaTitle.trim().length >= 3;
    if (issueSlug === 'uncategorized' && proposeNewAgenda && agendaTitle.trim().length < 3) return false;
    if (mode === 'text') return Boolean(body.trim());
    if (mode === 'video-link') return Boolean(videoUrl.trim());
    if (mode === 'video-upload') return Boolean(videoFile && rightsConfirmed);
    return Boolean(image);
  }, [duplicate, agendaFlow, agendaTitle, body, image, issueSlug, mode, proposeNewAgenda, rightsConfirmed, submitting, videoFile, videoUrl]);

  const publish = async (event: FormEvent) => {
    event.preventDefault();
    if (!canPublish) return;
    const saveAsDraft = (event.nativeEvent as SubmitEvent).submitter?.getAttribute('data-save-video-draft') === 'true';
    setSubmitting(true); setError('');
    try {
      const proposedAgendaSummary = agendaDescription(agendaTitle, body);
      if (mode === 'video-upload' && videoFile) {
        setUploadStage('Preparing resumable upload');
        const authorization = await createCreatorVideoUpload({
          client_upload_id: clientUploadId,
          size_bytes: videoFile.size,
          mime_type: videoFile.type as 'video/mp4' | 'video/quicktime',
          caption: body.trim(),
          issue_slug: issueSlug,
          ...(proposeNewAgenda ? {
            proposed_agenda_title: agendaTitle.trim(),
            proposed_agenda_summary: proposedAgendaSummary,
          } : {}),
          rights_confirmed: rightsConfirmed,
          ...(scheduleFor ? { scheduled_for: new Date(scheduleFor).toISOString() } : {}),
        });
        const onStage: Parameters<typeof completeCreatorVideoUpload>[2] = (stage) => {
          setUploadStage({
            uploading: 'Uploading directly to PoliticsGram video delivery',
            processing: 'Processing video',
            submitting: 'Submitting for moderation',
          }[stage]);
        };
        let savedDraft = false;
        if (saveAsDraft) {
          const saved = await prepareCreatorVideoUpload(authorization, videoFile, onStage, setUploadProgress);
          savedDraft = saved.publication_status === 'draft';
        } else {
          await completeCreatorVideoUpload(authorization, videoFile, onStage, setUploadProgress);
        }
        setUploadStage(savedDraft ? 'Private draft saved' : 'Video submitted');
        setUploadProgress(100);
        setUploadComplete(savedDraft ? 'draft' : 'submitted');
        setSubmitting(false);
        return;
      }
      const postBody = agendaFlow ? proposedAgendaSummary : mode === 'video-link' ? linkText.trim() : body.trim();
      const externalPost = mode === 'video-link' && isExternalPost(videoUrl.trim());
      const result = mode === 'image' && image
        ? await createImageDiscussion({ file: image, body: body.trim(), issue_slug: issueSlug, alt_text: altText.trim() })
        : await createDiscussion({ body: postBody, issue_slug: issueSlug, ...(mode === 'video-link' ? externalPost ? { link_url: videoUrl.trim() } : { video_url: videoUrl.trim() } : {}) });
      const proposal = issueSlug === 'uncategorized' && proposeNewAgenda
        ? await createAgendaProposal({ title: agendaTitle.trim(), summary: proposedAgendaSummary, source_post_id: result.id })
        : null;
      const publishedKind: PublishedPostKind = ('content_kind' in result ? result.content_kind : undefined)
        || (mode === 'video-link' && !externalPost ? 'video' : 'post');
      resetAndClose();
      onPublished?.(result.id, publishedKind, proposal?.slug);
    } catch (reason) {
      if (!handleConflict(reason)) setError(reason instanceof Error ? reason.message : 'The post could not be published.');
      setSubmitting(false);
    }
  };

  if (!open) return null;
  const modes: Array<{ id: Mode; label: string; icon: typeof Type }> = [
    { id: 'text', label: 'Text', icon: Type },
    { id: 'image', label: 'Image', icon: ImageIcon },
    ...(NATIVE_VIDEO_UPLOADS_ENABLED ? [{ id: 'video-upload' as const, label: 'Upload video', icon: Upload }] : []),
    { id: 'video-link', label: 'Share link', icon: Link2 },
  ];
  // Mobile browsers zoom focused form controls whose computed text is smaller
  // than 16px. Keep controls at 16px on phones, then restore the compact
  // desktop size at the sm breakpoint.
  const fieldClass = 'mt-2 w-full min-w-0 max-w-full rounded-lg border border-[#263042] bg-[#080E1A] px-3 py-3 text-base font-normal text-[#F1F5F9] outline-none placeholder:text-[#64748B] focus-visible:border-[#38BDF8] focus-visible:ring-2 focus-visible:ring-[#38BDF8]/30 sm:text-sm';

  return <div className="modern-theme-page fixed inset-0 z-[100] flex items-end justify-center bg-black/75 p-0.5 backdrop-blur-sm sm:items-center sm:p-6" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) resetAndClose(); }}>
    <section role="dialog" aria-modal="true" aria-labelledby="feed-composer-title" className="max-h-[calc(100dvh-0.5rem)] w-full max-w-2xl min-w-0 overflow-x-hidden overflow-y-auto overscroll-contain rounded-t-xl border border-[#263042] bg-[#0D131F] text-[#F1F5F9] shadow-2xl sm:max-h-[94dvh] sm:rounded-xl">
      <header className="sticky top-0 z-10 flex items-center justify-between border-b border-[#263042] bg-[#0D131F] px-3 py-2 sm:px-5 sm:py-3">
        <button type="button" onClick={resetAndClose} aria-label="Close composer" className="grid h-11 w-11 place-content-center rounded-lg text-[#94A3B8] outline-none hover:bg-[#242D3F] hover:text-white focus-visible:ring-2 focus-visible:ring-[#38BDF8]"><X className="h-5 w-5" /></button>
        <h2 id="feed-composer-title" className="text-base font-bold sm:text-lg">{agendaFlow ? 'Add an agenda' : 'Create a civic post'}</h2>
        <span className="h-11 w-11" aria-hidden="true" />
      </header>

      {!isAuthenticated ? <div className="p-8 text-center"><p className="text-lg font-bold">Sign in to publish.</p><Link className="mt-5 inline-flex min-h-11 items-center rounded-lg bg-[#F5B800] px-6 font-bold text-[#080E1A]" to={`/login?next=${encodeURIComponent(agendaFlow ? '/agenda?compose=agenda' : '/videos?compose=1')}`}>Sign in</Link></div> : uploadComplete ? <div className="p-8 text-center"><div className="mx-auto grid h-14 w-14 place-content-center rounded-full bg-emerald-500/15 text-2xl text-emerald-300">?</div><h3 className="mt-4 text-xl font-bold">{uploadComplete === 'draft' ? 'Private draft saved' : 'Video submitted'}</h3><p className="mt-2 text-sm leading-6 text-[#CBD5E1]">{uploadComplete === 'draft' ? 'Open Video drafts in this composer when you’re ready to submit it for review.' : 'PoliticsGram received the video. A private AI safety check runs next; safe videos publish automatically, while uncertain videos stay private for human review.'}</p>{proposeNewAgenda && <p className="mt-3 rounded-lg border border-[#38BDF8]/30 bg-[#0D2538] p-3 text-sm leading-6 text-[#BAE6FD]">When the video is published, <strong className="text-white">{agendaTitle.trim()}</strong> will be created as a public proposed agenda and linked to it.</p>}<button type="button" onClick={resetAndClose} className="mt-6 min-h-11 rounded-lg bg-[#F5B800] px-6 font-bold text-[#080E1A]">Done</button></div> : <form onSubmit={publish} className="min-w-0 p-3 pb-[max(1rem,env(safe-area-inset-bottom))] sm:p-5">
        {!agendaFlow && <div className={`grid min-w-0 auto-rows-fr gap-1.5 rounded-xl border border-[#263042] bg-[#161C28] p-1.5 sm:gap-2 sm:p-2 ${modes.length === 3 ? 'grid-cols-3' : 'grid-cols-2 sm:grid-cols-4'}`} aria-label="Post type">
          {modes.map(({ id, label, icon: Icon }) => <button key={id} type="button" onClick={() => { setMode(id); setError(''); }} className={`flex min-h-12 min-w-0 flex-col items-center justify-center gap-1 rounded-lg px-1 py-2 text-xs font-bold outline-none focus-visible:ring-2 focus-visible:ring-[#38BDF8] sm:min-h-11 sm:flex-row sm:gap-2 sm:px-2 sm:py-0 sm:text-sm ${mode === id ? 'bg-[#242D3F] text-[#F5B800]' : 'text-[#DDE2F4] hover:bg-[#1D2433]'}`}><Icon className="h-4 w-4 shrink-0" /><span className="leading-tight">{label}</span></button>)}
        </div>}

        {(mode === 'text' || mode === 'image' || mode === 'video-upload') && !agendaFlow && <label className="mt-5 block text-sm font-bold">Commentary {mode !== 'text' && <span className="font-normal text-[#94A3B8]">(optional)</span>}<textarea required={mode === 'text'} maxLength={mode === 'video-upload' ? 5000 : 10000} rows={mode === 'text' ? 6 : 4} value={body} onChange={(event) => setBody(event.target.value)} placeholder="Share useful context with the community." className={`${fieldClass} resize-y leading-6`} /></label>}

        {mode === 'video-link' && <label className="mt-5 block text-sm font-bold">Video link, X post or Reddit post<input required type="url" value={videoUrl} onChange={(event) => { setVideoUrl(event.target.value); setDraft(null); setDraftEdited(false); }} placeholder="YouTube, TikTok, Instagram, Facebook, X or Reddit" className={fieldClass} /></label>}

        {mode === 'image' && <div className="mt-4 rounded-xl border border-[#263042] bg-[#161C28] p-4">
          <label className="block text-sm font-bold">Attached image<input required type="file" accept="image/jpeg,image/png,image/webp" onChange={(event) => chooseImage(event.target.files?.[0])} className="mt-2 block w-full text-sm text-[#94A3B8] file:mr-3 file:rounded-lg file:border-0 file:bg-[#F5B800] file:px-4 file:py-2 file:font-bold file:text-[#080E1A]" /></label>
          {imagePreview && <img src={imagePreview} alt="Selected upload preview" className="mt-4 max-h-72 w-full rounded-lg bg-[#080E1A] object-contain" />}
          <label className="mt-4 block text-sm font-bold">Image description (Alt text)<input maxLength={500} value={altText} onChange={(event) => setAltText(event.target.value)} placeholder="Describe the image for people using screen readers" className={fieldClass} /></label>
        </div>}

        <DuplicateLink match={duplicate} />
        {mode === 'video-upload' && <div className="mt-4 rounded-xl border border-[#263042] bg-[#161C28] p-4">
          <button type="button" aria-expanded={showDrafts} onClick={() => setShowDrafts((shown) => !shown)} className="mb-3 min-h-11 text-sm font-bold text-[#F5B800]">Video drafts</button>
          {showDrafts && <CreatorVideoDrafts key={user?.id ?? 'current-creator'} />}

          <label className="block text-sm font-bold">Video file<input disabled={submitting} type="file" accept="video/mp4,video/quicktime,.mp4,.mov" onChange={(event) => {
            const file = event.currentTarget.files?.[0];
            if (file) chooseVideo(file);
            event.currentTarget.value = '';
          }} className="mt-2 block w-full text-sm text-[#94A3B8] file:mr-3 file:rounded-lg file:border-0 file:bg-[#F5B800] file:px-4 file:py-2 file:font-bold file:text-[#080E1A]" /></label>
          {videoFile && <p className="mt-2 break-all text-sm text-[#DDE2F4]">{videoFile.name}</p>}
          {videoPreview && <video src={videoPreview} controls preload="metadata" className="mt-4 max-h-80 w-full rounded-lg bg-black object-contain" />}
          <p className="mt-3 text-xs leading-5 text-[#94A3B8]">MP4 or MOV, up to 2 GB and 3 minutes. Uploads are resumable and go directly to the video delivery network.</p>
          <label className="mt-4 flex cursor-pointer items-start gap-3 text-sm leading-5 text-[#DDE2F4]"><input type="checkbox" checked={rightsConfirmed} onChange={(event) => setRightsConfirmed(event.target.checked)} className="mt-0.5 h-5 w-5 accent-[#F5B800]" /><span>I created this video or have permission to publish it on PoliticsGram.</span></label>
          <label className="mt-4 block text-sm font-bold">Schedule <span className="font-normal text-[#94A3B8]">(optional)</span><input type="datetime-local" value={scheduleFor} onChange={(event) => setScheduleFor(event.target.value)} className={fieldClass} /></label>
          {(submitting || uploadStage) && <div className="mt-4" aria-live="polite"><div className="flex justify-between text-xs font-bold"><span>{uploadStage || 'Preparing upload'}</span><span>{uploadProgress}%</span></div><div className="mt-2 h-2 overflow-hidden rounded-full bg-[#080E1A]"><div className="h-full bg-[#F5B800] transition-[width]" style={{ width: `${uploadProgress}%` }} /></div></div>}
        </div>}

        {agendaFlow ? <fieldset className="mt-1 min-w-0 rounded-xl border border-[#263042] bg-[#161C28] p-4">
          <legend className="px-1 text-sm font-bold text-[#F5B800]">Propose a new topic</legend>
          <p className="text-sm leading-6 text-[#BAE6FD]">Add a civic issue that is missing from The People's Agenda. It will appear publicly for community support.</p>
          <label className="mt-4 block font-bold text-[#F1F5F9]">Agenda name<input required minLength={3} maxLength={160} value={agendaTitle} onChange={(event) => setAgendaTitle(event.target.value)} placeholder="Example: Artificial Intelligence in Schools" className={fieldClass} /></label>
        </fieldset> : <div className="mt-5 min-w-0 rounded-xl border border-[#263042] bg-[#161C28] p-3 sm:p-4">
          <p className="mb-2 text-sm font-bold leading-5">Civic issue (Required)</p>
          <button
            type="button"
            role="combobox"
            aria-label="Civic issue"
            aria-expanded={issuePickerOpen}
            aria-controls="civic-issue-options"
            onClick={() => setIssuePickerOpen((current) => !current)}
            className={`${fieldClass} flex min-h-12 items-center justify-between gap-3 text-left`}
          >
            <span className={proposeNewAgenda || selectedIssue ? 'text-[#F1F5F9]' : 'text-[#94A3B8]'}>{proposeNewAgenda ? `Proposed agenda: ${agendaTitle.trim() || 'New agenda'}` : selectedIssue?.title || 'Choose a topic'}</span>
            <ChevronDown className={`h-5 w-5 shrink-0 text-[#94A3B8] transition-transform ${issuePickerOpen ? 'rotate-180' : ''}`} />
          </button>
          {issuePickerOpen && <div ref={topicPanel} id="civic-issue-options" className="mt-2 min-w-0 rounded-lg border border-[#334155] bg-[#080E1A] p-2 shadow-xl">
            {topicStatus === 'loading' ? <p role="status" className="p-3 text-sm">Loading topics.</p>
              : topicStatus === 'error' ? <div role="alert" className="flex items-center justify-between gap-2 px-2 text-sm">
                Couldn't load topics.
                <button type="button" className="min-h-11 px-3 font-bold text-[#F5B800]" onClick={() => setTopicAttempt((attempt) => attempt + 1)}>Retry</button>
              </div> : <>
            <label className="flex min-h-11 items-center gap-2 rounded-lg border border-[#334155] bg-[#0D131F] px-3 focus-within:border-[#38BDF8] focus-within:ring-2 focus-within:ring-[#38BDF8]/30">
              <Search className="h-4 w-4 shrink-0 text-[#94A3B8]" />
              <span className="sr-only">Search civic issues</span>
              <input
                type="search"
                aria-label="Search civic issues"
                onKeyDown={(event) => { if (event.key === 'Enter') event.preventDefault(); }}
                value={issueSearch}
                onChange={(event) => setIssueSearch(event.target.value)}
                placeholder="Search topics"
                className="min-h-11 min-w-0 flex-1 bg-transparent text-base text-[#F1F5F9] outline-none placeholder:text-[#64748B] sm:text-sm"
              />
            </label>
            <div role="listbox" aria-label="Civic issue topics" className="mt-2 max-h-52 overflow-y-auto overscroll-contain">
              {filteredIssues.map((issue) => <button
                key={issue.slug}
                type="button"
                role="option"
                aria-selected={issue.slug === issueSlug}
                onClick={() => chooseIssue(issue.slug)}
                className={`flex min-h-11 w-full items-center justify-between gap-3 rounded-lg px-3 py-2 text-left text-base outline-none hover:bg-[#1D2433] focus-visible:bg-[#1D2433] focus-visible:ring-2 focus-visible:ring-[#38BDF8] sm:text-sm ${issue.slug === issueSlug ? 'bg-[#242D3F] text-[#F5B800]' : 'text-[#DDE2F4]'}`}
              >
                <span>{issue.title}</span>
                {issue.slug === issueSlug && <Check className="h-4 w-4 shrink-0" aria-hidden="true" />}
              </button>)}
              {filteredIssues.length === 0 && <p className="px-3 py-4 text-sm text-[#94A3B8]">No topics match that search.</p>}
            </div>
            {!exactIssueMatch && <div className="mt-2 border-t border-[#334155] px-1 pt-2">
              <p className="px-2 text-xs text-[#94A3B8]">Can't find the right agenda?</p>
              <button type="button" onClick={beginNewAgenda} className="mt-1 min-h-11 w-full rounded-lg px-2 text-left text-sm font-bold text-[#F5B800] outline-none hover:bg-[#1D2433] focus-visible:ring-2 focus-visible:ring-[#38BDF8]">{issueSearch.trim().length >= 3 ? `Create "${issueSearch.trim()}" as a new agenda` : 'Create a new agenda'}</button>
            </div>}
            </>}
          </div>}
          {issueSlug === 'uncategorized' && <div className="mt-3 rounded-lg border border-[#38BDF8]/30 bg-[#0D2538] p-3 text-sm leading-5 text-[#BAE6FD]">
            <p>Use this when your post or video introduces a civic agenda that is not listed yet.</p>
            <label className="mt-3 flex cursor-pointer items-start gap-3 font-bold text-white"><input type="checkbox" checked={proposeNewAgenda} onChange={(event) => setProposeNewAgenda(event.target.checked)} className="mt-0.5 h-5 w-5 accent-[#F5B800]" /><span>Yes - create a proposed agenda from this post</span></label>
            {proposeNewAgenda && <div className="mt-3 rounded-lg border border-[#38BDF8]/25 bg-[#080E1A] p-3">
              <label className="block font-bold text-[#F1F5F9]">Proposed agenda name<input required minLength={3} maxLength={160} value={agendaTitle} onChange={(event) => setAgendaTitle(event.target.value)} placeholder="Example: Artificial Intelligence in Schools" className={fieldClass} /></label>
              <p className="mt-3 text-xs leading-5 text-[#94A3B8]">{mode === 'video-upload' ? 'The public proposed agenda will be created and linked when the video is published.' : 'A public Proposed Agenda page will be created immediately from this post.'}</p>
            </div>}
          </div>}
        </div>}

        {mode === 'video-link' && !agendaFlow && !body && <p className="mt-3 text-sm text-[var(--color-text-2)]" role="status">{isExternalPost(draftUrl) ? 'This post will be shared as a link. Commentary is optional.' : linkText ? 'Suggested description. Review or edit before publishing.' : 'Leave blank for an automatic description when source details are available.'}</p>}
        {mode === 'video-link' && !agendaFlow && <label className="mt-4 block text-sm font-bold">Commentary <span className="font-normal text-[#94A3B8]">(optional)</span><textarea maxLength={10000} rows={4} value={linkText} placeholder="Add your own description or use the suggestion." onChange={(event) => { setDraftEdited(true); setBody(event.target.value); }} className={`${fieldClass} resize-y`} /></label>}

        {error && <p role="alert" className="mt-4 rounded-lg border border-[#F87171]/40 bg-[#F87171]/10 p-3 text-sm text-[#FCA5A5]">{error}</p>}
        <div className="mt-5 flex flex-wrap justify-end gap-3 border-t border-[#263042] pt-4">
          <button type="button" onClick={resetAndClose} className="min-h-11 rounded-lg border border-[#475569] px-4 text-sm font-bold text-[#DDE2F4] hover:bg-[#242D3F]">Close</button><button type="submit" disabled={!canPublish} className="flex min-h-11 min-w-32 items-center justify-center gap-2 rounded-lg bg-[#F5B800] px-5 text-sm font-bold text-[#080E1A] outline-none hover:bg-[#FFCA28] focus-visible:ring-2 focus-visible:ring-[#38BDF8] disabled:cursor-not-allowed disabled:bg-[#2F394D] disabled:text-[#94A3B8]">{submitting && <LoaderCircle className="h-4 w-4 animate-spin" />}{agendaFlow ? 'Submit agenda' : mode === 'video-upload' ? proposeNewAgenda ? 'Upload & propose agenda' : 'Upload & submit' : proposeNewAgenda ? 'Publish & propose agenda' : 'Publish'}</button>
          {mode === 'video-upload' && <button type="submit" data-save-video-draft="true" disabled={!canPublish} className="min-h-11 rounded-lg border border-[#475569] px-4 text-sm font-bold text-[#DDE2F4] disabled:opacity-50">Save private draft</button>}
        </div>
      </form>}
    </section>
  </div>;
}
