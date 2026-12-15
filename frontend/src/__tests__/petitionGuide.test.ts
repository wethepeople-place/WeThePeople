import { describe, expect, it } from 'vitest';

import { buildPetitionGuideDraft, guideAnswersFromAnalysis, polishPetitionTitle } from '../lib/petitionGuide';

describe('petitionGuide', () => {
  it('turns a rough hemp-ban idea into a complete federal petition draft', () => {
    const draft = buildPetitionGuideDraft({
      idea: 'immideate reversal of hemp ban',
      scope: 'federal',
      issueSlug: 'hemp-cannabis',
      decisionMakers: ['unsure'],
      primaryDecisionMaker: 'unsure',
      audiences: ['workers'],
      reasons: ['jobs'],
      tone: 'urgent',
    });

    expect(draft.title).toBe('Immediately reverse the hemp ban');
    expect(draft.target_name).toBe('United States Congress');
    expect(draft.target_kind).toBe('government_body');
    expect(draft.summary).toContain('urgently call on United States Congress');
    expect(draft.requested_action).toContain('publish the change');
    expect(draft.description).toContain('workers, small businesses, and local employers');
    expect(draft.signature_goal).toBe(1000);
    expect(draft.issue_slug).toBe('hemp-cannabis');
  });

  it('uses the named place when suggesting a local target', () => {
    const draft = buildPetitionGuideDraft({
      idea: 'Add safer crossings near our schools',
      scope: 'local',
      geography: 'Baltimore County, Maryland',
      decisionMakers: ['local_officials'],
      primaryDecisionMaker: 'local_officials',
      audiences: ['families'],
      reasons: ['health'],
      tone: 'respectful',
    });

    expect(draft.target_name).toBe('Baltimore County, Maryland elected officials');
    expect(draft.target_kind).toBe('official');
    expect(draft.geography).toBe('Baltimore County, Maryland');
    expect(draft.summary).toContain('families and caregivers');
  });

  it('combines several affected groups and reasons while keeping one primary recipient', () => {
    const draft = buildPetitionGuideDraft({
      idea: 'Protect hemp jobs and patient access',
      scope: 'federal',
      decisionMakers: ['agency', 'lawmakers'],
      primaryDecisionMaker: 'agency',
      audiences: ['workers', 'patients'],
      reasons: ['jobs', 'health', 'rights'],
      tone: 'firm',
    });

    expect(draft.target_name).toBe('The responsible federal agency');
    expect(draft.targetExplanation).toContain('United States Congress');
    expect(draft.summary).toContain('workers, small businesses, and local employers');
    expect(draft.summary).toContain('patients, caregivers, and health professionals');
    expect(draft.description).toContain('threatens jobs');
    expect(draft.description).toContain('protect health and safety');
    expect(draft.description).toContain('basic freedoms');
    expect(draft.description).toContain('United States Congress');
    expect(draft.description).toContain('primary recipient');
  });

  it('turns AI analysis into editable guide answers without losing the idea', () => {
    const answers = guideAnswersFromAnalysis('  Immediate reversal of the hemp ban  ', {
      scope: 'federal',
      geography: null,
      issue_slug: 'hemp-cannabis',
      decision_makers: ['lawmakers', 'agency'],
      primary_decision_maker: 'lawmakers',
      audiences: ['workers', 'patients'],
      reasons: ['jobs', 'health', 'rights'],
      tone: 'urgent',
      confidence: 'medium',
      rationale: 'The jurisdiction needs confirmation.',
      clarification_questions: ['Is this federal or state?'],
      source: 'ai',
    });

    expect(answers.idea).toBe('Immediate reversal of the hemp ban');
    expect(answers.decisionMakers).toEqual(['lawmakers', 'agency']);
    expect(answers.primaryDecisionMaker).toBe('lawmakers');
    expect(answers.audiences).toEqual(['workers', 'patients']);
    expect(answers.reasons).toEqual(['jobs', 'health', 'rights']);
    expect(answers.issueSlug).toBe('hemp-cannabis');
  });

  it('polishes extra whitespace and trailing punctuation', () => {
    expect(polishPetitionTitle('  Protect   neighborhood parks!!! ')).toBe('Protect neighborhood parks');
  });
});



