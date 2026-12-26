import { LoaderCircle, Play, RotateCcw } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';

import { getApiBaseUrl } from '../api/client';

type NativeVideo = {
  upload_id: string;
  playback_api_url: string;
  duration_seconds?: number | null;
  width?: number | null;
  height?: number | null;
};

type Playback = { iframe_url: string; expires_at: string };

type Props = {
  video: NativeVideo;
  title: string;
  active?: boolean;
  reducedMotion?: boolean;
  reducedData?: boolean;
  onActive?: () => void;
};

function isFresh(playback: Playback | null) {
  if (!playback) return false;
  const expiresAt = new Date(playback.expires_at).getTime();
  return Number.isFinite(expiresAt) && expiresAt > Date.now() + 30_000;
}

export default function NativeCreatorVideo({
  video,
  title,
  active = false,
  reducedMotion = false,
  reducedData = false,
  onActive,
}: Props) {
  const [playback, setPlayback] = useState<Playback | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [manualRequested, setManualRequested] = useState(false);
  const [pageVisible, setPageVisible] = useState(() => !document.hidden);
  const requestInFlight = useRef(false);

  const loadPlayback = useCallback(async () => {
    if (requestInFlight.current || isFresh(playback)) return;
    requestInFlight.current = true;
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
      if (!isFresh(next)) throw new Error('Video playback returned an expired capability.');
      setPlayback(next);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Video playback is temporarily unavailable.');
    } finally {
      requestInFlight.current = false;
      setLoading(false);
    }
  }, [playback, video.playback_api_url]);

  useEffect(() => {
    const syncVisibility = () => setPageVisible(!document.hidden);
    document.addEventListener('visibilitychange', syncVisibility);
    return () => document.removeEventListener('visibilitychange', syncVisibility);
  }, []);

  useEffect(() => {
    if (!active) setManualRequested(false);
  }, [active]);

  useEffect(() => {
    if (active && pageVisible && !reducedMotion && !reducedData) void loadPlayback();
  }, [active, loadPlayback, pageVisible, reducedData, reducedMotion]);

  const requestManualPlayback = () => {
    setManualRequested(true);
    onActive?.();
    void loadPlayback();
  };
  const showPlayer = Boolean(
    isFresh(playback)
    && pageVisible
    && ((manualRequested && (!onActive || active)) || (active && !reducedMotion && !reducedData)),
  );

  if (showPlayer && playback) {
    return <div data-native-creator-video data-feed-autoplay-media data-playing="true" data-feed-scroll-anchor className="mt-4 aspect-video overflow-hidden rounded-xl border border-[#263042] bg-black [contain:layout_paint] [overflow-anchor:none]">
      <iframe
        src={`${playback.iframe_url}?autoplay=true&muted=true&preload=auto&controls=true`}
        title={title}
        className="h-full w-full border-0"
        loading="lazy"
        allow="accelerometer; gyroscope; autoplay; encrypted-media; picture-in-picture"
        allowFullScreen
      />
    </div>;
  }

  return <div data-native-creator-video data-feed-autoplay-media data-playing="false" data-feed-scroll-anchor className="relative mt-4 grid aspect-video place-items-center overflow-hidden rounded-xl border border-[#263042] bg-gradient-to-br from-[#111827] via-black to-[#172033] [contain:layout_paint] [overflow-anchor:none]">
    <button type="button" onClick={requestManualPlayback} disabled={loading} className="grid min-h-20 min-w-20 place-items-center rounded-full bg-[#F5B800] text-[#080E1A] shadow-xl outline-none hover:bg-[#FFCA28] focus-visible:ring-2 focus-visible:ring-[#38BDF8]" aria-label={error ? 'Retry creator video' : loading ? 'Loading creator video' : 'Play creator video'}>
      {loading ? <LoaderCircle className="h-8 w-8 animate-spin" /> : error ? <RotateCcw className="h-8 w-8" /> : <Play className="ml-1 h-9 w-9 fill-current" />}
    </button>
    <span className="absolute bottom-3 left-3 rounded-full bg-black/75 px-3 py-1.5 text-xs font-bold text-white">PoliticsGram creator video</span>
    {reducedData && !manualRequested ? <span className="absolute inset-x-3 top-3 rounded-lg bg-black/80 px-3 py-2 text-center text-xs font-bold text-white">Data saver is on - press Play to load video</span> : null}
    {video.duration_seconds ? <span className="absolute bottom-3 right-3 rounded-full bg-black/75 px-3 py-1.5 text-xs font-bold text-white">{Math.max(1, Math.round(video.duration_seconds))} sec</span> : null}
    {error ? <p role="alert" className="absolute inset-x-4 top-3 rounded-lg bg-red-950/90 px-3 py-2 text-center text-xs text-red-100">{error}</p> : null}
  </div>;
}
