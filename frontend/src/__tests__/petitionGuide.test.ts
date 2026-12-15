import { describe, expect, it } from 'vitest';

import { buildPetitionGuideDraft, polishPetitionTitle } from '../lib/petitionGuide';

describe('petitionGuide', () => {
  it('turns a rough hemp-ban idea into a complete federal petition draft', () => {
    const draft = buildPetitionGuideDraft({
      idea: 'immideate reversal of hemp ban',
      scope: 'federal',
      decisionMaker: 'unsure',
      audience: 'workers',
      reason: 'jobs',
      tone: 'urgent',
    });

    expect(draft.title).toBe('Immediately reverse the hemp ban');
    expect(draft.target_name).toBe('United States Congress');
    expect(draft.target_kind).toBe('government_body');
    expect(draft.summary).toContain('urgently call on United States Congress');
    expect(draft.requested_action).toContain('publish the change');
    expect(draft.description).toContain('workers, small businesses, and local employers');
    expect(draft.signature_goal).toBe(1000);
  });

  it('uses the named place when suggesting a local target', () => {
    const draft = buildPetitionGuideDraft({
      idea: 'Add safer crossings near our schools',
      scope: 'local',
      geography: 'Baltimore County, Maryland',
      decisionMaker: 'local_officials',
      audience: 'families',
      reason: 'health',
      tone: 'respectful',
    });

    expect(draft.target_name).toBe('Baltimore County, Maryland elected officials');
    expect(draft.target_kind).toBe('official');
    expect(draft.geography).toBe('Baltimore County, Maryland');
    expect(draft.summary).toContain('families and caregivers');
  });

  it('polishes extra whitespace and trailing punctuation', () => {
    expect(polishPetitionTitle('  Protect   neighborhood parks!!! ')).toBe('Protect neighborhood parks');
  });
});

