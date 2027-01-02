import { ChevronLeft, ChevronRight, Play } from 'lucide-react';
import { useRef, useState } from 'react';

export type RedditPreview = {
  title?: string;
  excerpt?: string;
  community?: string;
  images?: string[];
  video?: boolean;
  poster?: string;
  mp4?: string;
  hls?: string;
  embedPath?: string;
};

function Gallery({ images, title }: { images: string[]; title: string }) {
  const [index, setIndex] = useState(0);
  const [failed, setFailed] = useState<string[]>([]);
  const start = useRef<{ x: number; y: number } | null>(null);
  const available = images.filter(image => !failed.includes(image));
  if (!available.length) return null;
  const current = Math.min(index, available.length - 1);
  const move = (step: number) => setIndex((current + step + available.length) % available.length);
  return <div className="relative mt-3 touch-pan-y overflow-hidden rounded-lg bg-black/70"
    role="group" aria-label="Reddit images"
    onTouchStart={event => {
      const point = event.touches[0];
      start.current = event.touches.length === 1 ? { x: point.clientX, y: point.clientY } : null;
    }}
    onTouchCancel={() => { start.current = null; }}
    onTouchEnd={event => {
      const point = event.changedTouches[0];
      if (!start.current || !point) return;
      const dx = point.clientX - start.current.x;
      if (Math.abs(dx) > 45 && Math.abs(dx) > Math.abs(point.clientY - start.current.y)) move(dx < 0 ? 1 : -1);
      start.current = null;
    }}>
    <img src={available[current]} alt={title + ' — image ' + (current + 1)} loading="lazy" referrerPolicy="no-referrer"
      className="mx-auto max-h-[65vh] w-full object-contain" onError={() => setFailed(old => [...old, available[current]])} />
    {available.length > 1 && <>
      <span aria-live="polite" className="absolute right-3 top-3 rounded-full bg-black/75 px-3 py-1 text-xs font-bold text-white">{current + 1} / {available.length}</span>
      {[-1, 1].map(step => <button type="button" key={step} aria-label={step < 0 ? 'Previous image' : 'Next image'}
        onClick={() => move(step)} className={'absolute top-1/2 grid h-11 w-11 -translate-y-1/2 place-items-center rounded-full bg-black/70 text-white hover:bg-black ' + (step < 0 ? 'left-2' : 'right-2')}>
        {step < 0 ? <ChevronLeft /> : <ChevronRight />}
      </button>)}
    </>}
  </div>;
}

export default function RedditMedia({ preview }: { preview: RedditPreview }) {
  const [mode, setMode] = useState<'idle' | 'play' | 'failed' | 'embed'>('idle');
  const [posterFailed, setPosterFailed] = useState(false);
  const { title, images, poster, mp4, hls, embedPath } = preview;
  if (images?.length) return <Gallery images={images} title={title || 'Reddit post'} />;
  if (mode === 'embed' && embedPath) return <div className="mt-3">
    <iframe src={'https://embed.reddit.com' + embedPath + '?embed=true&theme=dark'} title={title || 'Reddit post'}
      className="h-[min(70vh,620px)] w-full rounded-lg bg-black" referrerPolicy="no-referrer" allowFullScreen />
    <button type="button" className="mt-2 text-sm underline" onClick={() => setMode('idle')}>Close Reddit preview</button>
  </div>;
  if (mode === 'play') return <video controls autoPlay playsInline className="mt-3 max-h-[65vh] w-full rounded-lg bg-black"
    aria-label={title || 'Reddit video'} onError={() => setMode('failed')}>
    {hls && <source src={hls} type="application/vnd.apple.mpegurl" onError={() => { if (!mp4) setMode('failed'); }} />}
    {mp4 && <source src={mp4} type="video/mp4" onError={() => setMode('failed')} />}
  </video>;
  const canPlay = (mp4 || hls) && mode !== 'failed';
  const action = canPlay ? 'Play video' : 'Load Reddit preview';
  const showPoster = poster && !posterFailed;
  return <>
    {mode === 'failed' && <p role="status" className="mt-2 text-sm">This video could not play here. Open it on Reddit to watch.</p>}
    {canPlay || embedPath ? <button type="button" aria-label={action} onClick={() => setMode(canPlay ? 'play' : 'embed')}
      className="relative mt-3 grid min-h-12 w-full place-items-center overflow-hidden rounded-lg bg-black/60 text-sm font-bold text-white">
      {showPoster && <img src={poster} alt="" loading="lazy" referrerPolicy="no-referrer" className="max-h-[65vh] w-full object-contain" onError={() => setPosterFailed(true)} />}
      <span className="absolute flex items-center gap-2 rounded-full bg-black/75 px-4 py-2">{preview.video && <Play size={18} />}{action}</span>
    </button> : showPoster && <img src={poster} alt="" referrerPolicy="no-referrer" className="mt-3 max-h-[65vh] w-full rounded-lg object-contain" onError={() => setPosterFailed(true)} />}
  </>;
}
