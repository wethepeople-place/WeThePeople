import { useEffect, useRef, useState } from 'react';

import {
  listCreatorVideoUploads,
  refreshCreatorVideoUpload,
  submitCreatorVideoUpload,
  type CreatorVideoUpload,
} from '../api/creatorVideos';

function isSavedDraft(item: CreatorVideoUpload) {
  return item.publication_status === 'draft' && ['processing', 'ready'].includes(item.upload_status);
}

export default function CreatorVideoDrafts() {
  const [drafts, setDrafts] = useState<CreatorVideoUpload[]>([]);
  const [busy, setBusy] = useState('list');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const lifetime = useRef<AbortController | null>(null);

  const loadDrafts = async (signal: AbortSignal) => {
    setBusy('list');
    setError('');
    try {
      const { items } = await listCreatorVideoUploads(signal);
      if (!signal.aborted) setDrafts(items.filter(isSavedDraft));
    } catch (reason) {
      if (!signal.aborted) setError(reason instanceof Error ? reason.message : 'Video drafts could not load.');
    } finally {
      if (!signal.aborted) setBusy('');
    }
  };

  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    void loadDrafts(controller.signal);
    return () => controller.abort();
  }, []);

  const updateDraft = async (draft: CreatorVideoUpload) => {
    const signal = lifetime.current?.signal;
    if (!signal || signal.aborted || busy) return;
    setBusy(draft.id);
    setError('');
    setNotice('');
    try {
      if (draft.upload_status === 'ready') {
        await submitCreatorVideoUpload(draft.id, signal);
        if (signal.aborted) return;
        setDrafts((current) => current.filter((item) => item.id !== draft.id));
        setNotice('Video submitted for review.');
      } else {
        const latest = await refreshCreatorVideoUpload(draft.id, signal);
        if (signal.aborted) return;
        setDrafts((current) => current.flatMap((item) => item.id !== draft.id ? [item] : isSavedDraft(latest) ? [latest] : []));
        if (!isSavedDraft(latest)) {
          setNotice(latest.upload_status === 'failed' ? 'The video could not be processed.' : 'This video is no longer an editable draft.');
        }
      }
    } catch (reason) {
      if (!signal.aborted) setError(reason instanceof Error ? reason.message : 'The draft could not be updated.');
    } finally {
      if (!signal.aborted) setBusy('');
    }
  };

  return <section className="mb-4 rounded-lg border border-[#475569] p-3" aria-label="Saved video drafts">
    {busy === 'list' && <p role="status">Loading video drafts…</p>}
    {error && <p role="alert" className="text-sm text-red-300">{error}</p>}
    {notice && <p role="status" className="text-sm text-[#DDE2F4]">{notice}</p>}
    {!busy && !error && drafts.length === 0 && <p className="text-sm text-[#94A3B8]">No saved video drafts.</p>}
    {drafts.length > 0 && <ul className="space-y-3">
      {drafts.map((draft) => <li key={draft.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-[#263042] pb-2">
        <div className="min-w-0">
          <p className="break-words text-sm font-bold">{draft.caption || 'Video draft'}</p>
          <p className="text-xs text-[#94A3B8]">{draft.upload_status === 'ready' ? 'Ready for review' : `Processing · ${draft.processing_progress}%`}</p>
        </div>
        <button type="button" disabled={Boolean(busy)} onClick={() => void updateDraft(draft)} className="min-h-11 rounded-lg border border-[#475569] px-3 text-sm font-bold text-[#F5B800] disabled:opacity-50">
          {busy === draft.id ? 'Working…' : draft.upload_status === 'ready' ? 'Submit for review' : 'Check processing'}
        </button>
      </li>)}
    </ul>}
    {error && <button type="button" disabled={Boolean(busy)} className="min-h-11 text-sm font-bold text-[#F5B800]" onClick={() => { const signal = lifetime.current?.signal; if (signal) void loadDrafts(signal); }}>Reload drafts</button>}
  </section>;
}
