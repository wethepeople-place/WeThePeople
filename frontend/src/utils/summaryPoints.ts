const BULLET_PREFIX = /^\s*(?:[-*\u2022\u25CF\u25E6]|\d{1,2}[.)])\s+/;
const SENTENCE_BOUNDARY = /(?<=[.!?])\s+(?=[A-Z0-9"'\u201C\u2018(])/;
const SUMMARY_PREFIX = /^AI-generated summary \(no CRS summary published yet\):\s*/i;

function cleanPoint(value: string): string {
  return value
    .replace(/<[^>]*>/g, ' ')
    .replace(BULLET_PREFIX, '')
    .replace(SUMMARY_PREFIX, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function shortenPoint(value: string, maxCharacters: number): string {
  if (value.length <= maxCharacters) return value;

  const candidate = value.slice(0, maxCharacters + 1);
  const lastSpace = candidate.lastIndexOf(' ');
  const cutAt = lastSpace >= Math.floor(maxCharacters * 0.72) ? lastSpace : maxCharacters;
  return `${candidate.slice(0, cutAt).replace(/[,:;\s]+$/, '')}\u2026`;
}

/**
 * Turn an official or editorial summary into a small number of scan-friendly
 * points. CRS summaries put the principal provisions first, so preserving
 * their order gives readers the main ideas without inventing new claims.
 */
export function summaryToPoints(
  summary: string | null | undefined,
  maxPoints = 5,
  maxCharacters = 180,
): string[] {
  if (!summary?.trim()) return [];

  const normalized = summary
    .replace(/\r/g, '')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/p>/gi, '\n')
    .replace(SUMMARY_PREFIX, '')
    .trim();

  let candidates = normalized
    .split(/\n+/)
    .map(cleanPoint)
    .filter(Boolean);

  // Most Congress/CRS summaries arrive as prose rather than a ready-made list.
  // Split prose into sentences while leaving already-bulleted summaries intact.
  if (candidates.length <= 1) {
    candidates = cleanPoint(normalized)
      .split(SENTENCE_BOUNDARY)
      .map(cleanPoint)
      .filter(Boolean);
  }

  // A few official summaries are one very long sentence containing clauses.
  // Semicolon splitting keeps the wording intact while avoiding a text wall.
  if (candidates.length <= 1 && candidates[0]?.length > maxCharacters) {
    candidates = candidates[0]
      .split(/;\s+(?=[A-Z0-9])/)
      .map(cleanPoint)
      .filter(Boolean);
  }

  const unique: string[] = [];
  const seen = new Set<string>();
  for (const candidate of candidates) {
    const point = shortenPoint(candidate, maxCharacters);
    const key = point.toLocaleLowerCase();
    if (!point || seen.has(key)) continue;
    seen.add(key);
    unique.push(point);
    if (unique.length >= maxPoints) break;
  }

  return unique;
}

export function billSummaryToPoints(
  summary: string | null | undefined,
  title = '',
  maxPoints = 5,
  maxCharacters = 180,
): string[] {
  const original = summary?.trim() || '';
  const normalized = original.replace(/\s+/g, ' ');
  const normalizedTitle = title.replace(/\s+/g, ' ').trim();

  if (normalizedTitle && normalized.toLowerCase().startsWith(normalizedTitle.toLowerCase())) {
    return summaryToPoints(normalized.slice(normalizedTitle.length).trim(), maxPoints, maxCharacters);
  }

  // Keep source newlines when there is no repeated title so existing subject
  // and bullet lists remain separate scan-friendly points.
  return summaryToPoints(original, maxPoints, maxCharacters);
}
