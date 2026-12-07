import { describe, expect, it } from 'vitest';
import type { PromiseItem } from '../api/civic';
import { isSponsorRole, matchPromiseEvidence } from '../lib/promiseEvidence';

const basePromise: PromiseItem = {
  id: 1,
  person_id: 'chris_van_hollen',
  person_name: 'Chris Van Hollen',
  title: 'Lower prescription drug costs and expand affordable care',
  description: 'Improve health care affordability and access.',
  source_url: 'https://example.com/health',
  promise_date: null,
  category: 'healthcare',
  status: 'pending',
  retire_reason: null,
  progress: 0,
  confidence_score: null,
  hot_score: null,
  linked_bill_ids: [],
  linked_action_ids: [],
  milestones: [],
  created_at: '2026-12-04T00:00:00Z',
};

describe('matchPromiseEvidence', () => {
  it('recognizes both API sponsor role spellings', () => {
    expect(isSponsorRole('sponsor')).toBe(true);
    expect(isSponsorRole('sponsored')).toBe(true);
    expect(isSponsorRole('cosponsor')).toBe(false);
    expect(isSponsorRole('cosponsored')).toBe(false);
  });
  it('links directly relevant sponsored bills and exact recorded votes', () => {
    const result = matchPromiseEvidence(basePromise, [{
      bill_id: 's2057-119', role: 'sponsor', congress: 119, bill_type: 'S', bill_number: 2057,
      title: 'Easy Enrollment in Health Care Act', policy_area: 'Health', status: 'in_committee',
      latest_action: null, latest_action_date: '2025-06-12', summary: null, congress_url: null,
    }], [{
      vote_id: 581, congress: 119, chamber: 'Senate', roll_number: 251, vote_date: '2026-09-29',
      question: 'On the Motion to Proceed S.J.Res. 197', result: 'Motion Rejected', position: 'Yea',
      related_bill_congress: 119, related_bill_type: 'SJRES', related_bill_number: 197,
      bill_title: 'A resolution relating to Patient Protection and Affordable Care Act coverage rules',
      bill_summary: null, ai_summary: null,
    }]);

    expect(result.bills[0]).toMatchObject({ bill_id: 's2057-119', evidence_strength: 'Direct' });
    expect(result.votes[0]).toMatchObject({ vote_id: 581, bill_id: 'sjres197-119', position: 'Yea', evidence_strength: 'Direct' });
  });

  it('does not attach unrelated legislation based only on the candidate', () => {
    const result = matchPromiseEvidence(basePromise, [{
      bill_id: 's999-119', role: 'cosponsor', congress: 119, bill_type: 'S', bill_number: 999,
      title: 'Federal Courthouse Naming Act', policy_area: 'Government Operations', status: 'passed',
      latest_action: null, latest_action_date: '2026-01-02', summary: 'Names a federal building.', congress_url: null,
    }], []);
    expect(result.bills).toEqual([]);
  });

  it('requires explicit reviewed links for the Lawler reference record', () => {
    const lawlerPromise: PromiseItem = {
      ...basePromise,
      person_id: 'michael_lawler',
      person_name: 'Michael Lawler',
      title: 'Make healthcare more affordable and accessible',
      linked_bill_ids: ['hr1878-119'],
    };
    const activity = [{
      bill_id: 'hr1878-119', role: 'sponsor' as const, congress: 119, bill_type: 'HR', bill_number: 1878,
      title: 'IVF Access and Affordability Act', policy_area: 'Health', status: 'in_committee',
      latest_action: null, latest_action_date: '2025-03-05', summary: 'Creates a tax credit for fertility treatment.', congress_url: null,
    }, {
      bill_id: 'hr9999-119', role: 'cosponsor' as const, congress: 119, bill_type: 'HR', bill_number: 9999,
      title: 'General Health Care Access Act', policy_area: 'Health', status: 'in_committee',
      latest_action: null, latest_action_date: '2025-04-01', summary: 'Addresses health care affordability.', congress_url: null,
    }];
    const votes = [{
      vote_id: 700, congress: 119, chamber: 'House', roll_number: 50, vote_date: '2025-03-10',
      question: 'On Passage of H.R. 1878', result: 'Bill Passed', position: 'Yea',
      related_bill_congress: 119, related_bill_type: 'HR', related_bill_number: 1878,
      bill_title: 'IVF Access and Affordability Act', bill_summary: null, ai_summary: null,
    }];

    const result = matchPromiseEvidence(lawlerPromise, activity, votes);
    expect(result.bills).toHaveLength(1);
    expect(result.bills[0]).toMatchObject({
      bill_id: 'hr1878-119',
      evidence_strength: 'Direct',
      evidence_disposition: 'Supports',
    });
    expect(result.votes[0]).toMatchObject({
      bill_id: 'hr1878-119',
      evidence_disposition: 'Supports',
    });
    expect(result.assessment).toMatchObject({
      status: 'Supports promise',
      supporting_actions: 2,
      contradicting_actions: 0,
      alignment_percent: 100,
    });
  });

  it('treats a clear Nay vote on an advancing bill as contradictory', () => {
    const lawlerPromise: PromiseItem = {
      ...basePromise,
      person_id: 'michael_lawler',
      person_name: 'Michael Lawler',
      title: 'Make healthcare more affordable and accessible',
      linked_bill_ids: ['hr1878-119'],
    };
    const result = matchPromiseEvidence(lawlerPromise, [], [{
      vote_id: 701, congress: 119, chamber: 'House', roll_number: 51, vote_date: '2025-03-11',
      question: 'On Passage of H.R. 1878', result: 'Bill Failed', position: 'Nay',
      related_bill_congress: 119, related_bill_type: 'HR', related_bill_number: 1878,
      bill_title: 'IVF Access and Affordability Act', bill_summary: null, ai_summary: null,
    }]);

    expect(result.votes[0].evidence_disposition).toBe('Contradicts');
    expect(result.assessment).toMatchObject({
      status: 'Contradicts promise',
      supporting_actions: 0,
      contradicting_actions: 1,
      alignment_percent: 0,
    });
  });

  it('does not infer support from a procedural motion on a linked bill', () => {
    const lawlerPromise: PromiseItem = {
      ...basePromise,
      person_id: 'michael_lawler',
      person_name: 'Michael Lawler',
      title: 'Make healthcare more affordable and accessible',
      linked_bill_ids: ['hr1878-119'],
    };
    const result = matchPromiseEvidence(lawlerPromise, [], [{
      vote_id: 702, congress: 119, chamber: 'House', roll_number: 52, vote_date: '2025-03-12',
      question: 'On the Motion to Recommit H.R. 1878', result: 'Motion Rejected', position: 'Yea',
      related_bill_congress: 119, related_bill_type: 'HR', related_bill_number: 1878,
      bill_title: 'IVF Access and Affordability Act', bill_summary: null, ai_summary: null,
    }]);

    expect(result.votes[0].evidence_disposition).toBe('Related');
    expect(result.assessment).toMatchObject({
      status: 'Not assessed',
      supporting_actions: 0,
      contradicting_actions: 0,
      related_actions: 1,
      alignment_percent: null,
    });
  });
});
