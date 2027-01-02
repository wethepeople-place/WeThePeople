import { useState, type ReactNode } from 'react';
import { Share2 } from 'lucide-react';
import ShareDialog from './ShareDialog';

interface ShareButtonProps {
  url: string;
  title: string;
  text?: string;
  community?: boolean;
  rail?: boolean;
  quiet?: boolean;
  feedAction?: boolean;
  buttonClass?: string;
  children?: ReactNode;
  ariaLabel?: string;
}

export default function ShareButton({ url, title, text, community = false, rail = false, quiet = false, feedAction = false, ariaLabel, buttonClass, children }: ShareButtonProps) {
  const [open, setOpen] = useState(false);
  return <>
    <button type="button" onClick={() => setOpen(true)} aria-haspopup="dialog"
      className={buttonClass ?? (rail ? "grid min-h-14 min-w-14 place-items-center gap-1 rounded-full bg-black/65 p-2 text-xs font-bold text-white outline-none transition focus-visible:ring-4 focus-visible:ring-amber-300/70" : feedAction ? "inline-flex min-h-12 w-full min-w-0 touch-manipulation items-center justify-center gap-1 rounded-lg border border-[var(--color-border)] bg-[var(--color-bg)] px-1 text-xs font-semibold text-[var(--color-text-2)] shadow-sm outline-none transition hover:border-[var(--color-border-hover)] hover:bg-[var(--color-surface-2)] hover:text-[var(--color-text-1)] focus-visible:ring-2 focus-visible:ring-[var(--color-accent)] md:min-h-11 md:gap-1.5 md:px-3" : quiet ? "grid min-h-11 min-w-11 place-items-center rounded-lg text-[var(--color-text-3)] outline-none transition hover:bg-[var(--color-surface-2)] hover:text-[var(--color-text-1)] focus-visible:ring-2 focus-visible:ring-[var(--color-accent)]" : "inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/5 px-3 py-1.5 text-xs font-medium text-white/60 transition-all duration-200 hover:bg-white/10 hover:text-white/80 hover:border-white/20 cursor-pointer")}
      aria-label={ariaLabel || 'Share this video'} title="Share">
      {children ?? <>
        <Share2 size={14} className={feedAction ? 'h-5 w-5 md:h-4 md:w-4' : undefined} />
        <span className={quiet ? 'sr-only' : feedAction ? 'hidden md:inline' : undefined}>Share</span>
      </>}
    </button>
    {open && <ShareDialog url={url} title={title} text={text} community={community} onClose={() => setOpen(false)} />}
  </>;
}
