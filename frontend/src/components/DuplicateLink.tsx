import { useEffect, useState } from 'react';
import { checkDiscussionLink, type LinkCheck } from '../api/civic';

export function useDuplicateLink(text: string) {
  const urls = text.match(/https?:\/\/[^\s<>]+/gi);
  const url = urls?.length === 1 ? urls[0].replace(/[.,!;)\]}]+$/, '') : '';
  const [match, setMatch] = useState<{ url: string; result: LinkCheck } | null>(null);

  useEffect(() => {
    setMatch(null);
    if (!url) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const result = await checkDiscussionLink(url, controller.signal);
        if (result.duplicate && !controller.signal.aborted) setMatch({ url, result });
      } catch {
        // The publish endpoint enforces uniqueness even when preview is unavailable.
      }
    }, 350);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [url]);

  function handleConflict(error: unknown) {
    const result = (error as { duplicateLink?: LinkCheck } | null)?.duplicateLink;
    if (!result?.duplicate) return false;
    setMatch({ url, result });
    return true;
  }

  return { duplicate: match?.url === url ? match.result : null, handleConflict };
}

export function DuplicateLink({ match }: { match: LinkCheck | null }) {
  if (!match) return null;
  return <p role="alert" className="mt-3 rounded-lg border border-amber-500/50 bg-amber-500/10 p-3 text-sm">
    This link has already been posted.{' '}
    {match.post_id && <a className="font-bold underline" href={'/?post=' + match.post_id} target="_blank" rel="noopener noreferrer">View original post</a>}
  </p>;
}
