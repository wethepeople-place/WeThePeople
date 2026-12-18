import { getApiBaseUrl } from './client';

export type IssueSource = { url: string; publisher: string; retrieved_at: string };
export type IssueSummary = {
  slug: string; title: string; summary: string | null;
  evidence_series_count: number; bill_count: number;
};
export type AgendaTopic = {
  slug: string; title: string; summary: string | null;
  agenda_number?: number | null;
  yes_count?: number; no_count?: number; total_count?: number;
  viewer_choice?: 'yes' | 'no' | null;
};
export type IssueAgenda = {
  total: number;
  items: AgendaTopic[];
  posting_topics: AgendaTopic[];
};
export type EvidenceObservation = {
  date: string; value: number; source_record_id: string | null; source: IssueSource;
};
export type EvidenceSeries = {
  key: string; title: string; unit: string;
  geography: { type: string; id: string };
  source: IssueSource; observations: EvidenceObservation[]; context_note?: string;
};
export type IssueBill = {
  bill_id: string; congress: number; bill_type: string; bill_number: number;
  title: string | null; policy_area: string | null;
  phase: 'past' | 'current' | 'upcoming' | 'enacted'; status_bucket: string | null;
  status_reason: string | null; latest_action_text: string | null;
  latest_action_date: string | null; relevance_note: string | null;
  summary_text?: string | null; subjects_json?: string[]; summary_source?: 'crs' | 'ai' | 'unavailable' | null; source: IssueSource;
};
export type IssueBillsResponse = {
  issue_slug: string; total: number; bills: IssueBill[];
};
export type IssueVideo = {
  video_id: string; content_origin: 'reviewed' | 'community'; caption: string; creator_label: string;
  transcript?: string | null; media_url?: string; published_at?: string;
  delivery?: { mode?: 'official_embed' | 'hosted_video' | 'link_out'; provider: string | null; provider_video_id: string | null; poster_url: string | null; canonical_url?: string; source_label?: string | null; development_only?: boolean } | null;
  accessibility?: { text_kind: 'overview' | 'transcript'; official_transcript_url: string; official_transcript_label: string; overview_points?: string[]; development_only: boolean } | null;
  source?: { url: string; publisher: string };
  bills?: Array<{ bill_id: string; title: string | null }>;
  discussion_count?: number; like_count?: number; liked?: boolean; saved?: boolean;
  issue: { slug: string; title: string };
};
export type FederalJob = {
  control_number: string; announcement_number: string;
  position_title: string; organization_name: string; department_name: string;
  salary_min: string; salary_max: string; salary_frequency: string;
  location: string; locations: string[]; remote: boolean;
  pay_plan: string; grade_low: string; grade_high: string; promotion_potential: string;
  schedule_type: string; appointment_type: string; service_type: string;
  start_date: string; end_date: string; closing_type: string; position_status: string;
  who_may_apply: string; hiring_paths: string[]; openings: string;
  job_categories: Array<{ name: string; code: string }>; job_series: string[];
  travel_required: string; telework_eligible: boolean | null;
  security_clearance: string; supervisory: boolean | null;
  drug_test_required: boolean | null; relocation_reimbursed: boolean | null;
  job_summary: string; major_duties: string; qualifications: string;
  education: string; requirements: string; key_requirements: string[];
  evaluations: string; required_documents: string; benefits: string; benefits_url: string;
  how_to_apply: string; what_to_expect_next: string; other_information: string;
  video_url: string; apply_url: string; url: string;
};
export type FederalJobsDirectory = {
  topic: { slug: string; title: string } | null;
  total: number;
  jobs: FederalJob[];
  selection: 'all-current-public' | 'topic-relevance';
  source: IssueSource;
};

async function read<T>(path: string): Promise<T> {
  const token = typeof window !== 'undefined' ? localStorage.getItem('wtp_access_token') : null;
  const response = await fetch(`${getApiBaseUrl()}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!response.ok) throw new Error(response.status === 404 ? 'Issue not found' : 'Issue data is unavailable');
  return response.json() as Promise<T>;
}

export function fetchIssueAgenda() {
  return read<IssueAgenda>('/issues');
}

export async function updateAgendaImportance(slug: string, choice: 'yes' | 'no') {
  const token = typeof window !== 'undefined' ? localStorage.getItem('wtp_access_token') : null;
  const response = await fetch(`${getApiBaseUrl()}/issues/${encodeURIComponent(slug)}/importance`, {
    method: 'PUT',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ choice }),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: response.statusText }));
    throw new Error(error.detail || 'Your answer could not be saved');
  }
  return response.json() as Promise<{
    issue_slug: string; yes_count: number; no_count: number; total_count: number;
    viewer_choice: 'yes' | 'no';
  }>;
}

export async function fetchFederalJobsDirectory(topic?: string) {
  const query = topic ? `?topic=${encodeURIComponent(topic)}&limit=100` : '?limit=100';
  const path = `/issues/federal-jobs/directory${query}`;
  if (typeof window === 'undefined' || window.location.hostname !== 'wethepeople.place') {
    return read<FederalJobsDirectory>(path);
  }
  const response = await fetch(`https://api.wethepeople.place${path}`);
  if (!response.ok) throw new Error('Federal jobs are temporarily unavailable');
  return response.json() as Promise<FederalJobsDirectory>;
}

export function fetchIssueBills(slug: string) {
  return read<IssueBillsResponse>(`/issues/${encodeURIComponent(slug)}/bills`);
}

export function fetchIssueSummary(slug: string) {
  return read<IssueSummary>(`/issues/${encodeURIComponent(slug)}`);
}

export function fetchIssueEvidence(slug: string) {
  return read<{ issue_slug: string; total: number; series: EvidenceSeries[] }>(`/issues/${encodeURIComponent(slug)}/evidence`);
}

export function fetchIssueMoney(slug: string) {
  return read<{ issue_slug: string; series: EvidenceSeries }>(`/issues/${encodeURIComponent(slug)}/money`);
}

export function fetchIssueVideos(slug: string) {
  return read<{ total: number; videos: IssueVideo[] }>(`/videos?limit=25&issue_slug=${encodeURIComponent(slug)}`);
}

export function fetchIssueFederalJobs(slug: string) {
  return read<{ total: number; jobs: FederalJob[]; source: IssueSource }>(`/issues/${encodeURIComponent(slug)}/federal-jobs`);
}

export async function fetchIssueSupplemental(slug: string) {
  const [evidence, money, bills, feed, federalJobs] = await Promise.all([
    fetchIssueEvidence(slug).then((value) => ({ value, available: true })).catch(() => ({ value: { series: [] as EvidenceSeries[] }, available: false })),
    fetchIssueMoney(slug).then((value) => ({ value, available: true })).catch(() => ({ value: { series: null as EvidenceSeries | null }, available: false })),
    fetchIssueBills(slug).then((value) => ({ value, available: true })).catch(() => ({ value: { total: 0, bills: [] as IssueBill[] }, available: false })),
    fetchIssueVideos(slug).then((value) => ({ value, available: true })).catch(() => ({ value: { total: 0, videos: [] as IssueVideo[] }, available: false })),
    fetchIssueFederalJobs(slug).then((value) => ({ value, available: true })).catch(() => ({ value: { total: 0, jobs: [] as FederalJob[], source: null }, available: false })),
  ]);
  return {
    evidence: evidence.value.series,
    moneySeries: money.value.series,
    bills: bills.value.bills,
    billTotal: bills.value.total || bills.value.bills.length,
    videos: feed.value.videos,
    videoTotal: feed.value.total,
    federalJobs: federalJobs.value.jobs,
    federalJobTotal: federalJobs.value.total,
    federalJobsSource: federalJobs.value.source,
    availability: { evidence: evidence.available, money: money.available, bills: bills.available, videos: feed.available, federalJobs: federalJobs.available },
  };
}

export async function fetchIssueDetail(slug: string) {
  const summary = await fetchIssueSummary(slug);
  const supplemental = await fetchIssueSupplemental(slug);
  return { summary, ...supplemental };
}




