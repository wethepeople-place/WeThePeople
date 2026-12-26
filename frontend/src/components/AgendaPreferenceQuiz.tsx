import { useEffect, useMemo, useState } from 'react';
import { ArrowRight, Check, ChevronDown, ChevronUp, GripVertical, RotateCcw, Sparkles, Undo2, X } from 'lucide-react';
import { Link, useLocation, useNavigate } from 'react-router-dom';

type AgendaQuizItem = {
  rank: number;
  slug: string;
  title: string;
  summary: string | null;
  evidence_note?: string | null;
};

const STORAGE_KEY = 'wtp_agenda_preferences_v1';
const SEEN_KEY = 'wtp_agenda_quiz_seen_v1';

type StoredPreferences = {
  version: 1;
  rankedSlugs: string[];
  completedAt: string;
};

type QuizSnapshot = {
  round: number;
  qualifierWinners: AgendaQuizItem[];
  semiFinalists: AgendaQuizItem[];
};

const safeRead = <T,>(key: string): T | null => {
  try {
    const value = window.localStorage.getItem(key);
    return value ? JSON.parse(value) as T : null;
  } catch {
    return null;
  }
};

const safeWrite = (key: string, value: string) => {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // The quiz still works when storage is blocked; it simply will not persist.
  }
};

const uniqueIssues = (items: AgendaQuizItem[]) => {
  const seen = new Set<string>();
  return items.filter((item) => {
    if (seen.has(item.slug)) return false;
    seen.add(item.slug);
    return true;
  });
};

const fillToThree = (preferred: AgendaQuizItem[], items: AgendaQuizItem[]) => {
  return uniqueIssues([...preferred, ...items]).slice(0, 3);
};

const buildQualifierGroups = (items: AgendaQuizItem[]) => {
  const sorted = [...items].sort((a, b) => a.rank - b.rank);
  const columnSize = Math.ceil(sorted.length / 3);
  return Array.from({ length: columnSize }, (_, index) => [
    sorted[index],
    sorted[index + columnSize],
    sorted[index + columnSize * 2],
  ].filter((item): item is AgendaQuizItem => Boolean(item)));
};

const resultItemsFromStorage = (items: AgendaQuizItem[], stored: StoredPreferences | null) => {
  if (!stored || stored.version !== 1) return [];
  const storedItems = stored.rankedSlugs
    .map((slug) => items.find((item) => item.slug === slug))
    .filter((item): item is AgendaQuizItem => Boolean(item));
  return uniqueIssues([...storedItems, ...items]);
};

export default function AgendaPreferenceQuiz({ items }: { items: AgendaQuizItem[] }) {
  const location = useLocation();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [stage, setStage] = useState<'intro' | 'playing' | 'results'>('intro');
  const [round, setRound] = useState(0);
  const [qualifierWinners, setQualifierWinners] = useState<AgendaQuizItem[]>([]);
  const [semiFinalists, setSemiFinalists] = useState<AgendaQuizItem[]>([]);
  const [history, setHistory] = useState<QuizSnapshot[]>([]);
  const [rankedResults, setRankedResults] = useState<AgendaQuizItem[]>([]);
  const [fullAgendaOpen, setFullAgendaOpen] = useState(false);
  const [draggingSlug, setDraggingSlug] = useState<string | null>(null);

  const qualifierGroups = useMemo(() => buildQualifierGroups(items), [items]);
  const qualifierRounds = qualifierGroups.length;
  const totalRounds = qualifierRounds + 3;

  useEffect(() => {
    const stored = safeRead<StoredPreferences>(STORAGE_KEY);
    setRankedResults(resultItemsFromStorage(items, stored));
    const requestedByUrl = new URLSearchParams(location.search).get('quiz') === '1';
    if (items.length === 0) return;

    if (requestedByUrl) {
      safeWrite(SEEN_KEY, JSON.stringify(true));
      setOpen(true);
      const nextSearch = new URLSearchParams(location.search);
      nextSearch.delete('quiz');
      navigate({
        pathname: location.pathname,
        search: nextSearch.toString() ? `?${nextSearch.toString()}` : '',
      }, { replace: true });
      return;
    }

    if (!safeRead<boolean>(SEEN_KEY)) {
      safeWrite(SEEN_KEY, JSON.stringify(true));
      setOpen(true);
    }
  }, [items, location.pathname, location.search, navigate]);

  useEffect(() => {
    if (!open && !fullAgendaOpen) return undefined;
    const original = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => { document.body.style.overflow = original; };
  }, [fullAgendaOpen, open]);

  const currentOptions = useMemo(() => {
    if (round < qualifierRounds) return qualifierGroups[round] || [];
    if (round === qualifierRounds) return fillToThree(qualifierWinners.slice(0, 3), items);
    if (round === qualifierRounds + 1) return fillToThree(qualifierWinners.slice(3, 6), items);

    const wildcard = qualifierWinners.find((item) => !semiFinalists.some((finalist) => finalist.slug === item.slug));
    return fillToThree([...semiFinalists, ...(wildcard ? [wildcard] : [])], qualifierWinners.length ? qualifierWinners : items);
  }, [items, qualifierGroups, qualifierRounds, qualifierWinners, round, semiFinalists]);

  const resetQuiz = () => {
    setStage('intro');
    setRound(0);
    setQualifierWinners([]);
    setSemiFinalists([]);
    setHistory([]);
  };

  const closeQuiz = () => {
    safeWrite(SEEN_KEY, JSON.stringify(true));
    setOpen(false);
  };

  const launchQuiz = () => {
    resetQuiz();
    setFullAgendaOpen(false);
    setOpen(true);
  };

  const persistRanking = (results: AgendaQuizItem[]) => {
    const ranked = uniqueIssues([...results, ...items]);
    setRankedResults(ranked);
    safeWrite(STORAGE_KEY, JSON.stringify({
      version: 1,
      rankedSlugs: ranked.map((item) => item.slug),
      completedAt: new Date().toISOString(),
    } satisfies StoredPreferences));
  };

  const saveResults = (results: AgendaQuizItem[]) => {
    persistRanking([
      ...results,
      ...[...semiFinalists].reverse(),
      ...[...qualifierWinners].reverse(),
    ]);
    safeWrite(SEEN_KEY, JSON.stringify(true));
    setStage('results');
  };

  const openFullAgenda = () => {
    setOpen(false);
    setFullAgendaOpen(true);
  };

  const moveIssue = (fromIndex: number, toIndex: number) => {
    if (toIndex < 0 || toIndex >= rankedResults.length || fromIndex === toIndex) return;
    const next = [...rankedResults];
    const [moved] = next.splice(fromIndex, 1);
    if (!moved) return;
    next.splice(toIndex, 0, moved);
    persistRanking(next);
  };

  const dropIssue = (targetSlug: string) => {
    if (!draggingSlug) return;
    moveIssue(
      rankedResults.findIndex((item) => item.slug === draggingSlug),
      rankedResults.findIndex((item) => item.slug === targetSlug),
    );
    setDraggingSlug(null);
  };

  const selectIssue = (item: AgendaQuizItem) => {
    setHistory((value) => [...value, { round, qualifierWinners, semiFinalists }]);

    if (round < qualifierRounds) {
      setQualifierWinners((value) => [...value, item]);
      setRound((value) => value + 1);
      return;
    }

    if (round < totalRounds - 1) {
      setSemiFinalists((value) => [...value, item]);
      setRound((value) => value + 1);
      return;
    }

    saveResults([item, ...currentOptions.filter((option) => option.slug !== item.slug)]);
  };

  const chooseNone = () => {
    if (round >= qualifierRounds) return;
    setHistory((value) => [...value, { round, qualifierWinners, semiFinalists }]);
    setRound((value) => value + 1);
  };

  const undo = () => {
    const previous = history.at(-1);
    if (!previous) return;
    setRound(previous.round);
    setQualifierWinners(previous.qualifierWinners);
    setSemiFinalists(previous.semiFinalists);
    setHistory((value) => value.slice(0, -1));
  };

  return <>
    <section aria-labelledby="personal-agenda-title" className="mb-8 rounded-xl border border-[#314056] bg-gradient-to-br from-[#172131] to-[#111A27] p-5 shadow-[0_8px_28px_rgba(0,0,0,0.24)] sm:p-6">
      {rankedResults.length > 0 ? <>
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <p className="font-mono text-[11px] font-black uppercase tracking-[.16em] text-[#F5B800]">Your agenda</p>
            <h2 id="personal-agenda-title" className="mt-1 font-display text-2xl font-black text-[#F4F7FB]">Your top priorities</h2>
            <p className="mt-1 text-sm text-[#AFC0D8]">Your personal ranking is saved on this device.</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={openFullAgenda} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-md bg-[#F5B800] px-4 text-sm font-black text-[#111A27] transition hover:bg-[#FFD24A] focus:outline-none focus-visible:ring-4 focus-visible:ring-yellow-200">
              View all {rankedResults.length} <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </button>
            <button type="button" onClick={launchQuiz} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-md border border-[#42536B] bg-[#0D1521] px-4 text-sm font-black text-[#DCE6F4] transition hover:border-[#F5B800] hover:text-[#F5B800] focus:outline-none focus-visible:ring-4 focus-visible:ring-yellow-200">
              <RotateCcw className="h-4 w-4" aria-hidden="true" /> Retake quiz
            </button>
          </div>
        </div>
        <ol className="mt-5 grid gap-3 md:grid-cols-3">
          {rankedResults.slice(0, 3).map((item, index) => <li key={item.slug}>
            <Link to={`/issues/${item.slug}`} className="group flex min-h-24 items-center gap-3 rounded-lg border border-[#33435A] bg-[#0D1521] p-4 transition hover:border-[#F5B800] hover:shadow-sm focus:outline-none focus-visible:ring-4 focus-visible:ring-yellow-200">
              <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-full font-mono text-sm font-black ${index === 0 ? 'bg-[#E5B842] text-[#182337]' : 'bg-[#E8EEFB] text-[#0037B0]'}`}>#{index + 1}</span>
              <span className="min-w-0 flex-1 font-black text-[#F4F7FB]">{item.title}</span>
              <ArrowRight className="h-4 w-4 shrink-0 text-[#F5B800] transition group-hover:translate-x-1" aria-hidden="true" />
            </Link>
          </li>)}
        </ol>
      </> : <div className="flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-3">
          <span className="rounded-lg border border-[#4A4326] bg-[#2A2619] p-2.5 text-[#F5B800]"><Sparkles className="h-5 w-5" aria-hidden="true" /></span>
          <div>
            <p className="font-mono text-[11px] font-black uppercase tracking-[.16em] text-[#F5B800]">Make it personal</p>
            <h2 id="personal-agenda-title" className="mt-1 font-display text-2xl font-black text-[#F4F7FB]">What matters most to you?</h2>
            <p className="mt-1 max-w-xl text-sm leading-6 text-[#AFC0D8]">Tap through quick groups of three and reveal your personal top priorities.</p>
          </div>
        </div>
        <button type="button" onClick={launchQuiz} className="inline-flex min-h-12 shrink-0 items-center justify-center gap-2 rounded-md bg-[#E5B842] px-5 font-black text-[#182337] transition hover:bg-[#D6A72A] focus:outline-none focus-visible:ring-4 focus-visible:ring-yellow-200">
          Find my priorities <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>}
    </section>

    {open && <div className="fixed inset-0 z-[90] flex items-center justify-center bg-black/65 p-3 backdrop-blur-sm sm:p-6" role="presentation">
      <section role="dialog" aria-modal="true" aria-labelledby="agenda-quiz-title" className="relative flex max-h-[calc(100dvh-1.5rem)] w-full max-w-3xl flex-col overflow-y-auto rounded-2xl border border-[var(--color-border)] bg-[var(--color-bg)] shadow-2xl sm:max-h-[calc(100dvh-3rem)]">
        <button type="button" onClick={closeQuiz} aria-label="Close priority quiz" className="absolute right-3 top-3 z-10 grid h-11 w-11 place-items-center rounded-full border border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-2)] transition hover:text-[var(--color-text-1)] focus:outline-none focus-visible:ring-4 focus-visible:ring-[var(--color-accent)]">
          <X className="h-5 w-5" aria-hidden="true" />
        </button>

        {stage === 'intro' && <div className="flex min-h-[34rem] flex-col justify-center p-6 sm:p-10">
          <div className="mx-auto max-w-xl text-center">
            <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-[var(--color-accent-dim)] text-[var(--color-accent-text)]"><Sparkles className="h-7 w-7" aria-hidden="true" /></span>
            <p className="mt-6 font-mono text-xs font-black uppercase tracking-[.18em] text-[var(--color-accent-text)]">Your voice � Your agenda</p>
            <h2 id="agenda-quiz-title" className="mt-3 font-display text-4xl font-black leading-tight text-[var(--color-text-1)] sm:text-5xl">What should leaders work on first?</h2>
            <p className="mx-auto mt-4 max-w-lg text-base leading-7 text-[var(--color-text-2)]">Pick one issue from each group. New choices appear automatically, and your strongest three meet in a final round.</p>
            <button type="button" onClick={() => setStage('playing')} className="mt-8 inline-flex min-h-14 items-center justify-center gap-2 rounded-lg bg-[#E5B842] px-7 text-base font-black text-slate-950 transition hover:bg-[#D6A72A] focus:outline-none focus-visible:ring-4 focus-visible:ring-yellow-200">
              Start - about 20 seconds <ArrowRight className="h-5 w-5" aria-hidden="true" />
            </button>
            <button type="button" onClick={closeQuiz} className="mt-4 block min-h-11 w-full text-sm font-bold text-[var(--color-text-2)] hover:text-[var(--color-text-1)]">Maybe later</button>
          </div>
        </div>}

        {stage === 'playing' && <div className="flex min-h-[34rem] flex-col p-5 sm:p-8">
          <div className="pr-12">
            <div className="flex items-center justify-between gap-3">
              <p className="font-mono text-[11px] font-black uppercase tracking-[.16em] text-[var(--color-accent-text)]">Round {round + 1} of {totalRounds}</p>
              <span className="text-xs font-bold text-[var(--color-text-2)]">Tap one</span>
            </div>
            <div className="mt-3 h-2 overflow-hidden rounded-full bg-[var(--color-surface-2)]" role="progressbar" aria-label="Quiz progress" aria-valuemin={1} aria-valuemax={totalRounds} aria-valuenow={round + 1}>
              <div className="h-full rounded-full bg-[#E5B842] transition-all duration-300" style={{ width: `${((round + 1) / totalRounds) * 100}%` }} />
            </div>
          </div>

          <div key={round} className="mt-7 animate-in fade-in slide-in-from-right-3 duration-200">
            <p className="text-center font-display text-2xl font-black text-[var(--color-text-1)] sm:text-3xl">{round === totalRounds - 1 ? 'Final choice: which comes first?' : 'Which matters more to you?'}</p>
            <div className="mt-5 grid gap-3 md:grid-cols-3">
              {currentOptions.map((item) => <button key={item.slug} type="button" aria-label={`Choose ${item.title}`} onClick={() => selectIssue(item)} className="group flex min-h-36 flex-col items-start rounded-xl border-2 border-[var(--color-border)] bg-[var(--color-surface)] p-5 text-left transition hover:-translate-y-1 hover:border-[var(--color-accent)] hover:shadow-[0_8px_24px_rgba(0,55,176,0.12)] focus:outline-none focus-visible:border-[var(--color-accent)] focus-visible:ring-4 focus-visible:ring-[var(--color-accent)] active:translate-y-0">
                <span className="font-display text-xl font-black leading-tight text-[var(--color-text-1)]">{item.title}</span>
                <span className="mt-2 line-clamp-3 text-sm leading-5 text-[var(--color-text-2)]">{item.summary || item.evidence_note || 'Explore the evidence, legislation, and actions connected to this priority.'}</span>
                <span className="mt-auto inline-flex items-center gap-1 pt-4 text-xs font-black uppercase tracking-wide text-[var(--color-accent-text)]">Choose this <Check className="h-4 w-4 opacity-0 transition group-hover:opacity-100" aria-hidden="true" /></span>
              </button>)}
              {currentOptions.length < 3 && round < qualifierRounds && <button type="button" onClick={chooseNone} className="flex min-h-36 flex-col items-start justify-center rounded-xl border-2 border-dashed border-[var(--color-border)] bg-[var(--color-surface-2)] p-5 text-left text-[var(--color-text-2)] transition hover:border-[var(--color-border-hover)] focus:outline-none focus-visible:ring-4 focus-visible:ring-[var(--color-accent)]">
                <span className="font-display text-xl font-black">Neither one</span><span className="mt-2 text-sm">Keep going without choosing from this group.</span>
              </button>}
            </div>
          </div>

          <div className="mt-auto flex items-center justify-between gap-3 pt-6">
            <button type="button" onClick={undo} disabled={history.length === 0} className="inline-flex min-h-11 items-center gap-2 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-4 text-sm font-black text-[var(--color-text-2)] transition hover:border-[var(--color-border-hover)] disabled:cursor-not-allowed disabled:opacity-40 focus:outline-none focus-visible:ring-4 focus-visible:ring-[var(--color-accent)]"><Undo2 className="h-4 w-4" aria-hidden="true" /> Undo</button>
            {round < qualifierRounds && currentOptions.length === 3 && <button type="button" onClick={chooseNone} className="min-h-11 px-3 text-sm font-bold text-[var(--color-text-2)] hover:text-[var(--color-text-1)]">None of these</button>}
          </div>
        </div>}

        {stage === 'results' && <div className="flex min-h-[34rem] flex-col justify-center p-6 sm:p-10">
          <div className="mx-auto w-full max-w-xl text-center" aria-live="polite">
            <div className="text-3xl" aria-hidden="true">? ? ?</div>
            <p className="mt-4 font-mono text-xs font-black uppercase tracking-[.18em] text-[var(--color-accent-text)]">Your top priorities</p>
            <h2 id="agenda-quiz-title" className="mt-2 font-display text-4xl font-black text-[var(--color-text-1)]">This is your agenda.</h2>
            <ol className="mt-6 space-y-3 text-left">
              {rankedResults.slice(0, 3).map((item, index) => <li key={item.slug} className="flex items-center gap-3 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
                <span className={`grid h-11 w-11 shrink-0 place-items-center rounded-full font-mono text-sm font-black ${index === 0 ? 'bg-[#E5B842] text-slate-950' : 'bg-[var(--color-accent-dim)] text-[var(--color-accent-text)]'}`}>#{index + 1}</span>
                <span className="font-display text-xl font-black text-[var(--color-text-1)]">{item.title}</span>
              </li>)}
            </ol>
            <button type="button" onClick={openFullAgenda} className="mt-7 inline-flex min-h-14 w-full items-center justify-center gap-2 rounded-lg bg-[#E5B842] px-6 font-black text-slate-950 transition hover:bg-[#D6A72A] focus:outline-none focus-visible:ring-4 focus-visible:ring-[var(--color-accent)]">Review all {rankedResults.length} priorities <ArrowRight className="h-5 w-5" aria-hidden="true" /></button>
            <button type="button" onClick={resetQuiz} className="mt-3 inline-flex min-h-11 items-center gap-2 px-4 text-sm font-bold text-[var(--color-text-2)] hover:text-[var(--color-text-1)]"><RotateCcw className="h-4 w-4" aria-hidden="true" /> Start over</button>
          </div>
        </div>}
      </section>
    </div>}

    {fullAgendaOpen && <div className="fixed inset-0 z-[90] flex items-center justify-center bg-black/65 p-3 backdrop-blur-sm sm:p-6" role="presentation">
      <section role="dialog" aria-modal="true" aria-labelledby="full-agenda-title" className="relative flex max-h-[calc(100dvh-1.5rem)] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-[var(--color-border)] bg-[var(--color-bg)] shadow-2xl sm:max-h-[calc(100dvh-3rem)]">
        <header className="border-b border-[var(--color-border)] bg-[var(--color-surface)] p-5 pr-16 sm:p-7 sm:pr-20">
          <p className="font-mono text-[11px] font-black uppercase tracking-[.16em] text-[var(--color-accent-text)]">Your complete ranking</p>
          <h2 id="full-agenda-title" className="mt-1 font-display text-3xl font-black text-[var(--color-text-1)]">My agenda</h2>
          <p className="mt-2 text-sm leading-6 text-[var(--color-text-2)]">Drag issues or use the arrow buttons to adjust the order. Changes save automatically on this device.</p>
        </header>
        <button type="button" onClick={() => setFullAgendaOpen(false)} aria-label="Close full agenda" className="absolute right-3 top-3 z-10 grid h-11 w-11 place-items-center rounded-full border border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-2)] transition hover:text-[var(--color-text-1)] focus:outline-none focus-visible:ring-4 focus-visible:ring-[var(--color-accent)]">
          <X className="h-5 w-5" aria-hidden="true" />
        </button>
        <ol className="flex-1 space-y-2 overflow-y-auto p-3 sm:p-5" aria-label="Your ranked agenda">
          {rankedResults.map((item, index) => <li
            key={item.slug}
            draggable
            onDragStart={() => setDraggingSlug(item.slug)}
            onDragEnd={() => setDraggingSlug(null)}
            onDragOver={(event) => event.preventDefault()}
            onDrop={() => dropIssue(item.slug)}
            className={`flex items-center gap-2 rounded-xl border bg-[var(--color-surface)] p-2.5 transition sm:gap-3 sm:p-3 ${draggingSlug === item.slug ? 'border-[var(--color-accent)] opacity-60' : 'border-[var(--color-border)]'}`}
          >
            <GripVertical className="h-5 w-5 shrink-0 cursor-grab text-[var(--color-text-2)]" aria-hidden="true" />
            <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-full font-mono text-sm font-black ${index === 0 ? 'bg-[#E5B842] text-slate-950' : 'bg-[var(--color-accent-dim)] text-[var(--color-accent-text)]'}`}>#{index + 1}</span>
            <Link to={`/issues/${item.slug}`} className="min-w-0 flex-1 font-black text-[var(--color-text-1)] hover:text-[var(--color-accent-text)] hover:underline" onClick={() => setFullAgendaOpen(false)}>{item.title}</Link>
            <div className="flex shrink-0 gap-1">
              <button type="button" onClick={() => moveIssue(index, index - 1)} disabled={index === 0} aria-label={`Move ${item.title} up`} className="grid h-10 w-10 place-items-center rounded-md border border-[var(--color-border)] text-[var(--color-text-2)] transition hover:border-[var(--color-accent)] hover:text-[var(--color-accent-text)] disabled:cursor-not-allowed disabled:opacity-30 focus:outline-none focus-visible:ring-4 focus-visible:ring-[var(--color-accent)]"><ChevronUp className="h-4 w-4" aria-hidden="true" /></button>
              <button type="button" onClick={() => moveIssue(index, index + 1)} disabled={index === rankedResults.length - 1} aria-label={`Move ${item.title} down`} className="grid h-10 w-10 place-items-center rounded-md border border-[var(--color-border)] text-[var(--color-text-2)] transition hover:border-[var(--color-accent)] hover:text-[var(--color-accent-text)] disabled:cursor-not-allowed disabled:opacity-30 focus:outline-none focus-visible:ring-4 focus-visible:ring-[var(--color-accent)]"><ChevronDown className="h-4 w-4" aria-hidden="true" /></button>
            </div>
          </li>)}
        </ol>
        <footer className="flex flex-col gap-2 border-t border-[var(--color-border)] bg-[var(--color-surface)] p-4 sm:flex-row sm:justify-between sm:p-5">
          <button type="button" onClick={launchQuiz} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-4 text-sm font-black text-[var(--color-accent-text)] transition hover:border-[var(--color-accent)] focus:outline-none focus-visible:ring-4 focus-visible:ring-[var(--color-accent)]"><RotateCcw className="h-4 w-4" aria-hidden="true" /> Retake quiz</button>
          <button type="button" onClick={() => setFullAgendaOpen(false)} className="min-h-11 rounded-md bg-[#E5B842] px-6 text-sm font-black text-slate-950 transition hover:bg-[#D6A72A] focus:outline-none focus-visible:ring-4 focus-visible:ring-[var(--color-accent)]">Done</button>
        </footer>
      </section>
    </div>}
  </>;
}

