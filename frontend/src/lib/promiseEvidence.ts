import type { PromiseEvidenceProcess, PromiseEvidenceReviewItem, PromiseItem } from '../api/civic';
import type { PersonActivityEntry, PersonVoteEntry } from '../api/types';

export type EvidenceStrength = 'Direct' | 'Supporting';
export type EvidenceDisposition = 'Supports' | 'Contradicts' | 'Related';

export function isSponsorRole(role: string | null | undefined) {
  return role === 'sponsor' || role === 'sponsored';
}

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

export type PromiseActionAssessmentStatus =
  | 'Not assessed'
  | 'Supports promise'
  | 'Mixed record'
  | 'Contradicts promise';

export interface PromiseActionAssessment {
  status: PromiseActionAssessmentStatus;
  supporting_actions: number;
  contradicting_actions: number;
  related_actions: number;
  alignment_percent: number | null;
  explanation: string;
}

export interface PromiseEvidenceMatch {
  bills: PromiseBillEvidence[];
  votes: PromiseVoteEvidence[];
  assessment: PromiseActionAssessment;
  process: PromiseEvidenceProcess | null;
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

function reviewDisposition(review: PromiseEvidenceReviewItem): EvidenceDisposition {
  if (review.disposition === 'supports') return 'Supports';
  if (review.disposition === 'contradicts') return 'Contradicts';
  return 'Related';
}

function matchReviewedEvidence(
  promise: PromiseItem,
  activity: PersonActivityEntry[],
  votes: PersonVoteEntry[],
): PromiseEvidenceMatch {
  const billReviews = new Map(
    (promise.evidence_reviews || [])
      .filter((review) => review.evidence_type === 'bill' && review.bill_id)
      .map((review) => [review.bill_id!.toLowerCase(), review]),
  );
  const voteReviews = new Map(
    (promise.evidence_reviews || [])
      .filter((review) => review.evidence_type === 'vote' && review.vote_id !== null)
      .map((review) => [review.vote_id!, review]),
  );

  const bills = activity.flatMap<PromiseBillEvidence>((entry) => {
    const review = billReviews.get(entry.bill_id.toLowerCase());
    if (!review) return [];
    return [{
      ...entry,
      evidence_strength: (review.confidence || 0) >= 0.9 ? 'Direct' : 'Supporting',
      evidence_disposition: reviewDisposition(review),
      evidence_reason: review.rationale,
      relevance_score: 1000 + Math.round((review.confidence || 0) * 100),
    }];
  }).sort((a, b) => b.relevance_score - a.relevance_score);

  const reviewedVotes = votes.flatMap<PromiseVoteEvidence>((vote) => {
    const review = voteReviews.get(vote.vote_id);
    if (!review) return [];
    return [{
      ...vote,
      bill_id: review.bill_id || billIdForVote(vote),
      evidence_strength: (review.confidence || 0) >= 0.9 ? 'Direct' : 'Supporting',
      evidence_disposition: reviewDisposition(review),
      evidence_reason: review.rationale,
      relevance_score: 1000 + Math.round((review.confidence || 0) * 100),
    }];
  }).sort((a, b) => b.relevance_score - a.relevance_score);

  return {
    bills: bills.slice(0, 8),
    votes: reviewedVotes.slice(0, 8),
    assessment: assessActions(bills, reviewedVotes),
    process: promise.evidence_process || null,
  };
}

type ReviewedBillDirection = 'advances' | 'opposes';

// An explicitly linked bill advances the promise unless an editorial review
// records the opposite direction here. Keeping the direction separate from the
// member's action lets a Nay vote correctly invert the result.
const REVIEWED_BILL_DIRECTION_OVERRIDES: Record<string, ReviewedBillDirection> = {};

function reviewedBillDirection(promise: PromiseItem, billId: string, explicitlyLinked: Set<string>) {
  const normalizedBillId = billId.toLowerCase();
  if (!explicitlyLinked.has(normalizedBillId)) return null;
  return REVIEWED_BILL_DIRECTION_OVERRIDES[
    `${promise.person_id}:${promise.title}:${normalizedBillId}`
  ] || 'advances';
}

function dispositionForDirection(
  direction: ReviewedBillDirection,
  actionSupportsBill: boolean,
): EvidenceDisposition {
  const advancesPromise = direction === 'advances';
  return advancesPromise === actionSupportsBill ? 'Supports' : 'Contradicts';
}

function isClearBillDecision(question: string | null | undefined) {
  const value = normalized(question);
  return [
    'on passage',
    'final passage',
    'suspend the rules and pass',
    'agreeing to the conference report',
    'motion to concur',
    'motion to agree',
  ].some((phrase) => value.includes(phrase));
}

function assessActions(
  bills: PromiseBillEvidence[],
  votes: PromiseVoteEvidence[],
): PromiseActionAssessment {
  const all = [...bills, ...votes];
  const supporting = all.filter((item) => item.evidence_disposition === 'Supports');
  const contradicting = all.filter((item) => item.evidence_disposition === 'Contradicts');
  const related = all.filter((item) => item.evidence_disposition === 'Related');

  const billWeight = (bill: PromiseBillEvidence) => isSponsorRole(bill.role) ? 3 : 2;
  const supportWeight = supporting.reduce(
    (total, item) => total + ('role' in item ? billWeight(item as PromiseBillEvidence) : 2),
    0,
  );
  const contradictWeight = contradicting.reduce(
    (total, item) => total + ('role' in item ? billWeight(item as PromiseBillEvidence) : 2),
    0,
  );
  const assessedWeight = supportWeight + contradictWeight;
  const alignment = assessedWeight
    ? Math.round((supportWeight / assessedWeight) * 100)
    : null;

  let status: PromiseActionAssessmentStatus = 'Not assessed';
  if (supporting.length && contradicting.length) status = 'Mixed record';
  else if (supporting.length) status = 'Supports promise';
  else if (contradicting.length) status = 'Contradicts promise';

  const explanation = status === 'Supports promise'
    ? `${supporting.length} reviewed action${supporting.length === 1 ? ' aligns' : 's align'} with this promise; no reviewed contradictory action was found.`
    : status === 'Contradicts promise'
      ? `${contradicting.length} reviewed action${contradicting.length === 1 ? '' : 's'} run against this promise; no reviewed supportive action was found.`
      : status === 'Mixed record'
        ? `${supporting.length} reviewed action${supporting.length === 1 ? '' : 's'} support this promise and ${contradicting.length} contradict it.`
        : 'No sponsorship or clear final-passage vote has been reviewed against this promise yet.';

  return {
    status,
    supporting_actions: supporting.length,
    contradicting_actions: contradicting.length,
    related_actions: related.length,
    alignment_percent: alignment,
    explanation: `${explanation} This measures legislative conduct, not whether the promised outcome was ultimately delivered.`,
  };
}

export function matchPromiseEvidence(
  promise: PromiseItem,
  activity: PersonActivityEntry[],
  votes: PersonVoteEntry[],
): PromiseEvidenceMatch {
  if (promise.evidence_process?.discovered || promise.evidence_reviews?.length) {
    return matchReviewedEvidence(promise, activity, votes);
  }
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
      + (isSponsorRole(entry.role) ? 3 : 0);
    const direction = reviewedBillDirection(promise, entry.bill_id, explicitlyLinked);
    const disposition: EvidenceDisposition = direction
      ? dispositionForDirection(direction, true)
      : 'Related';
    return [{
      ...entry,
      evidence_strength: strength,
      evidence_disposition: disposition,
      evidence_reason: direction
        ? `${isSponsorRole(entry.role) ? 'Sponsored' : 'Cosponsored'} an explicitly reviewed bill that ${direction === 'advances' ? 'advances' : 'opposes'} this commitment.`
        : reason(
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
    const direction = billId ? reviewedBillDirection(promise, billId, explicitlyLinked) : null;
    const supportsBill = position === 'yea' || position === 'aye';
    const opposesBill = position === 'nay' || position === 'no';
    const clearDecision = isClearBillDecision(vote.question);
    const disposition: EvidenceDisposition = direction && clearDecision && (supportsBill || opposesBill)
      ? dispositionForDirection(direction, supportsBill)
      : 'Related';
    const voteReason = direction && clearDecision && (supportsBill || opposesBill)
      ? `${vote.position} on a clear bill decision for an explicitly reviewed bill that ${direction === 'advances' ? 'advances' : 'opposes'} this commitment.`
      : direction
        ? 'Bill-linked vote found, but the question was procedural, an amendment, or otherwise not a clear final decision.'
        : reason('Recorded vote on legislation addressing', allMatches);
    return [{
      ...vote,
      bill_id: billId,
      evidence_strength: strength,
      evidence_disposition: disposition,
      evidence_reason: voteReason,
      relevance_score: (curatedIndex >= 0 ? 1000 - curatedIndex * 20 : explicit ? 900 : 0)
        + titleMatches.length * 12
        + summaryMatches.length * 4,
    }];
  }).sort((a, b) => b.relevance_score - a.relevance_score || (b.vote_date || '').localeCompare(a.vote_date || ''));

  return {
    bills: bills.slice(0, 8),
    votes: votesMatched.slice(0, 8),
    assessment: assessActions(bills, votesMatched),
    process: promise.evidence_process || null,
  };
}
