export type PetitionSearchState = {
  topicSlug: string;
  query: string;
};

function clean(value: string | null, maxLength = 100) {
  return (value || '').trim().slice(0, maxLength);
}

export function actPetitionSearchPath(topicSlug: string, topicLabel?: string | null) {
  const slug = clean(topicSlug);
  const query = clean(topicLabel || topicSlug);
  const params = new URLSearchParams();
  if (slug) params.set('topic', slug);
  if (query) params.set('q', query);
  const search = params.toString();
  return `/act${search ? `?${search}` : ''}#act-option-petitions`;
}

export function petitionSearchPath(topicSlug: string, topicLabel?: string | null) {
  const slug = clean(topicSlug);
  const query = clean(topicLabel || topicSlug);
  const params = new URLSearchParams();
  if (slug) params.set('topic', slug);
  if (query) params.set('q', query);
  const search = params.toString();
  return `/act/petitions${search ? `?${search}` : ''}`;
}

export function petitionSearchFromParams(params: URLSearchParams): PetitionSearchState {
  return {
    topicSlug: clean(params.get('topic')),
    query: clean(params.get('q')),
  };
}

export function newPetitionPath(topicSlug: string, topicLabel?: string | null) {
  const slug = clean(topicSlug);
  const query = clean(topicLabel || topicSlug);
  const params = new URLSearchParams();
  if (slug) params.set('topic', slug);
  if (query) params.set('q', query);
  const search = params.toString();
  return `/act/petitions/new${search ? `?${search}` : ''}`;
}

