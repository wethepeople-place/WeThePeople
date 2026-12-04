import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';

import type { FederalJob } from '../api/issues';
import JobsPage from '../pages/JobsPage';

const { fetchIssueAgenda, fetchFederalJobsDirectory } = vi.hoisted(() => ({
  fetchIssueAgenda: vi.fn(),
  fetchFederalJobsDirectory: vi.fn(),
}));

vi.mock('../api/issues', async () => {
  const actual = await vi.importActual('../api/issues');
  return { ...actual, fetchIssueAgenda, fetchFederalJobsDirectory };
});

function job(title: string, posted: string): FederalJob {
  return {
    control_number: title, announcement_number: title, position_title: title,
    organization_name: 'Example Agency', department_name: 'Example Department',
    salary_min: '80000', salary_max: '100000', salary_frequency: 'Per Year',
    location: 'Washington, District of Columbia', locations: [], remote: false,
    pay_plan: 'GS', grade_low: '9', grade_high: '11', promotion_potential: '12',
    schedule_type: 'Full-time', appointment_type: 'Permanent', service_type: 'Competitive',
    start_date: posted, end_date: '2027-01-31', closing_type: '', position_status: 'Open',
    who_may_apply: 'Open to the public', hiring_paths: [], openings: '1',
    job_categories: [], job_series: [], travel_required: '', telework_eligible: null,
    security_clearance: '', supervisory: false, drug_test_required: false,
    relocation_reimbursed: false, job_summary: '', major_duties: '', qualifications: '',
    education: '', requirements: '', key_requirements: [], evaluations: '',
    required_documents: '', benefits: '', benefits_url: '', how_to_apply: '',
    what_to_expect_next: '', other_information: '', video_url: '', apply_url: '',
    url: `https://www.usajobs.gov/job/${title}`,
  };
}

beforeEach(() => {
  fetchIssueAgenda.mockReset().mockResolvedValue({ items: [{ slug: 'immigration', title: 'Immigration' }] });
  fetchFederalJobsDirectory.mockReset().mockResolvedValue({
    topic: null, total: 10000, selection: 'all-current-public',
    source: { url: 'https://www.usajobs.gov/', publisher: 'USAJOBS', retrieved_at: '2026-12-04T00:00:00Z' },
    jobs: [job('Older role', '2026-11-01'), job('Newer role', '2026-12-01')],
  });
});

it('opens a dedicated jobs directory and sorts loaded listings by date posted', async () => {
  render(<MemoryRouter initialEntries={['/jobs']}><JobsPage /></MemoryRouter>);

  expect(await screen.findByRole('heading', { name: 'Find federal jobs' })).toBeTruthy();
  const headings = await screen.findAllByRole('heading');
  expect(headings.findIndex((node) => node.textContent === 'Newer role')).toBeLessThan(headings.findIndex((node) => node.textContent === 'Older role'));

  fireEvent.change(screen.getByRole('combobox', { name: 'Sort jobs' }), { target: { value: 'oldest' } });
  const reordered = screen.getAllByRole('heading');
  expect(reordered.findIndex((node) => node.textContent === 'Older role')).toBeLessThan(reordered.findIndex((node) => node.textContent === 'Newer role'));
  expect(screen.getByText('10,000 current public listings. 2 loaded for browsing.')).toBeTruthy();
});

it('loads topic-specific jobs when the topic filter changes', async () => {
  render(<MemoryRouter initialEntries={['/jobs']}><JobsPage /></MemoryRouter>);
  await screen.findByText('Newer role');
  fireEvent.change(screen.getByRole('combobox', { name: 'Filter jobs by topic' }), { target: { value: 'immigration' } });
  await waitFor(() => expect(fetchFederalJobsDirectory).toHaveBeenLastCalledWith('immigration'));
});

it('formats complete job details into readable dropdowns and bullet points', async () => {
  fetchFederalJobsDirectory.mockResolvedValueOnce({
    topic: { slug: 'immigration', title: 'Immigration' },
    total: 1,
    selection: 'topic-match',
    source: { url: 'https://www.usajobs.gov/', publisher: 'USAJOBS', retrieved_at: '2026-12-04T00:00:00Z' },
    jobs: [{
      ...job('Immigration Services Officer', '2026-12-01'),
      job_summary: 'Help administer lawful immigration services for the public.',
      major_duties: 'Review immigration benefit applications. Interview applicants and document decisions.',
      qualifications: 'Minimum qualifications: One year of specialized experience. Desired qualifications: Experience reviewing federal records.',
      education: 'A bachelor degree may substitute for experience at the qualifying grade.',
      requirements: 'You must be a U.S. citizen. A background investigation is required.',
      required_documents: 'Resume. Supporting transcripts when using education.',
      benefits: 'Federal health, retirement, and leave benefits are available.',
      how_to_apply: 'Apply through USAJOBS and upload every required document.',
    }],
  });

  render(<MemoryRouter initialEntries={['/jobs?topic=immigration']}><JobsPage /></MemoryRouter>);

  expect(await screen.findByText('Dec 1, 2026')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'View full job details' }));
  expect(screen.getByRole('heading', { name: 'Quick plain-language highlights' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Major duties' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Qualifications and experience' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Education' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Required documents' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Benefits' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'How to apply' })).toBeTruthy();

  fireEvent.click(screen.getByRole('button', { name: 'Qualifications and experience' }));
  const qualifications = screen.getByLabelText('Qualifications and experience official text');
  expect(qualifications.querySelectorAll('h5')).toHaveLength(2);
  expect(qualifications.querySelectorAll('p')).toHaveLength(2);
  expect(qualifications.querySelectorAll('span[aria-hidden="true"]')).toHaveLength(2);
});
