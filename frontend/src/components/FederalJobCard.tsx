import { useEffect, useState } from 'react';
import { ChevronDown, ChevronUp, ExternalLink } from 'lucide-react';

import type { FederalJob } from '../api/issues';

const date = (value: string) => new Intl.DateTimeFormat('en-US', {
  year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC',
}).format(new Date(value));

function jobDate(value?: string) {
  if (!value) return 'Not listed';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : date(value);
}

function jobSalary(job: FederalJob) {
  const minimum = job.salary_min ? Number(job.salary_min) : Number.NaN;
  const maximum = job.salary_max ? Number(job.salary_max) : Number.NaN;
  const currency = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 });
  if (!Number.isFinite(minimum) && !Number.isFinite(maximum)) return 'See USAJOBS';
  const range = Number.isFinite(minimum) && Number.isFinite(maximum) && minimum !== maximum
    ? `${currency.format(minimum)}–${currency.format(maximum)}`
    : currency.format(Number.isFinite(minimum) ? minimum : maximum);
  return job.salary_frequency ? `${range} · ${job.salary_frequency}` : range;
}

function jobGrade(job: FederalJob) {
  const grade = job.grade_low && job.grade_high && job.grade_low !== job.grade_high
    ? `${job.grade_low}–${job.grade_high}`
    : job.grade_low || job.grade_high;
  return [job.pay_plan, grade].filter(Boolean).join(' ') || 'Not listed';
}

function JobFact({ label, value, important = false }: { label: string; value: string; important?: boolean }) {
  return <div className={`rounded-xl border p-3 ${important ? 'border-sky-200 bg-sky-50' : 'border-slate-200 bg-slate-50'}`}>
    <p className="text-xs font-black uppercase tracking-[.1em] text-slate-500">{label}</p>
    <p className={`mt-1 text-sm font-bold leading-5 ${important ? 'text-[#075b9b]' : 'text-slate-900'}`}>{value}</p>
  </div>;
}

function shortJobSentence(value: string) {
  const clean = value
    .replace(/^[\s•*-]+/, '')
    .replace(/\s+/g, ' ')
    .trim();
  if (!clean) return '';
  const words = clean.split(' ');
  if (words.length > 24) return `${words.slice(0, 24).join(' ')}…`;
  return /[.!?]$/.test(clean) ? clean : `${clean}.`;
}

function jobSentences(value?: string) {
  if (!value) return [];
  return value
    .replace(/\r/g, '\n')
    .split(/\n+|(?<=[.!?])\s+(?=[A-Z0-9])/)
    .map(shortJobSentence)
    .filter((sentence) => sentence.length >= 18)
    .filter((sentence) => !/^(the responsibilities described|the qualifications for this position must be met|please read the following)/i.test(sentence));
}

function jobHighlights(job: FederalJob) {
  const candidates = [
    ...jobSentences(job.job_summary).slice(0, 1),
    ...jobSentences(job.major_duties).slice(0, 3),
    ...(job.key_requirements || []).flatMap((item) => jobSentences(item)).slice(0, 2),
    ...jobSentences(job.qualifications).slice(0, 2),
    ...jobSentences(job.requirements).slice(0, 2),
  ];
  const seen = new Set<string>();
  return candidates.filter((sentence) => {
    const key = sentence.toLowerCase();
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  }).slice(0, 6);
}

type JobDetailBlock = { kind: 'heading' | 'bullet'; text: string };

const JOB_DETAIL_LABEL = /^(GS-\d{1,2}|typical assignments include|salary|duty locations|note|experience|specialized experience|education|conditions of employment|requirements|required documents|how you will be evaluated|how to apply|what to expect next)$/i;
const JOB_DUTY_START = /\s+(?=(?:Analyzing|Completing|Conducting|Detecting|Developing|Ensuring|Evaluating|Exercising|Identifying|Interpreting|Maintaining|Patrolling|Performing|Planning|Preparing|Preventing|Providing|Researching|Reviewing|Serving|Upholding|Using|Writing)\b)/g;

function jobDetailBlocks(text: string): JobDetailBlock[] {
  const prepared = text
    .replace(/\r/g, '\n')
    .replace(/\s+(?=(?:GS-\d{1,2}|Typical assignments include|Salary|Duty Locations|NOTE|Conditions of Employment|Required Documents|How You Will Be Evaluated|How to Apply|What to Expect Next):)/g, '\n')
    .replace(JOB_DUTY_START, '\n');
  const pieces = prepared
    .split(/\n+|(?<=[.!?])\s+(?=[A-Z0-9*$])|(?<=;)\s+(?=[A-Za-z])/)
    .map((piece) => piece.replace(/\s+/g, ' ').trim())
    .filter(Boolean);
  const blocks: JobDetailBlock[] = [];

  for (const piece of pieces) {
    const labeled = piece.match(/^([^.!?]{2,70}):\s*(.*)$/);
    if (labeled && (JOB_DETAIL_LABEL.test(labeled[1].trim()) || labeled[1].trim().split(/\s+/).length <= 7)) {
      blocks.push({ kind: 'heading', text: labeled[1].trim() });
      if (labeled[2].trim()) blocks.push({ kind: 'bullet', text: labeled[2].trim() });
      continue;
    }
    blocks.push({ kind: 'bullet', text: piece });
  }
  return blocks;
}

function JobTextSection({
  title,
  text,
  expanded,
  onToggle,
}: {
  title: string;
  text: string;
  expanded: boolean;
  onToggle: () => void;
}) {
  const blocks = jobDetailBlocks(text);
  return <section className="border-t border-slate-200 first:border-t-0">
    <button
      type="button"
      aria-expanded={expanded}
      className="flex min-h-12 w-full items-center justify-between gap-3 py-3 text-left text-sm font-black text-[#164d78] outline-none focus-visible:ring-4 focus-visible:ring-inset focus-visible:ring-sky-200"
      onClick={onToggle}
    >
      <span>{title}</span>
      {expanded ? <ChevronUp className="h-4 w-4 shrink-0" aria-hidden="true" /> : <ChevronDown className="h-4 w-4 shrink-0" aria-hidden="true" />}
    </button>
    {expanded && <div className="space-y-2 pb-4" aria-label={`${title} official text`}>
      {blocks.map((block, index) => block.kind === 'heading'
        ? <h5 key={`${block.text}-${index}`} className="pt-2 text-sm font-black text-slate-950 first:pt-0">{block.text}</h5>
        : <div key={`${block.text}-${index}`} className="flex items-start gap-2.5 text-sm leading-6 text-slate-700">
          <span className="mt-[.65rem] h-1.5 w-1.5 shrink-0 rounded-full bg-[#245b87]" aria-hidden="true" />
          <p>{block.text}</p>
        </div>)}
    </div>}
  </section>;
}

export default function FederalJobCard({
  job,
  expanded,
  onToggle,
  topicLabel,
  showPosted = false,
}: {
  job: FederalJob;
  expanded: boolean;
  onToggle: () => void;
  topicLabel?: string;
  showPosted?: boolean;
}) {
  const [openSection, setOpenSection] = useState<string | null>(null);
  useEffect(() => {
    if (!expanded) setOpenSection(null);
  }, [expanded]);

  const fullSections = [
    ['Locations', job.locations?.length > 1 ? job.locations.join('\n') : ''],
    ['Key requirements', job.key_requirements?.join('\n')],
    ['Job summary', job.job_summary],
    ['Major duties', job.major_duties],
    ['Qualifications and experience', job.qualifications],
    ['Education', job.education],
    ['Conditions of employment', job.requirements],
    ['Required documents', job.required_documents],
    ['How candidates are evaluated', job.evaluations],
    ['Benefits', job.benefits],
    ['How to apply', job.how_to_apply],
    ['What happens next', job.what_to_expect_next],
    ['Other information', job.other_information],
  ]
    .filter((section): section is [string, string] => Boolean(section[1]));
  const highlights = jobHighlights(job);
  const extraFacts = [
    job.remote ? 'Remote position' : '',
    job.telework_eligible === true ? 'Telework eligible' : job.telework_eligible === false ? 'Not telework eligible' : '',
    job.openings ? `${job.openings} opening${job.openings === '1' ? '' : 's'}` : '',
    job.travel_required ? `Travel: ${job.travel_required}` : '',
    job.security_clearance ? `Clearance: ${job.security_clearance}` : '',
    job.promotion_potential ? `Promotion potential: ${job.promotion_potential}` : '',
    job.drug_test_required === true ? 'Drug test required' : '',
    job.relocation_reimbursed === true ? 'Relocation reimbursed' : '',
  ].filter(Boolean);

  return <article className="w-full rounded-2xl border border-slate-200 bg-white p-5 shadow-[0_12px_32px_rgba(15,23,42,.06)] sm:p-6">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        <p className="text-xs font-bold uppercase tracking-wider text-[#245b87]">{job.organization_name || job.department_name}</p>
        <h2 className="mt-2 text-xl font-black leading-7 text-slate-950">{job.position_title}</h2>
        <p className="mt-2 text-sm leading-6 text-slate-600">{job.location || 'Location listed on USAJOBS'}</p>
      </div>
      {topicLabel && <span className="rounded-full bg-[#e8f3fc] px-3 py-1 text-xs font-black text-[#164d78]">{topicLabel}</span>}
    </div>

    <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
      <JobFact label="Pay" value={jobSalary(job)} important />
      {showPosted && <JobFact label="Posted" value={jobDate(job.start_date)} />}
      <JobFact label="Apply by" value={jobDate(job.end_date)} important />
      <JobFact label="Work schedule" value={job.schedule_type || 'Not listed'} />
      <JobFact label="Appointment" value={job.appointment_type || 'Not listed'} />
      <JobFact label="Who may apply" value={job.who_may_apply || job.hiring_paths?.join(', ') || 'Open to the public'} />
      <JobFact label="Pay plan / grade" value={jobGrade(job)} />
    </div>

    {extraFacts.length > 0 && <div className="mt-3 flex flex-wrap gap-2">{extraFacts.map((fact) => <span key={fact} className="rounded-full border border-slate-200 bg-white px-3 py-1.5 text-xs font-bold text-slate-700">{fact}</span>)}</div>}

    <button
      type="button"
      aria-expanded={expanded}
      className="mt-4 flex min-h-12 w-full items-center justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50 px-4 py-3.5 text-left text-sm font-black text-[#164d78] outline-none hover:bg-slate-100 focus-visible:ring-4 focus-visible:ring-sky-200"
      onClick={onToggle}
    >
      <span>{expanded ? 'Hide job details' : 'View full job details'}</span>
      {expanded ? <ChevronUp className="h-5 w-5 shrink-0" aria-hidden="true" /> : <ChevronDown className="h-5 w-5 shrink-0" aria-hidden="true" />}
    </button>

    {expanded && <div className="mt-2 rounded-xl border border-slate-200 bg-white px-4 py-4">
      {highlights.length > 0 && <section className="rounded-xl border border-sky-100 bg-sky-50 p-4">
        <h4 className="text-sm font-black text-slate-950">Quick plain-language highlights</h4>
        <ul className="mt-2 space-y-2 pl-5 text-sm leading-5 text-slate-700">
          {highlights.map((highlight) => <li key={highlight} className="list-disc">{highlight}</li>)}
        </ul>
        <p className="mt-3 text-xs font-semibold text-slate-500">Condensed from the official announcement. Open a section below for the complete wording.</p>
      </section>}

      <div className="mt-4 grid gap-2 text-sm sm:grid-cols-2">
        {job.announcement_number && <p><span className="font-black text-slate-950">Announcement:</span> <span className="text-slate-700">{job.announcement_number}</span></p>}
        {job.job_series?.length > 0 && <p><span className="font-black text-slate-950">Job series:</span> <span className="text-slate-700">{job.job_series.join(', ')}</span></p>}
        {job.service_type && <p><span className="font-black text-slate-950">Federal service:</span> <span className="text-slate-700">{job.service_type}</span></p>}
        {job.position_status && <p><span className="font-black text-slate-950">Hiring status:</span> <span className="text-slate-700">{job.position_status}</span></p>}
        {job.supervisory !== null && job.supervisory !== undefined && <p><span className="font-black text-slate-950">Supervisory:</span> <span className="text-slate-700">{job.supervisory ? 'Yes' : 'No'}</span></p>}
        {job.drug_test_required !== null && job.drug_test_required !== undefined && <p><span className="font-black text-slate-950">Drug test:</span> <span className="text-slate-700">{job.drug_test_required ? 'Required' : 'Not required'}</span></p>}
        {job.relocation_reimbursed !== null && job.relocation_reimbursed !== undefined && <p><span className="font-black text-slate-950">Relocation expenses:</span> <span className="text-slate-700">{job.relocation_reimbursed ? 'May be reimbursed' : 'Not reimbursed'}</span></p>}
      </div>

      <div className="mt-4 border-y border-slate-200" aria-label="Official job detail sections">
        {fullSections.length > 0 ? fullSections.map(([title, text]) => <JobTextSection
          key={title}
          title={title}
          text={text}
          expanded={openSection === title}
          onToggle={() => setOpenSection((current) => current === title ? null : title)}
        />) : <p className="py-4 text-sm leading-6 text-slate-600">Additional official details are available on USAJOBS.</p>}
      </div>

      {job.benefits_url && <a className="mt-4 inline-flex min-h-10 items-center text-sm font-bold text-[#164d78] underline" href={job.benefits_url} target="_blank" rel="noreferrer">Official federal benefits information <ExternalLink className="ml-1 h-4 w-4" /></a>}
    </div>}

    <div className="mt-4 flex flex-wrap gap-3">
      <a className="inline-flex min-h-11 items-center rounded-lg bg-[#245b87] px-4 text-sm font-black text-white hover:bg-[#164d78]" href={job.url} target="_blank" rel="noreferrer">View official listing <ExternalLink className="ml-1 h-4 w-4" /></a>
      {job.apply_url && job.apply_url !== job.url && <a className="inline-flex min-h-11 items-center rounded-lg border border-[#245b87] bg-white px-4 text-sm font-black text-[#164d78] hover:bg-sky-50" href={job.apply_url} target="_blank" rel="noreferrer">Apply on USAJOBS <ExternalLink className="ml-1 h-4 w-4" /></a>}
    </div>
  </article>;
}
