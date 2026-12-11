import { useEffect, useId, useRef } from 'react';

type FacebookPlayerInstance = {
  mute: () => void;
  pause: () => void;
  play: () => void;
};

type FacebookReadyMessage = {
  id?: string;
  instance?: FacebookPlayerInstance;
  type?: string;
};

type FacebookSdk = {
  Event: {
    subscribe: (event: 'xfbml.ready', handler: (message: FacebookReadyMessage) => void) => void;
    unsubscribe: (event: 'xfbml.ready', handler: (message: FacebookReadyMessage) => void) => void;
  };
  XFBML: { parse: (node?: HTMLElement) => void };
};

declare global {
  interface Window {
    FB?: FacebookSdk;
    fbAsyncInit?: () => void;
  }
}

const SDK_ID = 'facebook-jssdk';
let sdkPromise: Promise<FacebookSdk> | null = null;

function loadFacebookSdk(): Promise<FacebookSdk> {
  if (window.FB?.XFBML) return Promise.resolve(window.FB);
  if (sdkPromise) return sdkPromise;

  sdkPromise = new Promise((resolve, reject) => {
    const finish = () => window.FB?.XFBML ? resolve(window.FB) : reject(new Error('Facebook player API unavailable'));
    const previousInit = window.fbAsyncInit;
    window.fbAsyncInit = () => { previousInit?.(); finish(); };

    const existing = document.getElementById(SDK_ID) as HTMLScriptElement | null;
    if (existing) {
      existing.addEventListener('load', finish, { once: true });
      existing.addEventListener('error', () => reject(new Error('Facebook player API failed to load')), { once: true });
      return;
    }

    if (!document.getElementById('fb-root')) {
      const root = document.createElement('div');
      root.id = 'fb-root';
      document.body.prepend(root);
    }
    const script = document.createElement('script');
    script.id = SDK_ID;
    script.async = true;
    script.defer = true;
    script.crossOrigin = 'anonymous';
    script.src = 'https://connect.facebook.net/en_US/sdk.js#xfbml=1&version=v27.0';
    script.addEventListener('error', () => reject(new Error('Facebook player API failed to load')), { once: true });
    document.body.appendChild(script);
  });
  const pending = sdkPromise;
  void pending.catch(() => { if (sdkPromise === pending) sdkPromise = null; });
  return sdkPromise;
}

export default function FacebookVideoPlayer({ canonicalUrl, title, onError }: { canonicalUrl: string; title: string; onError: () => void }) {
  const hostRef = useRef<HTMLDivElement>(null);
  const playerRef = useRef<FacebookPlayerInstance | null>(null);
  const errorRef = useRef(onError);
  errorRef.current = onError;
  const playerId = `facebook-player-${useId().replace(/:/g, '')}`;

  useEffect(() => {
    let cancelled = false;
    let sdk: FacebookSdk | null = null;
    const onReady = (message: FacebookReadyMessage) => {
      if (cancelled || message.type !== 'video' || message.id !== playerId || !message.instance) return;
      playerRef.current = message.instance;
      message.instance.mute();
      message.instance.play();
    };

    void loadFacebookSdk().then((loadedSdk) => {
      if (cancelled || !hostRef.current) return;
      sdk = loadedSdk;
      loadedSdk.Event.subscribe('xfbml.ready', onReady);
      loadedSdk.XFBML.parse(hostRef.current);
    }).catch(() => errorRef.current());

    return () => {
      cancelled = true;
      sdk?.Event.unsubscribe('xfbml.ready', onReady);
      playerRef.current?.pause();
      playerRef.current = null;
    };
  }, [canonicalUrl, playerId]);

  return <div ref={hostRef} className="absolute inset-0 overflow-hidden" aria-label={title}>
    <div
      id={playerId}
      className="fb-video h-full w-full"
      data-href={canonicalUrl}
      data-allowfullscreen="true"
      data-autoplay="true"
      data-show-text="false"
    />
  </div>;
}
