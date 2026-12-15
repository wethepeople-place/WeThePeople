import type { PetitionCreateInput, PetitionIdeaAnalysis } from '../api/civic';

export type PetitionGuideScope = PetitionCreateInput['scope'];
export type PetitionDecisionMaker = 'lawmakers' | 'agency' | 'local_officials' | 'organization' | 'unsure';
export type PetitionAudience = 'everyone' | 'workers' | 'families' | 'young_people' | 'patients' | 'local_community';
export type PetitionReason = 'fairness' | 'jobs' | 'health' | 'rights' | 'environment' | 'community';
export type PetitionTone = 'respectful' | 'urgent' | 'firm';

export interface PetitionGuideAnswers {
  idea: string;
  scope: PetitionGuideScope;
  geography?: string;
  issueSlug?: string;
  decisionMakers: PetitionDecisionMaker[];
  primaryDecisionMaker: PetitionDecisionMaker;
  audiences: PetitionAudience[];
  reasons: PetitionReason[];
  tone: PetitionTone;
}

export interface PetitionGuideDraft extends PetitionCreateInput {
  targetExplanation: string;
}

export function guideAnswersFromAnalysis(idea: string, analysis: PetitionIdeaAnalysis): PetitionGuideAnswers {
  return {
    idea: tidy(idea),
    scope: analysis.scope,
    geography: analysis.geography || undefined,
    issueSlug: analysis.issue_slug || undefined,
    decisionMakers: analysis.decision_makers,
    primaryDecisionMaker: analysis.primary_decision_maker,
    audiences: analysis.audiences,
    reasons: analysis.reasons,
    tone: analysis.tone,
  };
}

const audienceText: Record<PetitionAudience, string> = {
  everyone: 'residents and the public',
  workers: 'workers, small businesses, and local employers',
  families: 'families and caregivers',
  young_people: 'students and young people',
  patients: 'patients, caregivers, and health professionals',
  local_community: 'people in the affected community',
};

const reasonText: Record<PetitionReason, string> = {
  fairness: 'The current approach creates an unfair burden and should be corrected with a clear, even-handed policy.',
  jobs: 'The current approach threatens jobs, small businesses, and economic stability for people who depend on this work.',
  health: 'A prompt response is needed to protect health and safety while giving the public clear, practical guidance.',
  rights: 'People should not lose reasonable choices or basic freedoms without a transparent, evidence-based justification.',
  environment: 'The decision should account for long-term environmental consequences and protect shared natural resources.',
  community: 'The people most affected deserve a meaningful voice and a solution that reflects conditions in their community.',
};

function tidy(value: string): string {
  return value.replace(/\s+/g, ' ').trim();
}

function sentence(value: string): string {
  const clean = tidy(value).replace(/[.!?]+$/, '');
  return clean ? `${clean}.` : '';
}

function lowerFirst(value: string): string {
  return value ? `${value.charAt(0).toLowerCase()}${value.slice(1)}` : value;
}

function list(items: string[]): string {
  const unique = [...new Set(items)];
  if (unique.length <= 1) return unique[0] || '';
  if (unique.length === 2) return `${unique[0]} and ${unique[1]}`;
  return `${unique.slice(0, -1).join(', ')}, and ${unique.at(-1)}`;
}

export function polishPetitionTitle(value: string): string {
  let clean = tidy(value)
    .replace(/\bimm+i?d+e?a?t+e\b/gi, 'immediate')
    .replace(/\brever(?:a|e)?sal\b/gi, 'reversal');
  clean = clean.replace(/[.!?]+$/, '');
  const reversal = clean.match(/^immediate reversal of\s+(?:the\s+)?(.+)$/i);
  if (reversal) clean = `Immediately reverse the ${reversal[1]}`;
  return clean ? `${clean.charAt(0).toUpperCase()}${clean.slice(1)}` : clean;
}

function suggestedTarget(
  answers: PetitionGuideAnswers,
  decisionMaker = answers.primaryDecisionMaker,
): Pick<PetitionGuideDraft, 'target_name' | 'target_kind' | 'targetExplanation'> {
  const place = tidy(answers.geography || '');
  if (decisionMaker === 'organization') {
    return {
      target_name: place ? `The responsible organization in ${place}` : 'The responsible company or institution',
      target_kind: 'institution',
      targetExplanation: 'An organization or company appears to control the requested change. Replace this suggestion with its exact name before submitting.',
    };
  }
  if (decisionMaker === 'agency') {
    const label = answers.scope === 'federal' || answers.scope === 'national'
      ? 'The responsible federal agency'
      : answers.scope === 'state'
        ? `The responsible ${place || 'state'} agency`
        : `The responsible ${place || 'local'} agency`;
    return {
      target_name: label,
      target_kind: 'agency',
      targetExplanation: 'A government agency appears to administer or enforce this policy. Replace the suggestion with the agency\'s exact name if you know it.',
    };
  }
  if (decisionMaker === 'local_officials') {
    return {
      target_name: place ? `${place} elected officials` : 'The appropriate local elected officials',
      target_kind: 'official',
      targetExplanation: 'Local elected officials appear to control the requested action. Add the city, county, council, or official\'s exact name before submitting.',
    };
  }
  if (answers.scope === 'federal' || answers.scope === 'national') {
    return {
      target_name: 'United States Congress',
      target_kind: 'government_body',
      targetExplanation: decisionMaker === 'unsure'
        ? 'Civic Guide suggests Congress because this appears to require a nationwide legal or policy change. Review the target before submitting.'
        : 'Congress is the suggested target for a federal legislative change. Review whether a specific agency should also be named.',
    };
  }
  if (answers.scope === 'state') {
    return {
      target_name: place ? `${place} state legislature` : 'The appropriate state legislature',
      target_kind: 'government_body',
      targetExplanation: 'The state legislature is the suggested target for a statewide legal change. Add the state name before submitting.',
    };
  }
  return {
    target_name: place ? `${place} local government` : 'The appropriate local government body',
    target_kind: 'government_body',
    targetExplanation: 'A local government body is the suggested target. Add the exact city, county, council, or board before submitting.',
  };
}

function callToAction(tone: PetitionTone): string {
  if (tone === 'urgent') return 'We urgently call on';
  if (tone === 'firm') return 'We call on';
  return 'We respectfully call on';
}

export function buildPetitionGuideDraft(answers: PetitionGuideAnswers): PetitionGuideDraft {
  const title = polishPetitionTitle(answers.idea);
  const target = suggestedTarget(answers);
  const otherTargets = answers.decisionMakers
    .filter((decisionMaker) => decisionMaker !== answers.primaryDecisionMaker)
    .map((decisionMaker) => suggestedTarget(answers, decisionMaker).target_name)
    .filter((name) => name !== target.target_name);
  const action = lowerFirst(title);
  const affected = list(answers.audiences.map((audience) => audienceText[audience]));
  const reasons = answers.reasons.map((reason) => reasonText[reason]);
  const geography = tidy(answers.geography || '');
  const locationPhrase = geography ? ` in ${geography}` : '';
  const requestedAction = `${target.target_name} should ${action}. The decision-maker should publish the change, its effective date, and clear implementation guidance so the public can verify that the requested action has been completed.`;
  const summary = `${callToAction(answers.tone)} ${target.target_name} to ${action}. This change matters to ${affected}${locationPhrase} and should be handled through a clear, transparent public process.`;
  const description = [
    `We, the undersigned, ask ${target.target_name} to ${action}.`,
    `${reasons.map(sentence).join(' ')} This issue directly affects ${affected}${locationPhrase}.`,
    otherTargets.length > 0
      ? `This request may also require cooperation from ${list(otherTargets)}, but ${target.target_name} is the primary recipient of this petition.`
      : '',
    `We request a public decision, a practical implementation timeline, and an explanation of any steps required to carry out this change. The public should also be told which office is responsible and how progress will be reported.`,
    `Please act promptly and keep the affected community informed. We are asking for a specific, lawful civic action and a response that can be measured against the request above.`,
  ].filter(Boolean).join('\n\n');

  const targetExplanation = otherTargets.length > 0
    ? `${target.targetExplanation} Also consider sending a copy to ${list(otherTargets)}.`
    : target.targetExplanation;

  return {
    title,
    summary,
    description,
    requested_action: requestedAction,
    target_name: target.target_name,
    target_kind: target.target_kind,
    scope: answers.scope,
    geography: geography || undefined,
    issue_slug: answers.issueSlug || undefined,
    signature_goal: answers.scope === 'local' ? 100 : answers.scope === 'state' ? 500 : 1000,
    targetExplanation,
  };
}



