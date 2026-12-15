import { useState, useEffect, useRef } from 'react';
import { Share2, Check } from 'lucide-react';

interface ShareButtonProps {
  url: string;
  title: string;
  text?: string;
  rail?: boolean;
  quiet?: boolean;
  feedAction?: boolean;
  ariaLabel?: string;
}

export default function ShareButton({ url, title, text, rail = false, quiet = false, feedAction = false, ariaLabel }: ShareButtonProps) {
  const [copied, setCopied] = useState(false);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Cleanup timer on unmount
  useEffect(() => {
    return () => {
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, []);

  const handleShare = async () => {
    // Use native share API on mobile if available
    if (navigator.share) {
      try {
        await navigator.share({ title, text: text || title, url });
        return;
      } catch {
        // User cancelled or share failed - fall through to clipboard
      }
    }

    if (timerRef.current) clearTimeout(timerRef.current);

    // Fallback: copy to clipboard
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      timerRef.current = setTimeout(() => setCopied(false), 2000);
    } catch {
      // Last resort: select-and-copy
      const textarea = document.createElement('textarea');
      textarea.value = url;
      textarea.style.position = 'fixed';
      textarea.style.opacity = '0';
      document.body.appendChild(textarea);
      textarea.select();
      document.execCommand('copy');
      document.body.removeChild(textarea);
      setCopied(true);
      timerRef.current = setTimeout(() => setCopied(false), 2000);
    }
  };

  return (
    <button
      onClick={handleShare}
      className={rail ? "grid min-h-14 min-w-14 place-items-center gap-1 rounded-full bg-black/65 p-2 text-xs font-bold text-white outline-none transition focus-visible:ring-4 focus-visible:ring-amber-300/70" : feedAction ? "inline-flex min-h-12 min-w-0 flex-1 touch-manipulation items-center justify-center gap-1 rounded-lg border border-[#334155] bg-[#0D131F] px-1 text-xs font-semibold text-[#CBD5E1] shadow-sm outline-none transition hover:border-[#64748B] hover:bg-[#1D2433] hover:text-white focus-visible:ring-2 focus-visible:ring-[#38BDF8] md:min-h-11 md:flex-none md:gap-1.5 md:px-3" : quiet ? "grid min-h-11 min-w-11 place-items-center rounded-lg text-[#94A3B8] outline-none transition hover:bg-[#242D3F] hover:text-[#F1F5F9] focus-visible:ring-2 focus-visible:ring-[#38BDF8]" : "inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/5 px-3 py-1.5 text-xs font-medium text-white/60 transition-all duration-200 hover:bg-white/10 hover:text-white/80 hover:border-white/20 cursor-pointer"}
      aria-label={copied ? 'Link copied' : (ariaLabel || 'Share this video')}
      title={copied ? 'Link copied!' : 'Share'}
    >
      {copied ? (
        <>
          <Check size={14} className={feedAction ? 'h-5 w-5 text-emerald-400 md:h-4 md:w-4' : 'text-emerald-400'} />
          <span className={quiet ? 'sr-only' : feedAction ? 'hidden text-emerald-400 md:inline' : 'text-emerald-400'}>Copied!</span>
        </>
      ) : (
        <>
          <Share2 size={14} className={feedAction ? 'h-5 w-5 md:h-4 md:w-4' : undefined} />
          <span className={quiet ? 'sr-only' : feedAction ? 'hidden md:inline' : undefined}>Share</span>
        </>
      )}
    </button>
  );
}



