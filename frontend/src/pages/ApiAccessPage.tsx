import { getSiteIdentity } from '../siteIdentity';
import LongformDoc, {
  type LongformSection,
} from '../components/LongformDoc';

const { apiOrigin: API_BASE, name: SITE_NAME, origin: SITE_ORIGIN, supportEmail } = getSiteIdentity();

/**
 * Public-facing API & data-access overview.
 *
 * Surfaces the existing register + create-key flow so journalists,
 * researchers, and developers can self-serve. Documents:
 *   - The three tiers (free / pro / enterprise) and their daily quotas
 *   - The /docs Swagger UI for endpoint reference
 *   - The /export/{table}.csv per-table downloads
 *   - Availability of bulk downloads
 *   - The HuggingFace dataset (once published)
 *
 * See `routers/bulk.py` and `routers/auth.py` for the endpoint contracts.
 */

const SECTIONS: LongformSection[] = [
  {
    num: 1,
    id: 'overview',
    title: 'Ways to get the data',
    body: [
      `Use the ${SITE_NAME} read-only API for individual lookups or download CSV files for spreadsheet work.`,
      'No registration is required for read-only API calls or CSV downloads. An API key is needed only when you want a higher rate limit or access to the verification (Veritas) tier.',
    ],
  },
  {
    num: 2,
    id: 'rest-api',
    title: 'REST API',
    body: [
      `Base URL: ${API_BASE}`,
      'Full Swagger UI lives at /docs and the OpenAPI 3 spec at /openapi.json. Both are open without auth — point your favourite codegen tool at the spec.',
      'Every response carries RateLimit-Limit, RateLimit-Remaining, and RateLimit-Reset headers so your client can self-pace without trial-and-erroring its way to 429s.',
    ],
    list: [
      <a href={`${API_BASE}/docs`} target="_blank" rel="noopener noreferrer">Interactive docs (Swagger UI) →</a>,
      <a href={`${API_BASE}/redoc`} target="_blank" rel="noopener noreferrer">Reference docs (ReDoc) →</a>,
      <a href={`${API_BASE}/openapi.json`} target="_blank" rel="noopener noreferrer">OpenAPI 3 specification (JSON) →</a>,
    ],
  },
  {
    num: 3,
    id: 'tiers',
    title: 'Tiers & rate limits',
    body: [
      'Public read endpoints (the politicians, companies, lobbying, contracts, stories, and search routes) are open to anonymous traffic at 60 requests / minute / IP.',
      'The verification (Veritas) endpoints have a separate per-day budget that scales with your tier:',
    ],
    list: [
      <span><strong>Free</strong> — 5 verification requests / day. No signup needed; rate-limited by IP.</span>,
      <span><strong>Pro</strong> — 100 verification requests / day. Create an account at /auth/register and mint a key at /auth/api-keys.</span>,
      <span><strong>Enterprise</strong> — unlimited verification, priority support. Contact {supportEmail}.</span>,
    ],
    callout: {
      label: 'Get a key',
      text: 'POST your email + password to /auth/register, then POST a name + scopes to /auth/api-keys. The raw key is shown ONCE — store it. Send it on subsequent requests as the X-WTP-API-KEY header.',
    },
  },
  {
    num: 4,
    id: 'csv-exports',
    title: 'CSV exports (per table)',
    body: [
      'Download one table at a time as CSV. Each export has a row limit. See the export index for available tables, columns, and filters.',
      'Exports with no matching records contain column headers only.',
    ],
    list: [
      <a href={`${API_BASE}/export/lobbying.csv?year=2024`}>Lobbying CSV (2024)</a>,
      <a href={`${API_BASE}/export/stories.csv`}>Published stories CSV</a>,
      <a href={`${API_BASE}/export/congressional_trades.csv`}>Congressional trades CSV</a>,
      <a href={`${API_BASE}/export/company_donations.csv?year=2024`}>Company donations CSV (2024)</a>,
      <a href={`${API_BASE}/export/tracked_members.csv`}>Tracked members CSV</a>,
      <a href={`${API_BASE}/export/_index`}>Export index (JSON)</a>,
    ],
  },
  {
    num: 5,
    id: 'bulk-snapshot',
    title: 'Bulk SQLite snapshot',
    body: [
      'The bulk SQLite snapshot and its checksum manifest are currently unavailable. Use the per-table CSV downloads above.',
    ],
  },
  {
    num: 6,
    id: 'huggingface',
    title: 'HuggingFace dataset',
    body: [
      'A Hugging Face mirror for machine learning and academic use is planned.',
    ],
  },
  {
    num: 7,
    id: 'license',
    title: 'License & attribution',
    body: [
      'The schema, code, and platform are AGPL-3.0. Underlying data is public-domain US government records (Senate LDA filings, FEC, USAspending.gov, congressional disclosures, FDA, etc.) and is redistributed under the originating agency\'s terms.',
      `Attribution is appreciated but not required: "Data: ${SITE_NAME} (${SITE_ORIGIN}), aggregated from public US government records."`,
    ],
  },
  {
    num: 8,
    id: 'contact',
    title: 'Questions, bugs, partnerships',
    body: [
      `Email ${supportEmail} for: API issues, dataset corrections, partnership inquiries, custom data work, security disclosures, or anything else not covered above.`,
      'Source code: github.com/Obelus-Labs-LLC/WeThePeople',
    ],
  },
];

export default function ApiAccessPage() {
  return (
    <LongformDoc
      overline="Developers · Researchers · Journalists"
      title="API & data access."
      lastUpdated="Apr 2026"
      sections={SECTIONS}
    />
  );
}
