import { ExternalLink, Share2, Signature, UserPlus, Users } from 'lucide-react';
import { FormEvent, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';

import { createPetitionUpdate, decidePetitionOrganizerMembership, fetchPetition, joinPetitionOrganizers, setPetitionSignature, type PetitionStatus, type PublicPetition } from '../api/civic';
import { useAuth } from '../contexts/AuthContext';

const statusLabel: Record<string, string> = { open: 'Open for signatures', delivered: 'Delivered', response_received: 'Response received', won: 'Won', partially_won: 'Partially won', closed: 'Closed' };

export default function PetitionDetailPage() {
  const { petitionId } = useParams();
  const id = Number(petitionId);
  const { user } = useAuth();
  const [item, setItem] = useState<PublicPetition | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState('');
  const [update, setUpdate] = useState<{ kind: 'organizer_update' | 'delivery' | 'response' | 'outcome'; title: string; body: string; evidence_url: string; petition_status: PetitionStatus | '' }>({ kind: 'organizer_update', title: '', body: '', evidence_url: '', petition_status: '' });

  const load = () => { if (!Number.isInteger(id)) return; setError(''); fetchPetition(id).then(setItem).catch((reason) => setError(reason instanceof Error ? reason.message : 'Petition could not be loaded.')); };
  useEffect(load, [id]);

  const toggleSignature = async () => {
    if (!item) return;
    if (!user) { window.location.href = `/login?next=${encodeURIComponent(window.location.pathname)}`; return; }
    setBusy('signature'); setError(''); setNotice('');
    try { await setPetitionSignature(item.id, !item.viewer_signed); setNotice(item.viewer_signed ? 'Your signature was withdrawn.' : 'You signed this petition.'); load(); }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Your signature could not be saved.'); }
    finally { setBusy(''); }
  };
  const organize = async () => {
    if (!item) return;
    if (!user) { window.location.href = `/login?next=${encodeURIComponent(window.location.pathname)}`; return; }
    setBusy('organize'); setError('');
    try { await joinPetitionOrganizers(item.id); setNotice('Your request to join the organizing team was sent.'); load(); }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Organizer request could not be sent.'); }
    finally { setBusy(''); }
  };
  const share = async () => {
    const data = { title: item?.title || 'Community petition', text: item?.summary || '', url: window.location.href };
    if (navigator.share) await navigator.share(data).catch(() => undefined);
    else { await navigator.clipboard.writeText(window.location.href); setNotice('Petition link copied.'); }
  };
  const decideOrganizer = async (userId: number, status: 'active' | 'declined' | 'removed') => {
    if (!item) return;
    setBusy(`organizer-${userId}`); setError(''); setNotice('');
    try {
      await decidePetitionOrganizerMembership(item.id, userId, status);
      setNotice(status === 'active' ? 'Organizer approved.' : status === 'declined' ? 'Organizer request declined.' : 'Organizer removed.');
      load();
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Organizer request could not be updated.'); }
    finally { setBusy(''); }
  };
  const postUpdate = async (event: FormEvent) => {
    event.preventDefault(); if (!item) return; setBusy('update'); setError('');
    try { await createPetitionUpdate(item.id, { kind: update.kind, title: update.title, body: update.body, ...(update.evidence_url ? { evidence_url: update.evidence_url } : {}), ...(update.petition_status ? { petition_status: update.petition_status } : {}) }); setUpdate({ kind: 'organizer_update', title: '', body: '', evidence_url: '', petition_status: '' }); setNotice('Petition update published.'); load(); }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Update could not be published.'); }
    finally { setBusy(''); }
  };

  if (error && !item) return <main className="min-h-screen bg-[var(--color-bg)] p-8 text-[var(--color-text-1)]"><p role="alert" className="mx-auto max-w-3xl rounded-xl border border-red-400/30 bg-red-400/10 p-4 text-red-200">{error}</p></main>;
  if (!item) return <main className="min-h-screen bg-[var(--color-bg)] p-8 text-[var(--color-text-2)]">Loading petition.</main>;
  const progress = Math.min(100, Math.round((item.signature_count / item.signature_goal) * 100));

  return <main className="min-h-screen bg-[var(--color-bg)] px-4 pb-28 pt-8 text-[var(--color-text-1)] sm:px-8 sm:pt-12">
    <div className="mx-auto max-w-5xl">
      <Link className="text-sm font-bold text-[var(--color-accent-text)] hover:underline" to="/act/petitions"> All petitions</Link>
      <header className="mt-6 rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-6 shadow-xl shadow-black/25 sm:p-9">
        <div className="flex flex-wrap items-center justify-between gap-3 text-xs font-black uppercase tracking-[0.12em]"><span className="rounded-full bg-[var(--color-accent-dim)] px-3 py-1.5 text-[var(--color-accent-text)]">{item.moderation_status === 'pending' ? 'Awaiting review' : statusLabel[item.status]}</span><span className="text-[var(--color-text-3)]">{item.scope}{item.geography ? ` � ${item.geography}` : ''}</span></div>
        <h1 className="mt-5 text-3xl font-black leading-tight sm:text-5xl">{item.title}</h1>
        <p className="mt-5 text-lg leading-8 text-[var(--color-text-2)]">{item.summary}</p>
        <dl className="mt-6 grid gap-4 rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] p-4 sm:grid-cols-2"><div><dt className="text-xs font-bold uppercase tracking-wider text-[var(--color-text-3)]">Petitioning</dt><dd className="mt-1 font-bold">{item.target_name}</dd></div><div><dt className="text-xs font-bold uppercase tracking-wider text-[var(--color-text-3)]">Started by</dt><dd className="mt-1 font-bold">{item.organizer.display_name}</dd></div></dl>
        <div className="mt-6 h-3 overflow-hidden rounded-full bg-[var(--color-surface-2)]" aria-label={`${progress}% of signature goal`}><div className="h-full rounded-full bg-[var(--color-accent)]" style={{ width: `${progress}%` }} /></div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3"><span className="inline-flex items-center gap-2 text-lg font-black"><Signature className="h-5 w-5 text-[var(--color-accent-text)]" />{item.signature_count.toLocaleString()} signed</span><span className="text-[var(--color-text-2)]">Goal: {item.signature_goal.toLocaleString()}</span></div>
        <div className="mt-6 grid gap-3 sm:grid-cols-3"><button disabled={busy === 'signature' || item.status !== 'open' || item.moderation_status !== 'published'} onClick={toggleSignature} className={`min-h-12 rounded-xl px-4 font-black disabled:opacity-50 ${item.viewer_signed ? 'border border-[var(--color-accent)] text-[var(--color-accent-text)]' : 'bg-[var(--color-accent)] text-black'}`}>{item.viewer_signed ? 'Withdraw signature' : item.moderation_status === 'pending' ? 'Signatures open after review' : 'Sign petition'}</button><button disabled={busy === 'organize' || item.moderation_status !== 'published' || item.viewer_organizer_status === 'pending' || item.viewer_can_manage} onClick={organize} className="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl border border-[var(--color-border-hover)] font-bold disabled:opacity-50"><UserPlus className="h-4 w-4" />{item.viewer_organizer_status === 'pending' ? 'Organizer request pending' : item.viewer_can_manage ? 'You organize this' : 'Join organizers'}</button><button onClick={share} className="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl border border-[var(--color-border-hover)] font-bold"><Share2 className="h-4 w-4" />Share</button></div>
        {notice && <p role="status" className="mt-4 rounded-lg bg-emerald-400/10 p-3 text-sm font-semibold text-emerald-200">{notice}</p>}
        {error && <p role="alert" className="mt-4 rounded-lg bg-red-400/10 p-3 text-sm text-red-200">{error}</p>}
        <p className="mt-5 text-xs leading-5 text-[var(--color-text-3)]">{item.signature_policy.notice} Signer identities are private by default.</p>
      </header>

      <div className="mt-8 grid gap-8 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="space-y-8"><section className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-6"><h2 className="text-2xl font-black">The action requested</h2><p className="mt-4 whitespace-pre-wrap leading-8 text-[var(--color-text-1)]">{item.requested_action}</p></section><section className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-6"><h2 className="text-2xl font-black">Why this matters</h2><p className="mt-4 whitespace-pre-wrap leading-8 text-[var(--color-text-2)]">{item.description}</p></section>
          <section className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-6"><div className="flex items-center gap-2"><Users className="h-5 w-5 text-[var(--color-accent-text)]" /><h2 className="text-2xl font-black">Organizer updates</h2></div>{item.updates?.length ? <div className="mt-5 space-y-4">{item.updates.map((entry) => <article key={entry.id} className="border-l-2 border-[var(--color-accent)] pl-4"><p className="text-xs font-bold uppercase tracking-wider text-[var(--color-accent-text)]">{entry.kind.replaceAll('_', ' ')}</p><h3 className="mt-1 text-lg font-bold">{entry.title}</h3><p className="mt-2 whitespace-pre-wrap leading-7 text-[var(--color-text-2)]">{entry.body}</p>{entry.evidence_url && <a href={entry.evidence_url} target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 text-sm font-bold text-[var(--color-accent-text)]">Evidence <ExternalLink className="h-3.5 w-3.5" /></a>}</article>)}</div> : <p className="mt-4 text-[var(--color-text-2)]">No updates have been posted yet.</p>}</section>
          {item.viewer_can_manage_organizers && <section className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-6"><h2 className="text-xl font-black">Organizing team</h2>{item.organizer_memberships?.length ? <div className="mt-4 space-y-3">{item.organizer_memberships.map((member) => <div key={member.user_id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--color-border)] p-4"><div><p className="font-bold">{member.display_name}</p><p className="mt-1 text-xs uppercase tracking-wider text-[var(--color-text-2)]">{member.status}</p></div><div className="flex gap-2">{member.status === 'pending' ? <><button type="button" disabled={busy === `organizer-${member.user_id}`} onClick={() => decideOrganizer(member.user_id, 'active')} className="min-h-10 rounded-lg bg-emerald-400 px-3 font-bold text-black disabled:opacity-50">Approve</button><button type="button" disabled={busy === `organizer-${member.user_id}`} onClick={() => decideOrganizer(member.user_id, 'declined')} className="min-h-10 rounded-lg border border-rose-400/50 px-3 font-bold text-rose-200 disabled:opacity-50">Decline</button></> : <button type="button" disabled={busy === `organizer-${member.user_id}`} onClick={() => decideOrganizer(member.user_id, 'removed')} className="min-h-10 rounded-lg border border-rose-400/50 px-3 font-bold text-rose-200 disabled:opacity-50">Remove</button>}</div></div>)}</div> : <p className="mt-3 text-[var(--color-text-2)]">No organizer requests yet.</p>}</section>}
          {item.viewer_can_manage && <form onSubmit={postUpdate} className="rounded-2xl border border-emerald-400/25 bg-emerald-400/[0.06] p-6"><h2 className="text-xl font-black">Post an organizer update</h2><div className="mt-4 grid gap-4"><select value={update.kind} onChange={(e) => setUpdate((current) => ({ ...current, kind: e.target.value as typeof current.kind }))} className="min-h-11 rounded-lg border border-[var(--color-border-hover)] bg-[var(--color-surface)] px-3"><option value="organizer_update">Organizer update</option><option value="delivery">Delivery record</option><option value="response">Target response</option><option value="outcome">Outcome</option></select><input required minLength={5} maxLength={180} value={update.title} onChange={(e) => setUpdate((current) => ({ ...current, title: e.target.value }))} className="min-h-11 rounded-lg border border-[var(--color-border-hover)] bg-[var(--color-surface)] px-3" placeholder="Update title" /><textarea required minLength={20} maxLength={10000} value={update.body} onChange={(e) => setUpdate((current) => ({ ...current, body: e.target.value }))} className="min-h-28 rounded-lg border border-[var(--color-border-hover)] bg-[var(--color-surface)] p-3" placeholder="What happened?" /><input type="url" value={update.evidence_url} onChange={(e) => setUpdate((current) => ({ ...current, evidence_url: e.target.value }))} className="min-h-11 rounded-lg border border-[var(--color-border-hover)] bg-[var(--color-surface)] px-3" placeholder="Evidence link (optional)" /><select value={update.petition_status} onChange={(e) => setUpdate((current) => ({ ...current, petition_status: e.target.value as PetitionStatus | '' }))} className="min-h-11 rounded-lg border border-[var(--color-border-hover)] bg-[var(--color-surface)] px-3"><option value="">Keep current status</option><option value="delivered">Delivered</option><option value="response_received">Response received</option><option value="won">Won</option><option value="partially_won">Partially won</option><option value="closed">Closed</option></select><button disabled={busy === 'update'} className="min-h-11 rounded-lg bg-emerald-400 px-4 font-black text-black disabled:opacity-50">Publish update</button></div></form>}
        </div>
        <aside className="space-y-4"><section className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-5"><h2 className="font-black">Petition details</h2><dl className="mt-4 grid gap-3 text-sm"><div><dt className="text-[var(--color-text-3)]">Organizers</dt><dd className="font-bold">{item.organizer_count}</dd></div><div><dt className="text-[var(--color-text-3)]">Deadline</dt><dd className="font-bold">{item.deadline || 'No deadline'}</dd></div><div><dt className="text-[var(--color-text-3)]">Agenda</dt><dd className="font-bold">{item.issue_slug?.replaceAll('-', ' ') || 'General civic action'}</dd></div></dl>{item.target_url && <a className="mt-5 inline-flex items-center gap-2 text-sm font-bold text-[var(--color-accent-text)]" href={item.target_url} target="_blank" rel="noreferrer">Target's official page <ExternalLink className="h-4 w-4" /></a>}{item.video_url && <a className="mt-3 inline-flex items-center gap-2 text-sm font-bold text-[var(--color-accent-text)]" href={item.video_url} target="_blank" rel="noreferrer">Supporting video <ExternalLink className="h-4 w-4" /></a>}</section></aside>
      </div>
    </div>
  </main>;
}
