import { FormEvent, ReactElement, useEffect, useState } from 'react';
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom';

import {
  analyzePetitionIdea,
  createPetition,
  type PetitionClarification,
  type PetitionCreateInput,
  type PetitionIdeaAnalysis,
} from '../api/civic';
import { fetchIssueAgenda, type AgendaTopic } from '../api/issues';
import { useAuth } from '../contexts/AuthContext';
import {
  buildPetitionGuideDraft,
  guideAnswersFromAnalysis,
  type PetitionAudience,
  type PetitionDecisionMaker,
  type PetitionGuideAnswers,
  type PetitionGuideScope,
  type PetitionReason,
  type PetitionTone,
} from '../lib/petitionGuide';
import { newPetitionPath, petitionSearchFromParams, petitionSearchPath } from '../lib/petitionSearch';

const empty: PetitionCreateInput = {
  title: '', summary: '', description: '', requested_action: '', target_name: '',
  target_kind: 'official', scope: 'local', signature_goal: 100,
};

const initialGuide: PetitionGuideAnswers = {
  idea: '',
  scope: 'federal',
  decisionMakers: ['unsure'],
  primaryDecisionMaker: 'unsure',
  audiences: ['everyone'],
  reasons: ['community'],
  tone: 'respectful',
};

const scopeOptions: Array<{ value: PetitionGuideScope; label: string; detail: string }> = [
  { value: 'local', label: 'Local', detail: 'City or county' },
  { value: 'state', label: 'State', detail: 'One state' },
  { value: 'federal', label: 'Federal', detail: 'Congress or an agency' },
  { value: 'national', label: 'National', detail: 'Nationwide organization' },
];

const decisionOptions: Array<{ value: PetitionDecisionMaker; label: string }> = [
  { value: 'lawmakers', label: 'Lawmakers' },
  { value: 'agency', label: 'Government agency' },
  { value: 'local_officials', label: 'Local officials' },
  { value: 'organization', label: 'Company or institution' },
  { value: 'unsure', label: 'I\'m not sure' },
];

const audienceOptions: Array<{ value: PetitionAudience; label: string }> = [
  { value: 'everyone', label: 'Everyone' },
  { value: 'workers', label: 'Workers and businesses' },
  { value: 'families', label: 'Families' },
  { value: 'young_people', label: 'Young people' },
  { value: 'patients', label: 'Patients and caregivers' },
  { value: 'local_community', label: 'A local community' },
];

const reasonOptions: Array<{ value: PetitionReason; label: string }> = [
  { value: 'fairness', label: 'Fairness' },
  { value: 'jobs', label: 'Jobs and economy' },
  { value: 'health', label: 'Health and safety' },
  { value: 'rights', label: 'Rights and freedom' },
  { value: 'environment', label: 'Environment' },
  { value: 'community', label: 'Community impact' },
];

const toneOptions: Array<{ value: PetitionTone; label: string }> = [
  { value: 'respectful', label: 'Respectful' },
  { value: 'urgent', label: 'Urgent' },
  { value: 'firm', label: 'Firm' },
];

export default function NewPetitionPage() {
  const { user, loading: authLoading } = useAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const petitionContext = petitionSearchFromParams(searchParams);
  const emptyWithTopic: PetitionCreateInput = { ...empty, ...(petitionContext.topicSlug ? { issue_slug: petitionContext.topicSlug } : {}) };
  const [mode, setMode] = useState<'idea' | 'suggestions' | 'review' | 'manual'>('idea');
  const [guide, setGuide] = useState<PetitionGuideAnswers>(initialGuide);
  const [analysis, setAnalysis] = useState<PetitionIdeaAnalysis | null>(null);
  const [clarificationAnswers, setClarificationAnswers] = useState<Record<number, string>>({});
  const [form, setForm] = useState<PetitionCreateInput>(emptyWithTopic);
  const [targetExplanation, setTargetExplanation] = useState('');
  const [topics, setTopics] = useState<AgendaTopic[]>([]);
  const [error, setError] = useState('');
  const [analyzing, setAnalyzing] = useState(false);
  const [saving, setSaving] = useState(false);
  useEffect(() => { fetchIssueAgenda().then((result) => setTopics(result.items)).catch(() => setTopics([])); }, []);

  if (authLoading) return <main className="modern-theme-page min-h-screen bg-[#070B14] p-8 text-white">Checking your account.</main>;
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent(newPetitionPath(petitionContext.topicSlug, petitionContext.query))}`} replace />;

  const set = <K extends keyof PetitionCreateInput>(key: K, value: PetitionCreateInput[K]) => setForm((current) => ({ ...current, [key]: value }));
  const choose = <K extends keyof PetitionGuideAnswers>(key: K, value: PetitionGuideAnswers[K]) => setGuide((current) => ({ ...current, [key]: value }));
  const toggleMany = <T extends string>(values: T[], value: T, fallback: T, exclusiveFallback = false) => {
    if (exclusiveFallback && value === fallback) return [fallback];
    const selectable = exclusiveFallback ? values.filter((item) => item !== fallback) : values;
    if (selectable.includes(value)) {
      const next = selectable.filter((item) => item !== value);
      return next.length > 0 ? next : [fallback];
    }
    return selectable.length >= 3 ? values : [...selectable, value];
  };
  const toggleDecisionMaker = (value: PetitionDecisionMaker) => {
    setGuide((current) => {
      if (value === 'unsure') return { ...current, decisionMakers: ['unsure'], primaryDecisionMaker: 'unsure' };
      const withoutUnsure = current.decisionMakers.filter((item) => item !== 'unsure');
      const decisionMakers = withoutUnsure.includes(value)
        ? withoutUnsure.filter((item) => item !== value)
        : withoutUnsure.length >= 3 ? withoutUnsure : [...withoutUnsure, value];
      const next = decisionMakers.length > 0 ? decisionMakers : ['unsure' as PetitionDecisionMaker];
      const primaryDecisionMaker = next.includes(current.primaryDecisionMaker) ? current.primaryDecisionMaker : next[0];
      return { ...current, decisionMakers: next, primaryDecisionMaker };
    });
  };
  const analyzeIdea = async (includeClarifications = false) => {
    const idea = guide.idea.trim();
    if (idea.length < 10) {
      setError('Give Civic Guide a little more detail so it can analyze the idea.');
      return;
    }
    const clarifications: PetitionClarification[] = includeClarifications && analysis
      ? analysis.clarification_questions.map((question, index) => ({ question, answer: (clarificationAnswers[index] || '').trim() })).filter((item) => item.answer)
      : [];
    setAnalyzing(true);
    setError('');
    try {
      const result = await analyzePetitionIdea(idea, clarifications);
      setGuide(guideAnswersFromAnalysis(idea, result));
      setAnalysis(result);
      setClarificationAnswers({});
      setMode('suggestions');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Civic Guide could not analyze the idea. Please try again.');
    } finally {
      setAnalyzing(false);
    }
  };
  const buildDraft = () => {
    if (guide.idea.trim().length < 10) {
      setError('Give Civic Guide a little more detail in the title so it can build a useful petition.');
      return;
    }
    const draft = buildPetitionGuideDraft(guide);
    const { targetExplanation: explanation, ...petition } = draft;
    setForm({ ...empty, ...petition, ...(petitionContext.topicSlug ? { issue_slug: petitionContext.topicSlug } : {}) });
    setTargetExplanation(explanation);
    setError('');
    setMode('review');
  };
  const writeManually = () => {
    setForm(emptyWithTopic);
    setTargetExplanation('');
    setAnalysis(null);
    setClarificationAnswers({});
    setError('');
    setMode('manual');
  };
  const submit = async (event: FormEvent) => {
    event.preventDefault(); setSaving(true); setError('');
    try {
      const payload = Object.fromEntries(Object.entries(form).filter(([, value]) => value !== '')) as PetitionCreateInput;
      const result = await createPetition(payload);
      navigate(`/act/petitions/${result.id}`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'The petition could not be submitted.'); }
    finally { setSaving(false); }
  };

  return <main className="modern-theme-page min-h-screen bg-[#070B14] px-4 py-10 text-white sm:px-8">
    <div className="mx-auto max-w-4xl">
      <Link className="text-sm font-bold text-[#F2B84B] hover:underline" to={petitionSearchPath(petitionContext.topicSlug, petitionContext.query)}>← All petitions</Link>
      <div className="mt-5 flex flex-wrap items-center gap-3">
        <h1 className="text-4xl font-black">Propose a petition</h1>
        <span className="rounded-full border border-[#F2B84B]/40 bg-[#F2B84B]/10 px-3 py-1 text-xs font-black uppercase tracking-wide text-[#F2B84B]">Civic Guide AI</span>
      </div>
      <p className="mt-3 max-w-2xl leading-7 text-[#A8B4C7]">Start with one rough idea. Civic Guide will suggest who should receive it and write a complete draft. You review every word before anything is submitted.</p>

      <ol className="mt-6 grid gap-2 text-sm sm:grid-cols-3" aria-label="Petition creation steps">
        <Step number="1" label="Tell us the idea" active={mode === 'idea'} />
        <Step number="2" label="AI suggestions" active={mode === 'suggestions'} />
        <Step number="3" label="Review and submit" active={mode === 'review' || mode === 'manual'} />
      </ol>

      {!user.email_verified && <p role="alert" className="mt-6 rounded-xl border border-amber-400/30 bg-amber-400/10 p-4 text-amber-100">You can build and review a draft now. Verify your email from Profile before submitting it for moderation.</p>}
      {error && <p role="alert" className="mt-6 rounded-xl border border-red-400/30 bg-red-400/10 p-4 text-red-200">{error}</p>}

      {mode === 'idea' ? <section className="mt-8 rounded-2xl border border-[#34435C] bg-[#0D1626] p-5 shadow-2xl sm:p-7" aria-labelledby="civic-guide-title">
        <div className="flex items-start gap-4">
          <div className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-[#F2B84B] text-xl text-[#070B14]" aria-hidden="true">?</div>
          <div><h2 id="civic-guide-title" className="text-2xl font-black">What should change?</h2><p className="mt-1 text-sm leading-6 text-[#A8B4C7]">A rough idea is enough. Civic Guide will analyze it and suggest the choices you may not know.</p></div>
        </div>
        <label className="mt-6 block text-sm font-bold">Petition idea
          <input autoFocus minLength={10} maxLength={180} value={guide.idea} onChange={(event) => choose('idea', event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter' && !analyzing) { event.preventDefault(); void analyzeIdea(); } }} placeholder="Example: immediate reversal of the hemp ban" className="mt-2 min-h-14 w-full rounded-xl border border-[#52627B] bg-[#070B14] px-4 text-base outline-none focus:border-[#F2B84B]" />
        </label>
        <p className="mt-3 text-xs leading-5 text-[#8998AE]">The AI makes preliminary suggestions only. You approve or change every choice before it writes the petition.</p>
        <div className="mt-7 flex flex-col gap-3 sm:flex-row">
          <button type="button" onClick={() => void analyzeIdea()} disabled={analyzing || guide.idea.trim().length < 10} className="min-h-13 flex-1 rounded-xl bg-[#F2B84B] px-5 font-black text-[#070B14] disabled:cursor-not-allowed disabled:opacity-40">{analyzing ? 'Analyzing your idea.' : 'Analyze my idea'}</button>
          <button type="button" onClick={writeManually} className="min-h-13 rounded-xl border border-[#52627B] px-5 font-bold text-[#D8E0EC] hover:border-[#F2B84B]">I prefer to write it myself</button>
        </div>
      </section> : mode === 'suggestions' ? <section className="mt-8 rounded-2xl border border-[#34435C] bg-[#0D1626] p-5 shadow-2xl sm:p-7" aria-labelledby="civic-guide-suggestions">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div><h2 id="civic-guide-suggestions" className="text-2xl font-black">Review the AI suggestions</h2><p className="mt-1 text-sm leading-6 text-[#A8B4C7]">Civic Guide made preliminary choices. Tap anything you want to change.</p></div>
          {analysis && <span className={`rounded-full border px-3 py-1 text-xs font-black uppercase tracking-wide ${analysis.confidence === 'high' ? 'border-emerald-400/40 bg-emerald-400/10 text-emerald-200' : analysis.confidence === 'medium' ? 'border-amber-300/40 bg-amber-300/10 text-amber-100' : 'border-orange-400/40 bg-orange-400/10 text-orange-100'}`}>{analysis.confidence} confidence</span>}
        </div>
        {analysis && <div className={`mt-5 rounded-xl border p-4 ${analysis.source === 'ai' ? 'border-blue-400/25 bg-blue-400/10' : 'border-amber-400/30 bg-amber-400/10'}`}>
          <p className="text-sm font-black">{analysis.source === 'ai' ? 'Why Civic Guide selected these' : 'AI was temporarily unavailable'}</p>
          <p className="mt-2 text-sm leading-6 text-[#C8D2E1]">{analysis.rationale}</p>
          {analysis.source === 'fallback' && <p className="mt-2 text-xs leading-5 text-amber-100">These are conservative starter choices, not AI conclusions. Please check them carefully.</p>}
        </div>}

        {analysis && analysis.clarification_questions.length > 0 && <div className="mt-5 rounded-xl border border-[#F2B84B]/35 bg-[#F2B84B]/10 p-4">
          <h3 className="font-black text-[#F7CC78]">A little more information would improve the suggestions</h3>
          <div className="mt-4 grid gap-4">{analysis.clarification_questions.map((question, index) => <label key={question} className="text-sm font-bold">{question}
            <input value={clarificationAnswers[index] || ''} onChange={(event) => setClarificationAnswers((current) => ({ ...current, [index]: event.target.value }))} maxLength={500} placeholder="Type what you know, or leave it blank" className="mt-2 min-h-12 w-full rounded-xl border border-[#52627B] bg-[#070B14] px-4 font-normal outline-none focus:border-[#F2B84B]" />
          </label>)}</div>
          <button type="button" onClick={() => void analyzeIdea(true)} disabled={analyzing || !Object.values(clarificationAnswers).some((answer) => answer.trim())} className="mt-4 min-h-11 rounded-xl border border-[#F2B84B]/60 px-4 text-sm font-black text-[#F7CC78] disabled:cursor-not-allowed disabled:opacity-40">{analyzing ? 'Re-analyzing.' : 'Update suggestions with my answers'}</button>
        </div>}

        <GuideQuestion number="1" title="How broad is the change?">
          <ChoiceGroup value={guide.scope} options={scopeOptions} onChange={(value) => choose('scope', value)} />
        </GuideQuestion>
        {(guide.scope === 'local' || guide.scope === 'state') && <label className="mt-5 block text-sm font-bold">Which place? <span className="font-normal text-[#8998AE]">(recommended)</span>
          <input maxLength={120} value={guide.geography || ''} onChange={(event) => choose('geography', event.target.value)} placeholder="Example: Maryland or Baltimore County, Maryland" className="mt-2 min-h-12 w-full rounded-xl border border-[#52627B] bg-[#070B14] px-4 outline-none focus:border-[#F2B84B]" />
        </label>}
        <label className="mt-5 block text-sm font-bold">Suggested agenda topic
          <select value={guide.issueSlug || ''} onChange={(event) => choose('issueSlug', event.target.value || undefined)} className="mt-2 min-h-12 w-full rounded-xl border border-[#52627B] bg-[#070B14] px-4 outline-none focus:border-[#F2B84B]">
            <option value="">Choose a topic</option>
            {topics.map((topic) => <option key={topic.slug} value={topic.slug}>{topic.title}</option>)}
          </select>
        </label>
        <GuideQuestion number="2" title="Who probably has the power to change it?" help="Pick all that apply, up to three.">
          <MultiChoiceGroup values={guide.decisionMakers} options={decisionOptions} alwaysEnabledValues={['unsure']} onChange={toggleDecisionMaker} />
        </GuideQuestion>
        {guide.decisionMakers.length > 1 && <div className="mt-4 rounded-xl border border-[#34435C] bg-[#070B14] p-4">
          <p className="text-sm font-black">Who is the primary recipient?</p>
          <p className="mt-1 text-xs leading-5 text-[#8998AE]">The petition stays focused on one main target. The others will be included as supporting decision-makers.</p>
          <div className="mt-3"><ChoiceGroup value={guide.primaryDecisionMaker} options={decisionOptions.filter((option) => guide.decisionMakers.includes(option.value))} onChange={(value) => choose('primaryDecisionMaker', value)} /></div>
        </div>}
        <GuideQuestion number="3" title="Who is affected?" help="Pick all that apply, up to three.">
          <MultiChoiceGroup values={guide.audiences} options={audienceOptions} alwaysEnabledValues={['everyone']} onChange={(value) => choose('audiences', toggleMany(guide.audiences, value, 'everyone', true))} />
        </GuideQuestion>
        <GuideQuestion number="4" title="What are the strongest reasons?" help="Pick all that apply, up to three.">
          <MultiChoiceGroup values={guide.reasons} options={reasonOptions} onChange={(value) => choose('reasons', toggleMany(guide.reasons, value, 'community'))} />
        </GuideQuestion>
        <GuideQuestion number="5" title="How should it sound?">
          <ChoiceGroup value={guide.tone} options={toneOptions} onChange={(value) => choose('tone', value)} />
        </GuideQuestion>

        <div className="mt-8 flex flex-col gap-3 sm:flex-row">
          <button type="button" onClick={buildDraft} disabled={guide.idea.trim().length < 10} className="min-h-13 flex-1 rounded-xl bg-[#F2B84B] px-5 font-black text-[#070B14] disabled:cursor-not-allowed disabled:opacity-40">Use these choices and build my petition</button>
          <button type="button" onClick={() => { setMode('idea'); setError(''); }} className="min-h-13 rounded-xl border border-[#52627B] px-5 font-bold text-[#D8E0EC] hover:border-[#F2B84B]">Change the idea</button>
          <button type="button" onClick={writeManually} className="min-h-13 rounded-xl border border-[#52627B] px-5 font-bold text-[#D8E0EC] hover:border-[#F2B84B]">I prefer to write it myself</button>
        </div>
      </section> : <form onSubmit={submit} className="mt-8 grid gap-6">
        {mode === 'review' && <section className="rounded-2xl border border-emerald-400/30 bg-emerald-400/10 p-5">
          <h2 className="text-xl font-black text-emerald-100">Your draft is ready</h2>
          <p className="mt-2 leading-6 text-emerald-50/80">Civic Guide filled in the petition below. Check the suggested recipient carefully, then edit anything you want.</p>
          <button type="button" onClick={() => { setMode('suggestions'); setError(''); }} className="mt-4 text-sm font-black text-[#F2B84B] hover:underline">Change my answers</button>
        </section>}
        <Field label="Petition title" help="State the result you want."><input required minLength={10} maxLength={180} value={form.title} onChange={(e) => set('title', e.target.value)} /></Field>
        <Field label="Short summary" help="This appears on the petition card and in the feed."><textarea required minLength={20} maxLength={500} value={form.summary} onChange={(e) => set('summary', e.target.value)} /></Field>
        <Field label="Who are you petitioning?" help={targetExplanation || 'Name the official, agency, legislature, company, or institution that can make the change.'}><input required minLength={2} maxLength={200} value={form.target_name} onChange={(e) => set('target_name', e.target.value)} placeholder="Mayor, agency, legislature, company, or institution" /></Field>
        <div className="grid gap-5 sm:grid-cols-2"><Field label="Target type"><select value={form.target_kind} onChange={(e) => set('target_kind', e.target.value as PetitionCreateInput['target_kind'])}><option value="official">Elected official</option><option value="agency">Government agency</option><option value="government_body">Government body</option><option value="institution">Institution</option><option value="company">Company</option><option value="other">Other</option></select></Field><Field label="Geographic scope"><select value={form.scope} onChange={(e) => set('scope', e.target.value as PetitionCreateInput['scope'])}><option value="local">Local</option><option value="state">State</option><option value="federal">Federal</option><option value="national">National</option></select></Field></div>
        <Field label="Exact action requested" help="Make the demand specific enough to know whether it happened."><textarea required minLength={20} maxLength={5000} value={form.requested_action} onChange={(e) => set('requested_action', e.target.value)} /></Field>
        <Field label="Full petition" help="Explain why it matters, who is affected, and what response you expect."><textarea required minLength={50} maxLength={20000} className="min-h-56" value={form.description} onChange={(e) => set('description', e.target.value)} /></Field>
        <div className="grid gap-5 sm:grid-cols-2"><Field label="Agenda topic"><select value={form.issue_slug || ''} onChange={(e) => set('issue_slug', e.target.value)}><option value="">Choose a topic</option>{topics.map((topic) => <option key={topic.slug} value={topic.slug}>{topic.title}</option>)}</select></Field><Field label="Place or district"><input maxLength={120} value={form.geography || ''} onChange={(e) => set('geography', e.target.value)} placeholder="Baltimore County, Maryland" /></Field></div>
        <div className="grid gap-5 sm:grid-cols-2"><Field label="Signature goal"><input required type="number" min={10} max={10000000} value={form.signature_goal} onChange={(e) => set('signature_goal', Number(e.target.value))} /></Field><Field label="Deadline (optional)"><input type="date" value={form.deadline || ''} onChange={(e) => set('deadline', e.target.value)} /></Field></div>
        <Field label="Target's official page (optional)"><input type="url" maxLength={500} value={form.target_url || ''} onChange={(e) => set('target_url', e.target.value)} placeholder="https://" /></Field>
        <Field label="Supporting video link (optional)"><input type="url" maxLength={500} value={form.video_url || ''} onChange={(e) => set('video_url', e.target.value)} placeholder="https://" /></Field>
        <label className="flex items-start gap-3 rounded-xl border border-[#34435C] bg-[#0D1626] p-4 text-sm leading-6 text-[#B9C4D5]"><input required type="checkbox" className="mt-1 h-4 w-4" /><span>I reviewed this petition, believe it is accurate, and confirm that it requests lawful civic action. I understand it is not an official ballot or election filing petition.</span></label>
        <button disabled={saving || !user.email_verified} className="min-h-12 rounded-xl bg-[#F2B84B] px-5 font-black text-[#070B14] disabled:cursor-not-allowed disabled:opacity-50">{saving ? 'Submitting.' : 'Submit for review'}</button>
      </form>}
    </div>
  </main>;
}

function Step({ number, label, active }: { number: string; label: string; active: boolean }) {
  return <li className={`rounded-xl border px-4 py-3 font-bold ${active ? 'border-[#F2B84B] bg-[#F2B84B]/10 text-[#F2B84B]' : 'border-[#26344A] bg-[#0D1626] text-[#8998AE]'}`}><span className="mr-2">{number}.</span>{label}</li>;
}

function GuideQuestion({ number, title, help, children }: { number: string; title: string; help?: string; children: ReactElement }) {
  return <fieldset className="mt-7 border-t border-[#26344A] pt-6"><legend className="text-base font-black"><span className="mr-2 text-[#F2B84B]">{number}.</span>{title}</legend>{help && <p className="mt-2 text-xs leading-5 text-[#8998AE]">{help}</p>}<div className="mt-3">{children}</div></fieldset>;
}

function ChoiceGroup<T extends string>({ value, options, onChange }: { value: T; options: Array<{ value: T; label: string; detail?: string }>; onChange: (value: T) => void }) {
  return <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">{options.map((option) => <button key={option.value} type="button" aria-pressed={value === option.value} onClick={() => onChange(option.value)} className={`min-h-12 rounded-xl border px-4 py-3 text-left transition ${value === option.value ? 'border-[#F2B84B] bg-[#F2B84B]/15 text-white' : 'border-[#43516A] bg-[#070B14] text-[#C5CEDB] hover:border-[#73829B]'}`}><span className="block font-bold">{option.label}</span>{option.detail && <span className="mt-1 block text-xs text-[#8998AE]">{option.detail}</span>}</button>)}</div>;
}

function MultiChoiceGroup<T extends string>({ values, options, alwaysEnabledValues = [], onChange }: { values: T[]; options: Array<{ value: T; label: string; detail?: string }>; alwaysEnabledValues?: T[]; onChange: (value: T) => void }) {
  return <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">{options.map((option) => {
    const selected = values.includes(option.value);
    const atLimit = values.length >= 3 && !selected && !alwaysEnabledValues.includes(option.value);
    return <button key={option.value} type="button" aria-pressed={selected} disabled={atLimit} onClick={() => onChange(option.value)} className={`min-h-12 rounded-xl border px-4 py-3 text-left transition disabled:cursor-not-allowed disabled:opacity-40 ${selected ? 'border-[#F2B84B] bg-[#F2B84B]/15 text-white' : 'border-[#43516A] bg-[#070B14] text-[#C5CEDB] hover:border-[#73829B]'}`}><span className="flex items-center justify-between gap-2 font-bold"><span>{option.label}</span>{selected && <span className="text-[#F2B84B]" aria-hidden="true">✓</span>}</span>{option.detail && <span className="mt-1 block text-xs text-[#8998AE]">{option.detail}</span>}</button>;
  })}</div>;
}

function Field({ label, help, children }: { label: string; help?: string; children: ReactElement }) {
  return <label className="block text-sm font-bold text-white">{label}{help && <span className="mt-1 block font-normal leading-5 text-[#8998AE]">{help}</span>}<span className="mt-2 block [&_input]:min-h-12 [&_input]:w-full [&_input]:rounded-xl [&_input]:border [&_input]:border-[#34435C] [&_input]:bg-[#0D1626] [&_input]:px-4 [&_textarea]:min-h-28 [&_textarea]:w-full [&_textarea]:rounded-xl [&_textarea]:border [&_textarea]:border-[#34435C] [&_textarea]:bg-[#0D1626] [&_textarea]:p-4 [&_select]:min-h-12 [&_select]:w-full [&_select]:rounded-xl [&_select]:border [&_select]:border-[#34435C] [&_select]:bg-[#0D1626] [&_select]:px-4">{children}</span></label>;
}



