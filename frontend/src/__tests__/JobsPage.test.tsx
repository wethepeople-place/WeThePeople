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

  expect(await screen.findByRole('heading', { name: 'Find work that serves the public.' })).toBeTruthy();
  expect(screen.getByRole('main').className).toContain('modern-theme-page');
  const headings = await screen.findAllByRole('heading', { level: 3 });
  expect(headings.findIndex((node) => node.textContent === 'Newer role')).toBeLessThan(headings.findIndex((node) => node.textContent === 'Older role'));

  fireEvent.change(screen.getByRole('combobox', { name: 'Sort jobs' }), { target: { value: 'oldest' } });
  const reordered = screen.getAllByRole('heading', { level: 3 });
  expect(reordered.findIndex((node) => node.textContent === 'Older role')).toBeLessThan(reordered.findIndex((node) => node.textContent === 'Newer role'));
  expect(screen.getByText('Showing 2 of 2 loaded listings \u00b7 10,000 current public openings')).toBeTruthy();
});

it('loads topic-specific jobs when the topic filter changes', async () => {
  render(<MemoryRouter initialEntries={['/jobs']}><JobsPage /></MemoryRouter>);
  await screen.findByText('Newer role');
  fireEvent.change(screen.getByRole('combobox', { name: 'Filter jobs by topic' }), { target: { value: 'immigration' } });
  await waitFor(() => expect(fetchFederalJobsDirectory).toHaveBeenLastCalledWith('immigration'));
});

it('lets the jobs filter panel scroll away on mobile and keeps it sticky on desktop', async () => {
  render(<MemoryRouter initialEntries={['/jobs']}><JobsPage /></MemoryRouter>);
  await screen.findByText('Newer role');

  const filters = screen.getByRole('region', { name: 'Filter and sort listings' });
  expect(filters.classList.contains('sticky')).toBe(false);
  expect(filters.classList.contains('md:sticky')).toBe(true);
});

it('keeps complete USAJOBS details available inside the Stitch job card', async () => {
  fetchFederalJobsDirectory.mockResolvedValueOnce({
    topic: { slug: 'immigration', title: 'Immigration' },
    total: 1,
    selection: 'topic-relevance',
    source: { url: 'https://www.usajobs.gov/', publisher: 'USAJOBS', retrieved_at: '2026-12-04T00:00:00Z' },
    jobs: [{
      ...job('Immigration Services Officer', '2026-12-01'),
      major_duties: 'Review immigration benefit applications. Interview applicants and document decisions.',
      qualifications: 'One year of specialized experience. https://www.usajobs.gov/qualifications/this-is-an-intentionally-long-unbroken-mobile-path',
      education: 'A bachelor degree may substitute for experience.',
      requirements: 'You must be a U.S. citizen. A background investigation is required.',
      required_documents: 'Resume. Supporting transcripts when using education.',
      benefits: 'Federal health, retirement, and leave benefits are available.',
      how_to_apply: 'Apply through USAJOBS and upload every required document.',
    }],
  });

  render(<MemoryRouter initialEntries={['/jobs?topic=immigration']}><JobsPage /></MemoryRouter>);

  expect(await screen.findByText('Immigration Services Officer')).toBeTruthy();
  fireEvent.click(screen.getByText('Job details'));
  const details = screen.getByText('Job details').closest('details');
  if (!details) throw new Error('Expected the Job details control to be inside a details element');
  expect(details.classList.contains('col-span-2')).toBe(true);
  expect(details.lastElementChild?.classList.contains('w-full')).toBe(true);
  expect(screen.getByRole('link', { name: 'View on USAJOBS' }).classList.contains('col-span-2')).toBe(true);
  expect(screen.getByRole('heading', { name: 'Responsibilities' })).toBeTruthy();
  expect(screen.getByRole('heading', { name: 'Qualifications' })).toBeTruthy();
  expect(screen.getByRole('heading', { name: 'Education' })).toBeTruthy();
  expect(screen.getByRole('heading', { name: 'Requirements' })).toBeTruthy();
  expect(screen.getByRole('heading', { name: 'Required documents' })).toBeTruthy();
  expect(screen.getByRole('heading', { name: 'Benefits' })).toBeTruthy();
  expect(screen.getByRole('heading', { name: 'How to apply' })).toBeTruthy();
  const longQualification = screen.getByText(/intentionally-long-unbroken-mobile-path/);
  expect(longQualification.className).toContain('[overflow-wrap:anywhere]');
  expect(longQualification.closest('article')?.className).toContain('overflow-hidden');
});

