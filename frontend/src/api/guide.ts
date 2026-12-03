import { getApiBaseUrl } from './client';

const API_BASE = getApiBaseUrl();

export interface GuideAction {
  type: 'navigate';
  path: string;
  label?: string;
}

export interface GuideLink {
  path: string;
  label: string;
}

export interface GuideSource {
  label: string;
  url: string;
}

export interface GuideHistoryMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface GuideResponse {
  answer: string;
  action?: GuideAction | null;
  links: GuideLink[];
  suggestions: string[];
  sources: GuideSource[];
  cached: boolean;
}

function guideErrorMessage(payload: unknown): string {
  const fallback = 'Your guide is temporarily unavailable.';
  if (!payload || typeof payload !== 'object') return fallback;

  const detail = (payload as { detail?: unknown }).detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => (
        item && typeof item === 'object' && typeof (item as { msg?: unknown }).msg === 'string'
          ? (item as { msg: string }).msg
          : ''
      ))
      .filter(Boolean);
    if (messages.length > 0) return messages.join('; ');
  }
  return fallback;
}

export async function askGuide(
  question: string,
  context: { page: string },
  history: GuideHistoryMessage[] = [],
): Promise<GuideResponse> {
  const response = await fetch(`${API_BASE}/guide/ask`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, context, history: history.slice(-8) }),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(guideErrorMessage(payload));
  return {
    ...payload,
    links: Array.isArray(payload.links) ? payload.links : [],
    suggestions: Array.isArray(payload.suggestions) ? payload.suggestions : [],
    sources: Array.isArray(payload.sources) ? payload.sources : [],
  };
}

export async function getGuideRemaining(): Promise<{ remaining: number; limit: number }> {
  const response = await fetch(`${API_BASE}/guide/remaining`, { cache: 'no-store' });
  if (!response.ok) throw new Error('Guide availability could not be checked.');
  return response.json();
}
