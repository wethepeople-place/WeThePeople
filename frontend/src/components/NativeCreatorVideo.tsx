import { LoaderCircle, Play, RotateCcw } from 'lucide-react';
import { useState } from 'react';

import { getApiBaseUrl } from '../api/client';

type NativeVideo = {
  upload_id: string;
  playback_api_url: string;
  duration_seconds?: number | null;
  width?: number | null;
  height?: number | null;
};

type Playback = { iframe_url: string; expires_at: string };

export default function NativeCreatorVideo({ video, title }: { video: NativeVideo; title: string }) {
  const [playback, setPlayback] = useState<Playback | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const play = async () => {
    setLoading(true);
    setError('');
    try {
      const url = video.playback_api_url.startsWith('/')
        ? `${getApiBaseUrl()}${video.playback_api_url}`
        : video.playback_api_url;
      const response = await fetch(url, { headers: { Accept: 'application/json' } });
      if (!response.ok) throw new Error('Video playback is temporarily unavailable.');
      const next = await response.json() as Playback;
      if (!next.iframe_url?.startsWith('https://customer-') || !next.iframe_url.includes('.cloudflarestream.com/')) {
        throw new Error('Video playback returned an unsafe destination.');
      }
      setPlayback(next);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Video playback is temporarily unavailable.');
    } finally {
      setLoading(false);
    }
  };

  if (playback) {
    return <div className="mt-4 aspect-video overflow-hidden rounded-xl border border-[#263042] bg-black">
      <iframe
        src={`${playback.iframe_url}?autoplay=true&muted=false&preload=metadata`}
        title={title}
        className="h-full w-full border-0"
        allow="accelerometer; gyroscope; autoplay; encrypted-media; picture-in-picture"
        allowFullScreen
      />
    </div>;
  }

  return <div className="relative mt-4 grid aspect-video place-items-center overflow-hidden rounded-xl border border-[#263042] bg-gradient-to-br from-[#111827] via-black to-[#172033]">
    <button type="button" onClick={() => void play()} disabled={loading} className="grid min-h-20 min-w-20 place-items-center rounded-full bg-[#F5B800] text-[#080E1A] shadow-xl outline-none hover:bg-[#FFCA28] focus-visible:ring-2 focus-visible:ring-[#38BDF8]" aria-label={error ? 'Retry creator video' : 'Play creator video'}>
      {loading ? <LoaderCircle className="h-8 w-8 animate-spin" /> : error ? <RotateCcw className="h-8 w-8" /> : <Play className="ml-1 h-9 w-9 fill-current" />}
    </button>
    <span className="absolute bottom-3 left-3 rounded-full bg-black/75 px-3 py-1.5 text-xs font-bold text-white">PoliticsGram creator video</span>
    {video.duration_seconds ? <span className="absolute bottom-3 right-3 rounded-full bg-black/75 px-3 py-1.5 text-xs font-bold text-white">{Math.max(1, Math.round(video.duration_seconds))} sec</span> : null}
    {error ? <p role="alert" className="absolute inset-x-4 top-3 rounded-lg bg-red-950/90 px-3 py-2 text-center text-xs text-red-100">{error}</p> : null}
  </div>;
}

