import { describe, expect, it } from 'vitest';
import type { PromiseItem } from '../api/civic';
import { matchPromiseEvidence } from '../lib/promiseEvidence';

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
});
