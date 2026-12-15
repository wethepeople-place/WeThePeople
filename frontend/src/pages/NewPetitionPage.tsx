import { FormEvent, ReactElement, useEffect, useState } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';

import { createPetition, type PetitionCreateInput } from '../api/civic';
import { fetchIssueAgenda, type AgendaTopic } from '../api/issues';
import { useAuth } from '../contexts/AuthContext';

const empty: PetitionCreateInput = {
  title: '', summary: '', description: '', requested_action: '', target_name: '',
  target_kind: 'official', scope: 'local', signature_goal: 100,
};

export default function NewPetitionPage() {
  const { user, loading: authLoading } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState<PetitionCreateInput>(empty);
  const [topics, setTopics] = useState<AgendaTopic[]>([]);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  useEffect(() => { fetchIssueAgenda().then((result) => setTopics(result.items)).catch(() => setTopics([])); }, []);

  if (authLoading) return <main className="min-h-screen bg-[#070B14] p-8 text-white">Checking your account.</main>;
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent('/act/petitions/new')}`} replace />;

  const set = <K extends keyof PetitionCreateInput>(key: K, value: PetitionCreateInput[K]) => setForm((current) => ({ ...current, [key]: value }));
  const submit = async (event: FormEvent) => {
    event.preventDefault(); setSaving(true); setError('');
    try {
      const payload = Object.fromEntries(Object.entries(form).filter(([, value]) => value !== '')) as PetitionCreateInput;
      const result = await createPetition(payload);
      navigate(`/act/petitions/${result.id}`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'The petition could not be submitted.'); }
    finally { setSaving(false); }
  };

  return <main className="min-h-screen bg-[#070B14] px-4 py-10 text-white sm:px-8">
    <div className="mx-auto max-w-3xl">
      <Link className="text-sm font-bold text-[#F2B84B] hover:underline" to="/act/petitions"> All petitions</Link>
      <h1 className="mt-5 text-4xl font-black">Propose a petition</h1>
      <p className="mt-3 leading-7 text-[#A8B4C7]">Ask one target for one clear action. Petitions are reviewed before signatures open.</p>
      {!user.email_verified && <p role="alert" className="mt-6 rounded-xl border border-amber-400/30 bg-amber-400/10 p-4 text-amber-100">Verify your email from Profile before submitting a petition.</p>}
      {error && <p role="alert" className="mt-6 rounded-xl border border-red-400/30 bg-red-400/10 p-4 text-red-200">{error}</p>}
      <form onSubmit={submit} className="mt-8 grid gap-6">
        <Field label="Petition title" help="State the result you want."><input required minLength={10} maxLength={180} value={form.title} onChange={(e) => set('title', e.target.value)} /></Field>
        <Field label="Short summary" help="Explain the petition in one or two sentences."><textarea required minLength={20} maxLength={500} value={form.summary} onChange={(e) => set('summary', e.target.value)} /></Field>
        <Field label="Who are you petitioning?"><input required minLength={2} maxLength={200} value={form.target_name} onChange={(e) => set('target_name', e.target.value)} placeholder="Mayor, agency, legislature, company, or institution" /></Field>
        <div className="grid gap-5 sm:grid-cols-2"><Field label="Target type"><select value={form.target_kind} onChange={(e) => set('target_kind', e.target.value as PetitionCreateInput['target_kind'])}><option value="official">Elected official</option><option value="agency">Government agency</option><option value="government_body">Government body</option><option value="institution">Institution</option><option value="company">Company</option><option value="other">Other</option></select></Field><Field label="Geographic scope"><select value={form.scope} onChange={(e) => set('scope', e.target.value as PetitionCreateInput['scope'])}><option value="local">Local</option><option value="state">State</option><option value="federal">Federal</option><option value="national">National</option></select></Field></div>
        <Field label="Exact action requested" help="Make the demand specific enough to know whether it happened."><textarea required minLength={20} maxLength={5000} value={form.requested_action} onChange={(e) => set('requested_action', e.target.value)} /></Field>
        <Field label="Why this matters" help="Provide context, evidence, and who is affected."><textarea required minLength={50} maxLength={20000} className="min-h-40" value={form.description} onChange={(e) => set('description', e.target.value)} /></Field>
        <div className="grid gap-5 sm:grid-cols-2"><Field label="Agenda topic"><select value={form.issue_slug || ''} onChange={(e) => set('issue_slug', e.target.value)}><option value="">Choose a topic</option>{topics.map((topic) => <option key={topic.slug} value={topic.slug}>{topic.title}</option>)}</select></Field><Field label="Place or district"><input maxLength={120} value={form.geography || ''} onChange={(e) => set('geography', e.target.value)} placeholder="Baltimore County, Maryland" /></Field></div>
        <div className="grid gap-5 sm:grid-cols-2"><Field label="Signature goal"><input required type="number" min={10} max={10000000} value={form.signature_goal} onChange={(e) => set('signature_goal', Number(e.target.value))} /></Field><Field label="Deadline (optional)"><input type="date" value={form.deadline || ''} onChange={(e) => set('deadline', e.target.value)} /></Field></div>
        <Field label="Target's official page (optional)"><input type="url" maxLength={500} value={form.target_url || ''} onChange={(e) => set('target_url', e.target.value)} placeholder="https://." /></Field>
        <Field label="Supporting video link (optional)"><input type="url" maxLength={500} value={form.video_url || ''} onChange={(e) => set('video_url', e.target.value)} placeholder="https://." /></Field>
        <label className="flex items-start gap-3 rounded-xl border border-[#34435C] bg-[#0D1626] p-4 text-sm leading-6 text-[#B9C4D5]"><input required type="checkbox" className="mt-1 h-4 w-4" /><span>I confirm the petition is accurate to the best of my knowledge, requests lawful civic action, and will not be represented as an official ballot or election filing petition.</span></label>
        <button disabled={saving || !user.email_verified} className="min-h-12 rounded-xl bg-[#F2B84B] px-5 font-black text-[#070B14] disabled:cursor-not-allowed disabled:opacity-50">{saving ? 'Submitting.' : 'Submit for review'}</button>
      </form>
    </div>
  </main>;
}

function Field({ label, help, children }: { label: string; help?: string; children: ReactElement }) {
  return <label className="block text-sm font-bold text-white">{label}{help && <span className="mt-1 block font-normal leading-5 text-[#8998AE]">{help}</span>}<span className="mt-2 block [&_input]:min-h-12 [&_input]:w-full [&_input]:rounded-xl [&_input]:border [&_input]:border-[#34435C] [&_input]:bg-[#0D1626] [&_input]:px-4 [&_textarea]:min-h-28 [&_textarea]:w-full [&_textarea]:rounded-xl [&_textarea]:border [&_textarea]:border-[#34435C] [&_textarea]:bg-[#0D1626] [&_textarea]:p-4 [&_select]:min-h-12 [&_select]:w-full [&_select]:rounded-xl [&_select]:border [&_select]:border-[#34435C] [&_select]:bg-[#0D1626] [&_select]:px-4">{children}</span></label>;
}
