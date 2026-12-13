import { useEffect, useMemo, useState } from 'react';
import { CalendarDays, Check, Clipboard, ExternalLink, Mail, Megaphone, Phone, X } from 'lucide-react';
import { Link } from 'react-router-dom';

import { fetchRepresentativeActOptions, saveActReceipt, type RepresentativeActOptions } from '../api/civic';
import { useAuth } from '../contexts/AuthContext';
import { billContextLabel, type BillActionContext } from '../lib/billActionContext';

type Props = {
  personId: string;
  displayName: string;
  issueSlug?: string;
  billContext?: BillActionContext | null;
  activityContext?: {
    id: string;
    label: string;
    title: string;
    path?: string | null;
  } | null;
  openLinksInNewTab?: boolean;
  buttonVariant?: 'card' | 'compact';
  buttonLabel?: string;
};

function receiptKey(personId: string, kind: 'call' | 'message', billId = '') {
  const value = `rep-${personId}-${kind}${billId ? `-${billId}` : ''}`;
  if (value.length <= 100) return value;
  let hash = 2166136261;
  for (let index = 0; index < value.length; index += 1) {
    hash ^= value.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  const suffix = (hash >>> 0).toString(16).padStart(8, '0');
  return `${value.slice(0, 91)}-${suffix}`;
}

export default function RepresentativeActPanel({ personId, displayName, issueSlug = '', billContext = null, activityContext = null, openLinksInNewTab = false, buttonVariant = 'card', buttonLabel = 'ACT: contact office' }: Props) {
  const { isAuthenticated } = useAuth();
  const [open, setOpen] = useState(false);
  const [options, setOptions] = useState<RepresentativeActOptions | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [message, setMessage] = useState('');

  const contextLabel = useMemo(
    () => billContext
      ? billContextLabel(billContext)
      : activityContext?.title?.trim() || (issueSlug ? issueSlug.replaceAll('-', ' ') : 'this civic issue'),
    [activityContext, billContext, issueSlug],
  );
  const officialActions = useMemo(
    () => options?.contacts.filter((item) => item.contact_url && (item.office_type === 'contact_form' || item.office_type === 'meeting_request')) ?? [],
    [options],
  );

  useEffect(() => {
    if (!open || options) return;
    setLoading(true); setError('');
    void fetchRepresentativeActOptions(personId)
      .then((result) => {
        setOptions(result);
        setMessage(billContext
          ? `Hello ${result.representative.display_name},\n\nI am a constituent writing about ${contextLabel}. This bill appeared in the ${billContext.issueSlug.replaceAll('-', ' ')} issue guide. I am asking your office to review this legislation and explain what action you will take.\n\nThank you.`
          : activityContext
            ? `Hello ${result.representative.display_name},\n\nI am a constituent writing about ${contextLabel}. This ${activityContext.label.toLowerCase()} appeared in the ${issueSlug.replaceAll('-', ' ') || 'civic'} issue guide. I am asking your office to review it and explain what action you will take.\n\nThank you.`
            : `Hello ${result.representative.display_name},\n\nI am a constituent writing about ${contextLabel}. I am asking your office to review the evidence and explain what action you will take.\n\nThank you.`);
      })
      .catch((reason) => setError(reason instanceof Error ? reason.message : 'Official contact options could not load.'))
      .finally(() => setLoading(false));
  }, [activityContext, billContext, contextLabel, issueSlug, open, options, personId]);

  useEffect(() => {
    if (!open) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => { document.body.style.overflow = previousOverflow; };
  }, [open]);

  const record = async (kind: 'call' | 'message', status: 'opened' | 'user_confirmed_submitted') => {
    setNotice('');
    try {
      await saveActReceipt({
        idempotency_key: receiptKey(personId, kind, billContext?.billId || activityContext?.id), action_kind: kind,
        target_type: 'representative', target_id: personId, representative_id: personId,
        status, allow_aggregate: false,
      });
      setNotice(status === 'opened' ? 'Saved privately as opened.' : 'Saved privately as completed by you.');
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'The private receipt could not be saved.'); }
  };

  const copyMessage = async () => {
    try {
      await navigator.clipboard.writeText(message);
      setNotice('Message copied. Review it again before submitting through the official form.');
      if (isAuthenticated) await record('message', 'opened');
    } catch { setError('Copy failed. Select the message and copy it manually.'); }
  };

  return <>
    <button
      type="button"
      onClick={() => setOpen(true)}
      className={buttonVariant === 'compact'
        ? 'inline-flex min-h-10 items-center justify-center gap-2 rounded-xl border border-white/10 bg-white/[.045] px-4 py-2 text-sm font-semibold text-slate-200 outline-none transition hover:bg-white/[.075] focus-visible:ring-4 focus-visible:ring-slate-400/20'
        : 'mt-3 inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-xl border border-white/10 bg-white/[.045] px-4 py-2 text-sm font-semibold text-slate-200 outline-none transition hover:bg-white/[.075] focus-visible:ring-4 focus-visible:ring-slate-400/20'}
    >
      <Megaphone className="h-4 w-4" /> {buttonLabel}
    </button>
    {open && <div className="fixed inset-0 z-[10000] grid place-items-stretch bg-black/70 md:place-items-center md:p-6" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setOpen(false); }}>
      <section role="dialog" aria-modal="true" aria-label={`Contact ${displayName}`} className="flex h-[100dvh] max-h-[100dvh] w-full flex-col overflow-hidden bg-[#111318] text-white shadow-2xl md:h-auto md:max-h-[90vh] md:max-w-2xl md:rounded-3xl md:border md:border-white/10">
        <header className="flex shrink-0 items-start justify-between gap-4 border-b border-white/10 bg-[#111318] px-5 py-4 md:px-7 md:py-5"><div><p className="text-xs font-bold uppercase tracking-widest text-slate-500">ACT � constituent contact</p><h2 className="mt-1 text-2xl font-semibold tracking-tight">Contact {displayName}</h2><p className="mt-2 text-sm leading-6 text-slate-400">You choose what to say and complete every action yourself. WeThePeople never sends messages or places calls for you.</p></div><button autoFocus type="button" onClick={() => setOpen(false)} className="grid min-h-11 min-w-11 place-content-center rounded-full bg-white/10" aria-label="Close ACT panel"><X className="h-5 w-5" /></button></header>
        <div data-testid="representative-contact-scroll" className="min-h-0 flex-1 touch-pan-y overflow-y-auto overscroll-contain px-5 pb-[calc(6rem+env(safe-area-inset-bottom))] pt-5 md:px-7 md:pb-7">
        {billContext && <section aria-label="Bill contact context" className="mt-5 rounded-2xl border border-sky-300/20 bg-sky-300/10 p-4"><p className="text-xs font-bold uppercase tracking-widest text-sky-200">Contacting this office about</p><p className="mt-1 font-semibold leading-6 text-white">{billContextLabel(billContext)}</p><p className="mt-1 text-xs leading-5 text-slate-300">From the {billContext.issueSlug.replaceAll('-', ' ')} issue guide � Bill ID {billContext.billId}</p><div className="mt-2 flex flex-wrap gap-4 text-xs font-bold"><Link className="text-sky-200 underline" to={`/politics/bill/${encodeURIComponent(billContext.billId)}`} target={openLinksInNewTab ? '_blank' : undefined} rel={openLinksInNewTab ? 'noreferrer' : undefined}>View bill</Link><Link className="text-sky-200 underline" to={`/issues/${encodeURIComponent(billContext.issueSlug)}#legislation`} target={openLinksInNewTab ? '_blank' : undefined} rel={openLinksInNewTab ? 'noreferrer' : undefined}>View issue guide</Link></div></section>}
        {loading && <p className="mt-6 text-slate-300">Loading verified public office information.</p>}
        {!billContext && activityContext && <section aria-label="Representative action context" className="mt-5 rounded-2xl border border-sky-300/20 bg-sky-300/10 p-4"><p className="text-xs font-bold uppercase tracking-widest text-sky-200">Contacting this office about</p><p className="mt-1 text-xs font-bold uppercase tracking-wider text-slate-400">{activityContext.label}</p><p className="mt-1 font-semibold leading-6 text-white">{activityContext.title}</p><div className="mt-2 flex flex-wrap gap-4 text-xs font-bold">{activityContext.path && <Link className="text-sky-200 underline" to={activityContext.path} target={openLinksInNewTab ? '_blank' : undefined} rel={openLinksInNewTab ? 'noreferrer' : undefined}>View update</Link>}<Link className="text-sky-200 underline" to={`/issues/${encodeURIComponent(issueSlug || 'legislation')}`} target={openLinksInNewTab ? '_blank' : undefined} rel={openLinksInNewTab ? 'noreferrer' : undefined}>View issue guide</Link></div></section>}
        {error && <p role="alert" className="mt-5 rounded-xl border border-rose-400/30 bg-rose-400/10 p-3 text-rose-200">{error}</p>}
        {options && <div className="mt-6 space-y-6">
          {officialActions.length > 0 && <section>
            <h3 className="font-bold">Contact the office online</h3>
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              {officialActions.map((item) => {
                const isMeetingRequest = item.office_type === 'meeting_request';
                const Icon = isMeetingRequest ? CalendarDays : Mail;
                const actionLabel = isMeetingRequest ? 'Request a meeting' : 'Send official message';
                return <a
                  key={item.id}
                  href={item.contact_url!}
                  target="_blank"
                  rel="noreferrer"
                  onClick={() => { if (isAuthenticated) void record('message', 'opened'); }}
                  className={isMeetingRequest
                    ? 'flex min-h-20 items-center justify-between gap-3 rounded-2xl border border-white/15 bg-white/[.035] p-4 font-bold outline-none transition hover:bg-white/[.075] focus-visible:ring-4 focus-visible:ring-slate-400/20'
                    : 'flex min-h-20 items-center justify-between gap-3 rounded-2xl border border-sky-300/30 bg-sky-300/10 p-4 font-bold text-sky-100 outline-none transition hover:bg-sky-300/15 focus-visible:ring-4 focus-visible:ring-sky-300/30'}
                >
                  <span className="flex items-center gap-3"><Icon className="h-5 w-5" />{actionLabel}</span>
                  <ExternalLink className="h-4 w-4 shrink-0" aria-hidden="true" />
                </a>;
              })}
            </div>
            <p className="mt-2 text-xs leading-5 text-slate-500">Official office pages open in a new tab. WeThePeople never submits a form for you.</p>
          </section>}
          {officialActions.length === 0 && <section>
            <h3 className="font-bold">Contact the office online</h3>
            <a
              href={options.fallback.official_directory.url}
              target="_blank"
              rel="noreferrer"
              className="mt-3 flex min-h-20 items-center justify-between gap-3 rounded-2xl border border-sky-300/30 bg-sky-300/10 p-4 font-bold text-sky-100 outline-none transition hover:bg-sky-300/15 focus-visible:ring-4 focus-visible:ring-sky-300/30"
            >
              <span className="flex items-center gap-3"><ExternalLink className="h-5 w-5" />{options.fallback.official_directory.label}</span>
              <ExternalLink className="h-4 w-4 shrink-0" aria-hidden="true" />
            </a>
            <p className="mt-2 text-xs leading-5 text-slate-500">Verified directory from {options.fallback.official_directory.publisher}.</p>
          </section>}
          <section><h3 className="font-bold">Call a public office</h3><div className="mt-3 grid gap-3 sm:grid-cols-2">
            {options.contacts.filter((item) => item.phone).map((item) => <a key={item.id} href={`tel:${item.phone}`} onClick={() => { if (isAuthenticated) void record('call', 'opened'); }} className="rounded-2xl border border-white/10 bg-white/[.035] p-4 outline-none focus-visible:ring-4 focus-visible:ring-slate-400/20"><span className="flex items-center gap-2 font-bold"><Phone className="h-4 w-4" />{item.label}</span><span className="mt-2 block text-lg text-slate-200">{item.phone}</span><span className="mt-1 block text-xs text-slate-500">Verified from {item.source.publisher}</span></a>)}
            <a href={`tel:${options.fallback.phone}`} onClick={() => { if (isAuthenticated) void record('call', 'opened'); }} className="rounded-2xl border border-white/10 bg-white/[.035] p-4 outline-none focus-visible:ring-4 focus-visible:ring-slate-400/20"><span className="flex items-center gap-2 font-bold"><Phone className="h-4 w-4" />{options.fallback.label}</span><span className="mt-2 block text-lg text-slate-200">{options.fallback.phone}</span><span className="mt-1 block text-xs text-slate-500">Official switchboard � ask for the office</span></a>
          </div></section>
          <section><label htmlFor={`act-message-${personId}`} className="font-bold">Prepare your message</label><textarea id={`act-message-${personId}`} rows={7} maxLength={5000} value={message} onChange={(event) => setMessage(event.target.value)} className="mt-3 w-full rounded-2xl border border-white/10 bg-black/20 p-4 leading-6 text-white outline-none focus-visible:ring-4 focus-visible:ring-slate-400/20" /><div className="mt-3 flex flex-wrap gap-2"><button type="button" onClick={() => void copyMessage()} className="inline-flex min-h-11 items-center gap-2 rounded-full bg-slate-200 px-5 py-2 font-bold text-slate-950"><Clipboard className="h-4 w-4" />Copy message</button></div><p className="mt-3 text-xs leading-5 text-slate-400">{options.message_policy.instructions}</p></section>
          <section className="rounded-2xl border border-white/10 bg-white/5 p-4"><h3 className="font-bold">Private action receipt</h3>{isAuthenticated ? <><p className="mt-1 text-sm text-slate-300">Receipts are private by default and never contain your message or call information.</p><button type="button" onClick={() => void record('message', 'user_confirmed_submitted')} className="mt-3 inline-flex min-h-11 items-center gap-2 rounded-full border border-white/20 px-4 py-2 font-bold"><Check className="h-4 w-4" />I submitted it myself</button></> : <p className="mt-1 text-sm text-slate-300"><Link className="font-bold text-slate-200 underline" to="/login" target={openLinksInNewTab ? '_blank' : undefined} rel={openLinksInNewTab ? 'noreferrer' : undefined}>Sign in</Link> if you want to save a private receipt. You can still call or copy without an account.</p>}</section>
          {notice && <p role="status" className="text-sm text-slate-300">{notice}</p>}
        </div>}
        </div>
      </section>
    </div>}
  </>;
}


