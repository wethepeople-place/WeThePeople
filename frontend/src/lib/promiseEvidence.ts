import type { PromiseItem } from '../api/civic';
import type { PersonActivityEntry, PersonVoteEntry } from '../api/types';

export type EvidenceStrength = 'Direct' | 'Supporting';
export type EvidenceDisposition = 'Supports' | 'Contradicts' | 'Related';

export type PromiseBillEvidence = PersonActivityEntry & {
  evidence_strength: EvidenceStrength;
  evidence_disposition: EvidenceDisposition;
  evidence_reason: string;
  relevance_score: number;
};

export type PromiseVoteEvidence = PersonVoteEntry & {
  bill_id: string | null;
  evidence_strength: EvidenceStrength;
  evidence_disposition: EvidenceDisposition;
  evidence_reason: string;
  relevance_score: number;
};

export interface PromiseEvidenceMatch {
  bills: PromiseBillEvidence[];
  votes: PromiseVoteEvidence[];
}

type PhraseSet = {
  phrases: string[];
  label: string;
};

const CATEGORY_PHRASES: Record<string, PhraseSet[]> = {
  healthcare: [
    { phrases: ['prescription drug', 'prescription costs'], label: 'prescription drug costs' },
    { phrases: ['medicare'], label: 'Medicare' },
    { phrases: ['medicaid'], label: 'Medicaid' },
    { phrases: ['affordable care', 'health care', 'healthcare'], label: 'health care access and affordability' },
    { phrases: ['inhaler', 'nebulizer'], label: 'affordable medicines' },
    { phrases: ['medical debt'], label: 'medical debt' },
    { phrases: ['prior authorization'], label: 'prior authorization' },
    { phrases: ['marketplace affordability', 'marketplace integrity'], label: 'health insurance marketplaces' },
    { phrases: ['premium tax credit'], label: 'insurance premium assistance' },
  ],
  health: [
    { phrases: ['prescription drug', 'prescription costs'], label: 'prescription drug costs' },
    { phrases: ['medicare'], label: 'Medicare' },
    { phrases: ['medicaid'], label: 'Medicaid' },
    { phrases: ['affordable care', 'health care', 'healthcare'], label: 'health care access and affordability' },
    { phrases: ['medical debt'], label: 'medical debt' },
  ],
  agriculture: [
    { phrases: ['agriculture', 'agricultural'], label: 'agriculture' },
    { phrases: ['farm worker', 'farmer', 'farmers', 'farmland'], label: 'farmers and farm workers' },
    { phrases: ['fisheries', 'fishery', 'seafood'], label: 'fisheries and seafood' },
    { phrases: ['chesapeake'], label: 'the Chesapeake Bay' },
    { phrases: ['rural infrastructure', 'rural broadband'], label: 'rural infrastructure' },
    { phrases: ['healthy soils', 'soil research', 'soil health'], label: 'agricultural research' },
    { phrases: ['conservation'], label: 'conservation' },
    { phrases: ['clean water act', 'water quality'], label: 'water quality protections' },
  ],
};

// Manually reviewed starting records for the first published candidate.
// These improve ordering only; they do not decide whether a promise was kept.
const CURATED_BILL_IDS: Record<string, string[]> = {
  'chris_van_hollen:healthcare': [
    's2057-119', 's2556-119', 's2756-119', 's4886-119',
    'sjres84-119', 'sjres141-119', 'sjres197-119', 'sjres198-119',
  ],
  'chris_van_hollen:agriculture': [
    's971-119', 's1408-119', 's2500-119', 's3939-119', 's5273-119', 'hr2347-119',
  ],
};

const STOP_WORDS = new Set([
  'about', 'affordable', 'and', 'care', 'commitment', 'costs', 'expand', 'for', 'improve',
  'infrastructure', 'lower', 'maryland', 'policy', 'research', 'support', 'the', 'to', 'with',
]);

function normalized(value: string | null | undefined) {
  return (value || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
}

function fallbackPhraseSets(promise: PromiseItem): PhraseSet[] {
  const words = normalized(`${promise.title} ${promise.description}`)
    .split(' ')
    .filter((word) => word.length >= 5 && !STOP_WORDS.has(word));
  return [...new Set(words)].slice(0, 10).map((word) => ({ phrases: [word], label: word }));
}

function phraseSetsFor(promise: PromiseItem) {
  const category = normalized(promise.category).replace(/ /g, '_');
  return CATEGORY_PHRASES[category] || fallbackPhraseSets(promise);
}

function matchedSets(text: string, sets: PhraseSet[]) {
  const value = normalized(text);
  return sets.filter((set) => set.phrases.some((phrase) => value.includes(normalized(phrase))));
}

function reason(prefix: string, matches: PhraseSet[]) {
  const labels = [...new Set(matches.map((match) => match.label))].slice(0, 2);
  return labels.length ? `${prefix} ${labels.join(' and ')}.` : `${prefix} this commitment.`;
}

function billIdForVote(vote: PersonVoteEntry) {
  if (!vote.related_bill_congress || !vote.related_bill_type || !vote.related_bill_number) return null;
  return `${vote.related_bill_type.toLowerCase()}${vote.related_bill_number}-${vote.related_bill_congress}`;
}

export function matchPromiseEvidence(
  promise: PromiseItem,
  activity: PersonActivityEntry[],
  votes: PersonVoteEntry[],
): PromiseEvidenceMatch {
  const sets = phraseSetsFor(promise);
  const category = normalized(promise.category).replace(/ /g, '_');
  const curated = CURATED_BILL_IDS[`${promise.person_id}:${category}`] || [];
  const explicitlyLinked = new Set([...promise.linked_bill_ids, ...curated].map((id) => id.toLowerCase()));
  // Lawler is the reference implementation: never imply a connection from
  // topic keywords alone. Every displayed record must be editorially linked.
  const explicitOnly = promise.person_id === 'michael_lawler';

  const bills = activity.flatMap<PromiseBillEvidence>((entry) => {
    const titleMatches = matchedSets(entry.title, sets);
    const summaryMatches = matchedSets(`${entry.summary || ''} ${entry.latest_action || ''}`, sets);
    const allMatches = [...titleMatches, ...summaryMatches];
    const explicit = explicitlyLinked.has(entry.bill_id.toLowerCase());
    const curatedIndex = curated.indexOf(entry.bill_id.toLowerCase());
    if (explicitOnly ? !explicit : (!explicit && titleMatches.length === 0 && summaryMatches.length === 0)) return [];

    const strength: EvidenceStrength = explicit || titleMatches.length > 0 || allMatches.length > 1
      ? 'Direct'
      : 'Supporting';
    const relevance = (curatedIndex >= 0 ? 1000 - curatedIndex * 20 : explicit ? 900 : 0)
      + titleMatches.length * 12
      + summaryMatches.length * 4
      + (entry.role === 'sponsor' ? 3 : 0);
    return [{
      ...entry,
      evidence_strength: strength,
      evidence_disposition: explicit ? 'Supports' : 'Related',
      evidence_reason: reason(
        entry.role === 'sponsor' ? 'Sponsored legislation addressing' : 'Cosponsored legislation addressing',
        allMatches,
      ),
      relevance_score: relevance,
    }];
  }).sort((a, b) => b.relevance_score - a.relevance_score || (b.latest_action_date || '').localeCompare(a.latest_action_date || ''));

  const votesMatched = votes.flatMap<PromiseVoteEvidence>((vote) => {
    const titleMatches = matchedSets(`${vote.bill_title || ''} ${vote.question || ''}`, sets);
    const summaryMatches = matchedSets(`${vote.bill_summary || ''} ${vote.ai_summary || ''}`, sets);
    const allMatches = [...titleMatches, ...summaryMatches];
    const billId = billIdForVote(vote);
    const explicit = Boolean(billId && explicitlyLinked.has(billId.toLowerCase()));
    const curatedIndex = billId ? curated.indexOf(billId.toLowerCase()) : -1;
    if (explicitOnly ? !explicit : (!explicit && titleMatches.length === 0 && summaryMatches.length === 0)) return [];

    const strength: EvidenceStrength = explicit || titleMatches.length > 0 || allMatches.length > 1
      ? 'Direct'
      : 'Supporting';
    const position = normalized(vote.position);
    const disposition: EvidenceDisposition = explicit
      ? (position === 'yea' || position === 'aye' ? 'Supports' : position === 'nay' || position === 'no' ? 'Contradicts' : 'Related')
      : 'Related';
    return [{
      ...vote,
      bill_id: billId,
      evidence_strength: strength,
      evidence_disposition: disposition,
      evidence_reason: reason('Recorded vote on legislation addressing', allMatches),
      relevance_score: (curatedIndex >= 0 ? 1000 - curatedIndex * 20 : explicit ? 900 : 0)
        + titleMatches.length * 12
        + summaryMatches.length * 4,
    }];
  }).sort((a, b) => b.relevance_score - a.relevance_score || (b.vote_date || '').localeCompare(a.vote_date || ''));

  return {
    bills: bills.slice(0, 8),
    votes: votesMatched.slice(0, 8),
  };
}
