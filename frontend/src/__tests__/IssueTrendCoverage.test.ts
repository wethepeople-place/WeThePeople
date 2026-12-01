import { describe, expect, it } from 'vitest';

import { AGENDA_TOPIC_SLUGS, ISSUE_TRENDS } from '../data/issueTrends';

const agendaTopics = [
  'immigration',
  'economy',
  'health-care-reform',
  'cost-of-living',
  'inflation',
  'housing-rent',
  'education-student-debt',
  'jobs-unemployment',
  'poverty-hunger-homelessness',
  'taxes',
  'climate-environment',
  'crime-violence',
  'health-care-costs',
  'food-costs-security',
  'federal-budget-debt',
  'welfare-entitlements',
  'wages',
  'government-corruption',
  'social-security',
  'trade-tariffs',
];

describe('Agenda chart coverage', () => {
  it('provides a sourced five-year statistic trend for every agenda topic', () => {
    expect(AGENDA_TOPIC_SLUGS).toEqual(agendaTopics);
    expect(Object.keys(ISSUE_TRENDS)).toEqual(agendaTopics);

    for (const slug of agendaTopics) {
      const series = ISSUE_TRENDS[slug];
      expect(series.observations).toHaveLength(5);
      expect(series.source.url).toMatch(/^https:\/\//);
      expect(series.source.publisher.length).toBeGreaterThan(0);
      expect(series.observations.every((item) => Number.isFinite(item.value))).toBe(true);
    }
  });
});
