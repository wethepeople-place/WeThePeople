import { Bookmark, Copy, Heart, Repeat2, Share2, ThumbsDown } from 'lucide-react';
import { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';

import { useAuth } from '../contexts/AuthContext';

type Props = {
  authorName: string;
  body: string;
  shareUrl: string;
  loveCount: number;
  dislikeCount: number;
  loved: boolean;
  disliked: boolean;
  saved: boolean;
  onLove: (active: boolean) => Promise<void>;
  onDislike: (active: boolean) => Promise<void>;
  onSave: (active: boolean) => Promise<void>;
  onRepost: () => Promise<void>;
};

type BusyAction = 'love' | 'dislike' | 'save' | 'repost' | '';

const buttonClass = 'inline-flex h-9 min-w-9 items-center justify-center gap-1 rounded-full px-1.5 text-xs text-[var(--color-text-3)] outline-none transition hover:bg-[var(--color-surface-2)] hover:text-[var(--color-text-1)] focus-visible:ring-2 focus-visible:ring-[var(--color-accent)] disabled:opacity-50';

async function copyText(value: string) {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(value);
    return;
  }
  const node = document.createElement('textarea');
  node.value = value;
  node.style.position = 'fixed';
  node.style.opacity = '0';
  document.body.appendChild(node);
  node.select();
  document.execCommand('copy');
  node.remove();
}

export default function CommentActionBar({
  authorName,
  body,
  shareUrl,
  loveCount,
  dislikeCount,
  loved,
  disliked,
  saved,
  onLove,
  onDislike,
  onSave,
  onRepost,
}: Props) {
  const { isAuthenticated } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [busy, setBusy] = useState<BusyAction>('');
  const [status, setStatus] = useState('');

  const requireAccount = () => {
    if (isAuthenticated) return true;
    const next = `${location.pathname}${location.search}${location.hash}`;
    navigate(`/login?next=${encodeURIComponent(next)}`);
    return false;
  };

  const run = async (action: Exclude<BusyAction, ''>, task: () => Promise<void>, success = '') => {
    if (!requireAccount()) return;
    setBusy(action); setStatus('');
    try {
      await task();
      if (success) setStatus(success);
    } catch (reason) {
      setStatus(reason instanceof Error ? reason.message : 'Action could not be completed.');
    } finally {
      setBusy('');
    }
  };

  const share = async () => {
    const text = `${authorName}: ${body}`;
    try {
      if (navigator.share) {
        await navigator.share({ title: `Comment by ${authorName}`, text, url: shareUrl });
        setStatus('Shared');
      } else {
        await copyText(shareUrl);
        setStatus('Link copied');
      }
    } catch (reason) {
      if (reason instanceof DOMException && reason.name === 'AbortError') return;
      setStatus('Share could not be opened.');
    }
  };

  const copy = async () => {
    try {
      await copyText(body);
      setStatus('Comment copied');
    } catch {
      setStatus('Comment could not be copied.');
    }
  };

  return <div className="mt-1">
    <div className="grid grid-cols-6 items-center gap-0.5" aria-label={`Actions for ${authorName}'s comment`}>
      <button type="button" title="Love comment" aria-label={`Love comment, ${loveCount}`} aria-pressed={loved} disabled={Boolean(busy)} onClick={() => void run('love', () => onLove(!loved))} className={`${buttonClass} ${loved ? 'bg-[var(--color-accent)]/10 text-[var(--color-accent-text)]' : ''}`}><Heart className={`h-4 w-4 ${loved ? 'fill-current' : ''}`} /><span>{loveCount}</span></button>
      <button type="button" title="Dislike comment" aria-label={`Dislike comment, ${dislikeCount}`} aria-pressed={disliked} disabled={Boolean(busy)} onClick={() => void run('dislike', () => onDislike(!disliked))} className={`${buttonClass} ${disliked ? 'bg-rose-400/10 text-rose-300' : ''}`}><ThumbsDown className={`h-4 w-4 ${disliked ? 'fill-current' : ''}`} /><span>{dislikeCount}</span></button>
      <button type="button" title={saved ? 'Remove saved comment' : 'Save comment'} aria-label={saved ? 'Remove saved comment' : 'Save comment'} aria-pressed={saved} disabled={Boolean(busy)} onClick={() => void run('save', () => onSave(!saved), saved ? 'Removed from saved comments' : 'Comment saved')} className={`${buttonClass} ${saved ? 'bg-[var(--color-accent)]/10 text-[var(--color-accent-text)]' : ''}`}><Bookmark className={`h-4 w-4 ${saved ? 'fill-current' : ''}`} /></button>
      <button type="button" title="Share comment" aria-label="Share comment" onClick={() => void share()} className={buttonClass}><Share2 className="h-4 w-4" /></button>
      <button type="button" title="Repost comment" aria-label="Repost comment" disabled={Boolean(busy)} onClick={() => void run('repost', onRepost, 'Comment reposted')} className={buttonClass}><Repeat2 className="h-4 w-4" /></button>
      <button type="button" title="Copy comment" aria-label="Copy comment" onClick={() => void copy()} className={buttonClass}><Copy className="h-4 w-4" /></button>
    </div>
    {status && <p className={`px-2 text-[11px] ${status.includes('could not') ? 'text-rose-300' : 'text-[var(--color-text-3)]'}`} aria-live="polite">{status}</p>}
  </div>;
}

