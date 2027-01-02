import { useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { ArrowLeft, ArrowUpRight, Building2, Search, Users, X } from 'lucide-react';
import NetworkWorkspace from '../components/NetworkWorkspace';
import { getApiBaseUrl } from '../api/client';
import { US_STATE_NAMES } from '../data/usStateNames';
import './NetworkDirectory.css';

const sectors: Record<string, string> = {
  agriculture: 'Agriculture',
  chemicals: 'Chemicals',
  defense: 'Defense',
  education: 'Education',
  energy: 'Energy',
  finance: 'Finance',
  health: 'Healthcare',
  tech: 'Technology',
  telecom: 'Telecommunications',
  transportation: 'Transportation',
};
const parties: Record<string, string> = { D: 'Democratic', R: 'Republican', I: 'Independent' };
const chambers: Record<string, string> = { house: 'House', senate: 'Senate' };
interface Entry {
  id: string;
  type: string;
  name: string;
  ticker?: string;
  state?: string;
  chamber?: string;
  party?: string;
  industry?: string;
}
interface Row {
  person_id?: string;
  entity_id?: string;
  institution_id?: string;
  company_id?: string;
  display_name?: string;
  name?: string;
  sector?: string;
  sector_type?: string;
  ticker?: string;
  state?: string;
  party?: string;
  chamber?: string;
}
const examples: Entry[] = [
  { name: 'Nancy Pelosi', type: 'person', id: 'nancy_pelosi', party: 'D', state: 'CA', chamber: 'house' },
  { name: 'Ted Cruz', type: 'person', id: 'ted_cruz', party: 'R', state: 'TX', chamber: 'senate' },
  { name: 'JPMorgan Chase', type: 'finance', id: 'jpmorgan', ticker: 'JPM' },
  { name: 'Pfizer', type: 'health', id: 'pfizer', ticker: 'PFE' },
  { name: 'Alphabet (Google)', type: 'tech', id: 'alphabet', ticker: 'GOOGL' },
  { name: 'ExxonMobil', type: 'energy', id: 'exxonmobil', ticker: 'XOM' },
];
function entry(r: Row, sector: string): Entry {
  const type = r.person_id ? 'person' : sector || r.sector;
  if (!type) throw Error('Missing sector');
  const id = r.person_id || r.entity_id || r.company_id || r.institution_id;
  const name = r.display_name || r.name;
  if (!id || !name) throw Error('Missing directory fields');
  return {
    id,
    name,
    type: type === 'technology' ? 'tech' : type,
    ticker: r.ticker,
    state: r.state,
    party: r.party,
    chamber: r.chamber?.toLowerCase(),
    industry: r.sector_type?.replaceAll('_', ' '),
  };
}
async function loadDirectory(source: string, signal: AbortSignal) {
  const people = source === 'person';
  const quick = source.startsWith('?');
  const path = quick
    ? 'search' + source
    : people
      ? 'people?active_only=false&limit=1000'
      : source + '/' + (source === 'finance' ? 'institutions' : 'companies') + '?limit=200';
  const rows: Entry[] = [];
  do {
    const res = await fetch(getApiBaseUrl() + '/' + path + '&offset=' + rows.length, { signal });
    if (!res.ok) throw Error('Directory unavailable');
    const data = await res.json();
    const page: Row[] = quick
      ? [...data.politicians, ...data.companies]
      : (data.people ?? data.institutions ?? data.companies);
    rows.push(...page.map((r) => entry(r, quick ? '' : source)));
    if (quick || !page.length || rows.length >= data.total) break;
  } while (!signal.aborted);
  return rows;
}
const normalize = (str: string) =>
  str
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]/g, '');
function Directory() {
  const [params, setParams] = useSearchParams();
  const browse = params.get('browse');
  const tab = browse === 'People' || browse === 'Companies' ? browse : 'All';
  const q = params.get('q') || '';
  const term = q.trim().replace(/^\$/, '');
  const sector = params.get('sector') || '';
  const people = tab === 'People';
  const companies = tab === 'Companies';
  const source = people
    ? 'person'
    : companies && Object.hasOwn(sectors, sector)
      ? sector
      : term.length >= 2
        ? '?q=' + encodeURIComponent(term)
        : '';
  const [loaded, setLoaded] = useState<{ source: string; rows: Entry[]; error?: boolean }>();
  const [retry, setRetry] = useState(0);
  const [limit, setLimit] = useState(12);
  function change(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (key === 'browse') for (const field of ['state', 'party', 'chamber', 'sector']) next.delete(field);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true, preventScrollReset: true });
    setLimit(12);
  }
  useEffect(() => {
    if (!source) return;
    const controller = new AbortController();
    const timer = setTimeout(
      () =>
        loadDirectory(source, controller.signal)
          .then((rows) => {
            if (!controller.signal.aborted) setLoaded({ source, rows });
          })
          .catch(() => {
            if (!controller.signal.aborted) setLoaded({ source, rows: [], error: true });
          }),
      source.startsWith('?') ? 250 : 0,
    );
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [source, retry]);
  const quick = source.startsWith('?');
  const results =
    term && !source
      ? []
      : source
        ? (loaded?.rows.filter((r) => {
            if (companies && r.type === 'person') return false;
            if (
              people &&
              (['state', 'party', 'chamber'] as const).some((k) => params.get(k) && params.get(k) !== r[k])
            )
              return false;
            return (
              quick ||
              !term ||
              [r.name, r.ticker, r.industry, r.id].some((v) => v && normalize(v).includes(normalize(term)))
            );
          }) ?? [])
        : examples.filter((r) => !companies || r.type !== 'person');
  const states = Object.fromEntries(
    [...new Set((loaded?.rows ?? []).map((r) => r.state).filter((s): s is string => !!s))]
      .map((s) => [s, US_STATE_NAMES[s] || s])
      .sort((a, b) => a[1].localeCompare(b[1])),
  );
  function filter(key: string, label: string, values: Record<string, string>) {
    return (
      <select aria-label={label} value={params.get(key) || ''} onChange={(e) => change(key, e.target.value)}>
        <option value="">All {label}</option>
        {Object.entries(values).map(([key, title]) => (
          <option key={key} value={key}>
            {title}
          </option>
        ))}
      </select>
    );
  }
  return (
    <main className="nd" id="main-content">
      <Link to="/influence" className="nd-back">
        <ArrowLeft size={16} /> Influence Explorer
      </Link>
      <h1>
        Influence <em>Network</em>
      </h1>
      <p>Find a member of Congress or a company to explore their connections.</p>
      <section aria-label="Find a network">
        <div className="nd-tabs">
          {['All', 'People', 'Companies'].map((name) => (
            <button key={name} aria-pressed={tab === name} onClick={() => change('browse', name)}>
              {name}
            </button>
          ))}
        </div>
        <div className="nd-search">
          <Search size={20} />
          <input
            type="text"
            aria-label="Search person or company"
            placeholder={
              people ? 'Search by name' : companies ? 'Company name or ticker' : 'Name, company or ticker'
            }
            value={q}
            onChange={(e) => change('q', e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') change('q', '');
            }}
          />
          {q && (
            <button aria-label="Clear search" onClick={() => change('q', '')}>
              <X size={18} />
            </button>
          )}
        </div>
        {people && (
          <div className="nd-filters">
            {filter('state', 'states', states)}
            {filter('party', 'parties', parties)}
            {filter('chamber', 'chambers', chambers)}
          </div>
        )}
        {companies && (
          <div className="nd-sectors">
            {Object.entries(sectors).map(([key, title]) => (
              <button
                key={key}
                aria-pressed={sector === key}
                onClick={() => change('sector', sector === key ? '' : key)}
              >
                {title}
              </button>
            ))}
          </div>
        )}
      </section>
      <div className="nd-summary">
        <h2 role="status">
          {source && loaded?.source !== source
            ? 'Searching…'
            : source && loaded?.error
              ? 'Directory unavailable'
              : !source
                ? term
                  ? 'Enter at least two characters'
                  : 'Featured networks'
                : quick
                  ? 'Top matches'
                  : results.length === 1
                    ? people
                      ? '1 person'
                      : '1 company'
                    : results.length + ' ' + (people ? 'people' : 'companies')}
        </h2>
        {params.size > 0 && (
          <button
            onClick={() => {
              setParams({}, { replace: true });
              setLimit(12);
            }}
          >
            Reset all
          </button>
        )}
      </div>
      {source && loaded?.source !== source ? null : source && loaded?.error ? (
        <button
          onClick={() => {
            setLoaded(undefined);
            setRetry((v) => v + 1);
          }}
        >
          Retry
        </button>
      ) : term && !source ? null : !results.length ? (
        <p>No matches. Try a different name or clear a filter.</p>
      ) : (
        <div className="nd-grid">
          {results.slice(0, limit).map((r) => {
            const person = r.type === 'person';
            const Icon = person ? Users : Building2;
            return (
              <Link
                key={r.type + ':' + r.id}
                to={'/influence/network/' + encodeURIComponent(r.type) + '/' + encodeURIComponent(r.id)}
              >
                <span className="nd-icon">
                  <Icon size={19} />
                </span>
                <span>
                  <strong>{r.name}</strong>
                  <small>
                    {person
                      ? [r.chamber && chambers[r.chamber], r.party, r.state].filter(Boolean).join(' · ') ||
                        'Congress'
                      : [r.ticker, sectors[r.type] || r.type].filter(Boolean).join(' · ')}
                  </small>
                </span>
                <ArrowUpRight size={16} />
              </Link>
            );
          })}
        </div>
      )}
      {loaded?.source === source && results.length > limit && (
        <button className="nd-more" onClick={() => setLimit(limit + 24)}>
          Show more
        </button>
      )}
    </main>
  );
}
export default function InfluenceNetworkPage() {
  const { entityType, entityId } = useParams();
  return entityType && entityId ? (
    <NetworkWorkspace key={entityType + ':' + entityId} type={entityType} id={entityId} />
  ) : (
    <Directory />
  );
}
