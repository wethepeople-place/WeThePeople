import { describe, expect, it } from 'vitest';

import { actPetitionSearchPath, newPetitionPath, petitionSearchFromParams, petitionSearchPath } from '../lib/petitionSearch';

describe('petition topic search', () => {
  it('carries a feed topic into the ACT page petition section', () => {
    expect(actPetitionSearchPath('hemp-cannabis', 'Hemp & Cannabis'))
      .toBe('/act?topic=hemp-cannabis&q=Hemp+%26+Cannabis#act-option-petitions');
  });

  it('carries a feed topic to the petition directory', () => {
    expect(petitionSearchPath('hemp-cannabis', 'Hemp & Cannabis'))
      .toBe('/act/petitions?topic=hemp-cannabis&q=Hemp+%26+Cannabis');
  });

  it('reads the topic filter and visible search label from the URL', () => {
    expect(petitionSearchFromParams(new URLSearchParams('topic=hemp-cannabis&q=Hemp+%26+Cannabis')))
      .toEqual({ topicSlug: 'hemp-cannabis', query: 'Hemp & Cannabis' });
  });

  it('preserves the topic when starting a petition from empty results', () => {
    expect(newPetitionPath('hemp-cannabis', 'Hemp & Cannabis'))
      .toBe('/act/petitions/new?topic=hemp-cannabis&q=Hemp+%26+Cannabis');
  });
});

