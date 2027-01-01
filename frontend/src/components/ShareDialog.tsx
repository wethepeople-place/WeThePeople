import { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { ArrowLeft, Copy, Download, ExternalLink, Link2, X } from 'lucide-react';
import { FaFacebook, FaLinkedinIn, FaRedditAlien, FaTelegram, FaTiktok, FaWhatsapp, FaXTwitter, FaYoutube } from 'react-icons/fa6';
import { communityClipboardText, communityDescription } from '../utils/communityShare';
import { drawCard, exportCard } from '../utils/verticalCard';

async function copyText(value: string) {
  try {
    await navigator.clipboard.writeText(value);
    return true;
  } catch {
    const previous = document.activeElement;
    const textarea = document.createElement('textarea');
    textarea.value = value;
    textarea.style.position = 'fixed';
    textarea.style.opacity = '0';
    (document.querySelector('dialog[open]') ?? document.body).appendChild(textarea);
    try {
      textarea.select();
      return Boolean(document.execCommand?.('copy'));
    } catch {
      return false;
    } finally {
      textarea.remove();
      if (previous instanceof HTMLElement) previous.focus({ preventScroll: true });
    }
  }
}

type Props = { url: string; title: string; text?: string; community: boolean; onClose: () => void };
type Destination = 'TikTok' | 'YouTube';
const action = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-[var(--color-border)] px-3 text-sm font-semibold hover:bg-[var(--color-surface-2)] disabled:opacity-50';
const primary = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-[#f5b800] px-4 text-sm font-bold text-[#111827] hover:bg-[#ffd04d] disabled:opacity-50';

export default function ShareDialog({ url, title, text, community, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const task = useRef<AbortController | null>(null);
  const [destination, setDestination] = useState<Destination | null>(null);
  const [status, setStatus] = useState('');
  const [manual, setManual] = useState('');
  const [busy, setBusy] = useState(false);
  const id = useId();
  const link = new URL(url, window.location.origin).href;
  const host = new URL(link).hostname;
  const caption = communityDescription(text || title);
  const full = communityClipboardText(text || title, link);
  const heading = community ? caption || host : title;
  const [card, setCard] = useState(() => Array.from(heading).slice(0, 240).join(''));
  const encode = encodeURIComponent;
  const encoded = encode(link);
  const platforms = [
    { name: 'Facebook', icon: FaFacebook, color: '#1877f2', href: 'https://www.facebook.com/sharer/sharer.php?u=' + encoded },
    { name: 'X', icon: FaXTwitter, color: '#111827', href: 'https://twitter.com/intent/tweet?url=' + encoded + '&text=' + encode(Array.from(caption).slice(0, 125).join('')) },
    { name: 'WhatsApp', icon: FaWhatsapp, color: '#098854', href: 'https://wa.me/?text=' + encode(full) },
    { name: 'LinkedIn', icon: FaLinkedinIn, color: '#0a66c2', href: 'https://www.linkedin.com/sharing/share-offsite/?url=' + encoded },
    { name: 'Telegram', icon: FaTelegram, color: '#168dcc', href: 'https://t.me/share/url?url=' + encoded + '&text=' + encode(caption) },
    { name: 'Reddit', icon: FaRedditAlien, color: '#e7460b', href: 'https://www.reddit.com/submit?url=' + encoded + '&title=' + encode(Array.from(heading).slice(0, 280).join('')) },
  ];

  useEffect(() => {
    const node = dialog.current!;
    if (node.showModal) node.showModal();
    else node.setAttribute('open', '');
    return () => { task.current?.abort(); node.close?.(); };
  }, []);

  useEffect(() => {
    if (destination && canvas.current) drawCard(canvas.current, card, host);
  }, [destination, card, host]);

  const copy = async (value: string, message: string) => {
    const copied = await copyText(value);
    setManual(copied ? '' : value);
    setStatus(copied ? message : 'Clipboard unavailable. Select the text to copy it manually.');
  };
  const download = async (video: boolean) => {
    if (!canvas.current || busy) return;
    const controller = new AbortController();
    task.current = controller;
    setBusy(true);
    setStatus(video ? 'Creating your video…' : 'Preparing image…');
    try {
      const blob = await exportCard(canvas.current, card, host, video, controller.signal);
      if (controller.signal.aborted) return;
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = host + '-card.' + (video ? 'mp4' : 'jpg');
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
      setStatus('Download started. Open ' + destination + ' to upload your file.');
    } catch {
      setStatus(video ? 'Video export unavailable in this browser. Try Chrome or Edge, or save the image.' : 'Image export failed. Please try again.');
    } finally {
      setBusy(false);
    }
  };
  const tile = 'flex min-w-0 flex-col items-center gap-2 rounded-xl py-3 text-xs font-semibold hover:bg-[var(--color-surface-2)] focus-visible:outline-2 focus-visible:outline-[var(--color-accent)]';
  const badge = 'grid h-11 w-11 place-items-center rounded-full text-white';
  return createPortal(
    <dialog ref={dialog} aria-labelledby={id} onCancel={onClose}
      onClick={event => { event.stopPropagation(); if (event.target === dialog.current) onClose(); }}
      className="fixed inset-0 m-auto max-h-[90dvh] w-[min(30rem,94vw)] max-w-none overflow-y-auto rounded-2xl border border-[var(--color-border)] bg-[var(--color-bg)] p-0 text-left text-[var(--color-text-1)] shadow-2xl backdrop:bg-black/60">
      <div className="p-4 sm:p-6">
        <div className="mb-4 flex items-center gap-2">
          {destination && <button type="button" disabled={busy} className="p-2" aria-label="Back to sharing options" onClick={() => { setDestination(null); setStatus(''); setManual(''); }}><ArrowLeft size={20}/></button>}
          <h2 id={id} className="flex-1 text-xl font-bold">{destination ? 'Prepare for ' + destination : 'Share'}</h2>
          <button type="button" aria-label="Close sharing" onClick={onClose} className="rounded-full bg-[var(--color-surface-2)] p-2"><X size={20}/></button>
        </div>
        {!destination ? <>
          <div className="rounded-xl bg-[var(--color-surface-2)] p-3">
            <p className="line-clamp-3 break-words text-sm font-medium">{heading}</p>
            <p className="mt-1 select-all truncate text-xs text-[var(--color-text-3)]">{link}</p>
          </div>
          <div className="my-3 grid grid-cols-4">
            {platforms.map(({ name, icon: Icon, color, href }) =>
              <a key={name} className={tile} href={href} target="_blank" rel="noopener noreferrer"
                onClick={() => { if (name === 'Facebook' && caption) void copy(caption, 'Description copied. Paste it in Facebook.'); }}>
                <span className={badge} style={{background: color}}><Icon size={24}/></span>{name}
              </a>)}
            {(['TikTok', 'YouTube'] as const).map(name =>
              <button type="button" className={tile} key={name} onClick={() => { setStatus(''); setManual(''); setDestination(name); }}>
                <span className={badge} style={{ background: name === 'TikTok' ? '#101114' : '#e60000' }}>{name === 'TikTok' ? <FaTiktok size={23}/> : <FaYoutube size={25}/>}</span>{name}
              </button>)}
          </div>
          {caption && <p className="mb-4 text-xs leading-5 text-[var(--color-text-2)]">Choosing Facebook copies the description. Paste it above the link preview in Facebook.</p>}
          <div className="grid gap-2">
            {caption && <button type="button" className={primary} onClick={() => void copy(full, 'Description and link copied.')}><Copy size={16}/>Copy description and link</button>}
            <button type="button" className={action} onClick={() => void copy(link, 'Link copied.')}><Link2 size={16}/>Copy link</button>
          </div>
        </> : <>
          <div className="flex items-start gap-4">
            <canvas ref={canvas} width={1080} height={1920} aria-label="Vertical card preview" className="w-[36%] rounded-lg"/>
            <div className="min-w-0 flex-1">
              <label className="block text-sm font-semibold">Card text
                <textarea className="mt-2 block w-full resize-none rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-2)] p-2 text-sm font-normal" rows={7} disabled={busy} value={card} maxLength={240} onChange={e => setCard(e.target.value)}/>
              </label>
              <p className="mt-1 text-xs text-[var(--color-text-3)]">9:16 · 1080 × 1920</p>
            </div>
          </div>
          <p className="my-4 text-xs leading-5 text-[var(--color-text-2)]">Save a text card or a silent 12-second video. Only use text you have permission to publish. Upload the file yourself or paste the description and link into a {destination === 'YouTube' ? 'YouTube Community' : 'TikTok'} post.</p>
          <div className="grid grid-cols-2 gap-2">
            <button type="button" className={primary} disabled={!card.trim() || busy} onClick={() => void download(true)}><Download size={16}/>Save MP4</button>
            <button type="button" className={action} disabled={!card.trim() || busy} onClick={() => void download(false)}><Download size={16}/>Save JPG</button>
            <button type="button" className={action + ' col-span-2'} onClick={() => void copy(full, 'Description and link copied.')}><Copy size={16}/>Copy description and link</button>
            <a className={action + ' col-span-2'} target="_blank" rel="noopener noreferrer" href={destination === 'TikTok' ? 'https://www.tiktok.com/tiktokstudio/upload' : 'https://www.youtube.com/upload'}>Open {destination} upload<ExternalLink size={15}/></a>
          </div>
        </>}
        {manual && <textarea aria-label="Copy manually" className="mt-3 w-full select-all text-sm" readOnly onFocus={e => e.target.select()} value={manual} />}
        {status && <p className="mt-3 text-center text-sm" role="status">{status}</p>}
      </div>
    </dialog>, document.body,
  );
}
