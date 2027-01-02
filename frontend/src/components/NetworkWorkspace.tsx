import { lazy, Suspense, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft, List, Network, Play, Pause, Search, SlidersHorizontal, X } from 'lucide-react';
import {
  fetchInfluenceNetwork,
  type InfluenceNetworkResponse,
  type NetworkConnection,
  type NetworkEdge,
} from '../api/influence';
import { Badge, kinds, RecordCard, recordInfo, target } from './NetworkConnections';
import GroupedNetwork from './GroupedNetwork';
import CanvasErrorBoundary from './CanvasErrorBoundary';
import { networkView } from '../utils/networkView';
import './NetworkWorkspace.css';

const InfluenceGraph = lazy(() => import('./InfluenceGraph'));
const all = kinds.map((k) => k.key);
type Filters = { types: string[]; year: number | null; depth: number };
const defaults: Filters = { types: all, year: null, depth: 1 };
const rowKey = (r: NetworkConnection) => r.node.id + '|' + r.edge.type;
const yearsOf = (e: NetworkEdge) => (e.years?.length ? e.years : e.year ? [e.year] : []);

function Sheet({ name, close, children }: { name: string; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={name}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div className="net-sheet">
        <header className="net-between">
          <h2>{name}</h2>
          <button aria-label="Close" onClick={close}>
            <X size={19} />
          </button>
        </header>
        {children}
      </div>
    </dialog>
  );
}

function Depth({ value, change }: { value: number; change: (n: number) => void }) {
  return (
    <div className="net-switch">
      {[1, 2].map((n) => (
        <button key={n} aria-pressed={value === n} onClick={() => change(n)}>
          {n} {n === 1 ? 'hop' : 'hops'}
        </button>
      ))}
    </div>
  );
}

function Timeline({
  years,
  year,
  change,
}: {
  years: number[];
  year: number | null;
  change: (n: number | null) => void;
}) {
  const [playing, setPlaying] = useState(false);
  useEffect(() => {
    if (!playing) return;
    const id = setTimeout(() => {
      const index = year == null ? -1 : years.indexOf(year);
      if (index + 1 >= years.length) setPlaying(false);
      else change(years[index + 1]);
    }, 1100);
    return () => clearTimeout(id);
  }, [playing, year, years, change]);
  if (!years.length) return null;
  return (
    <div className="net-years" aria-label="Timeline">
      <button
        aria-label={playing ? 'Pause timeline' : 'Play timeline'}
        onClick={() => {
          if (!playing && year === years[years.length - 1]) change(null);
          setPlaying(!playing);
        }}
      >
        {playing ? <Pause size={14} /> : <Play size={14} />}
      </button>
      {years.map((y) => (
        <button
          key={y}
          aria-label={'Through ' + y}
          aria-pressed={year === y}
          className={year === null || y <= year ? 'included' : ''}
          onClick={() => {
            setPlaying(false);
            change(y);
          }}
        >
          {y}
        </button>
      ))}
      <button
        aria-pressed={year === null}
        onClick={() => {
          setPlaying(false);
          change(null);
        }}
      >
        All years
      </button>
    </div>
  );
}

function Detail({ row, center }: { row: NetworkConnection; center: string }) {
  const { node, edge } = row;
  const info = recordInfo(row);
  const href = target(node);
  const source =
    edge.attribution &&
    (edge.type === 'donation'
      ? 'https://www.fec.gov/data/committee/C00428623/'
      : 'https://lda.gov/api/v1/filings/?client_name=Google%20Client%20Services&filing_year=2026');
  return (
    <div className="net-detail">
      <div className="net-between">
        <span className="net-caption">Record detail</span>
        <Badge kind={edge.type} />
      </div>
      <h2>{node.label}</h2>
      <p>
        {center} → {kinds.find((k) => k.key === edge.type)?.label} → {node.label}
      </p>
      <div className="net-figures">
        {info.amount && (
          <div>
            Aggregate total<strong>{info.amount}</strong>
          </div>
        )}
        <div>
          Records<strong>{edge.count ?? 1}</strong>
        </div>
      </div>
      <h3>Summary</h3>
      {info.years && (
        <p className="net-between">
          Years covered <b>{info.years}</b>
        </p>
      )}
      {info.symbols && (
        <p className="net-between">
          Ticker <b>{info.symbols}</b>
        </p>
      )}
      {node.bill_id && <p>{info.detail}</p>}
      <p className="net-between">
        Direct hop <b>1 hop</b>
      </p>
      <p>Totals cover all recorded years. The timeline filters by first appearance.</p>
      {edge.type === 'trade' && <p>Disclosures may include household trades.</p>}
      {edge.type === 'donation' && <p>Recipients are matched by FEC candidate ID.</p>}
      {source && (
        <a className="underline" href={source} target="_blank" rel="noopener noreferrer">
          {edge.attribution}
        </a>
      )}
      {href && (
        <Link className="net-primary" to={href}>
          {node.bill_id ? 'View bill' : 'Explore this network'}
        </Link>
      )}
    </div>
  );
}

export default function NetworkWorkspace({ type, id }: { type: string; id: string }) {
  const [filters, setFilters] = useState(defaults);
  const [draft, setDraft] = useState<Filters | null>(null);
  const [graph, setGraph] = useState(false);
  const [query, setQuery] = useState('');
  const [limit, setLimit] = useState(80);
  const [picked, setPicked] = useState('');
  const [inspect, setInspect] = useState(false);
  const [retry, setRetry] = useState(0);
  const [data, setData] = useState<InfluenceNetworkResponse | null>(null);
  const [error, setError] = useState(false);
  const [mobile, setMobile] = useState(() => window.innerWidth < 1080);
  const listRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const resize = () => {
      setMobile(window.innerWidth < 1080);
      if (window.innerWidth >= 1080) {
        setInspect(false);
        setDraft(null);
      }
    };
    window.addEventListener('resize', resize);
    return () => window.removeEventListener('resize', resize);
  }, []);
  useEffect(() => {
    let active = true;
    setError(false);
    setData(null);
    fetchInfluenceNetwork(type, id, filters.depth, 80)
      .then((d) => {
        if (active) setData(d);
      })
      .catch(() => {
        if (active) setError(true);
      });
    return () => {
      active = false;
    };
  }, [type, id, filters.depth, retry]);
  const years = useMemo(
    () =>
      Array.from(
        new Set([
          ...(data?.direct ?? []).flatMap((r) => yearsOf(r.edge)),
          ...(data?.edges ?? []).flatMap(yearsOf),
        ]),
      ).sort((a, b) => a - b),
    [data],
  );
  const view = useMemo(
    () => networkView(data, new Set(filters.types), filters.year, limit),
    [data, filters, limit],
  );
  const matches = useMemo(() => {
    const q = query.trim().toLowerCase();
    return q
      ? view.matching.filter(({ node, edge }) =>
          [node.label, node.bill_id, node.ticker, ...(edge.symbols ?? [])]
            .join(' ')
            .toLowerCase()
            .includes(q),
        )
      : view.matching;
  }, [view, query]);
  const selected = matches.find((r) => rowKey(r) === picked) ?? matches[0];
  const center = data?.center;
  const direct = data?.direct ?? [];
  const count = (kind: string) => direct.filter((r) => r.edge.type === kind).length;
  const back = (
    <Link className="net-back" to="/influence/network">
      <ArrowLeft size={16} /> Influence Network
    </Link>
  );
  if (!center || !direct.length)
    return (
      <main className="net net-message">
        {back}
        {error ? (
          <>
            <p role="alert">Could not load this network.</p>
            <button onClick={() => setRetry((n) => n + 1)}>Retry</button>
          </>
        ) : !data ? (
          <p role="status">Loading connections…</p>
        ) : (
          <p>No connections found for {center?.label ?? id}.</p>
        )}
      </main>
    );
  const openFilters = () => setDraft(filters);
  const select = (row: NetworkConnection) => setPicked(rowKey(row));
  const apply = (next: Filters) => {
    setFilters(next);
    setDraft(null);
    setLimit(80);
    if (next.depth !== filters.depth) setGraph(next.depth === 2);
    if (listRef.current) listRef.current.scrollTop = 0;
  };
  const more = (kind: string) => {
    apply({ ...filters, types: [kind] });
    setGraph(false);
  };
  const reset = () => {
    apply(defaults);
    setQuery('');
    setPicked('');
  };
  const heading = (
    <div className="net-id">
      <span>
        {center.label
          .split(' ')
          .map((word) => word[0])
          .slice(0, 2)
          .join('')}
      </span>
      <div>
        <h1>{center.label}</h1>
        <p>
          {[center.party, center.state].filter(Boolean).join('-') || center.ticker}{' '}
          {(center.party || center.ticker) && '· '}
          {direct.length} direct connections
        </p>
      </div>
    </div>
  );
  const categories = (
    <div className="net-chips">
      {kinds.map((k) => (
        <button
          key={k.key}
          aria-pressed={filters.types.includes(k.key)}
          disabled={!count(k.key)}
          onClick={() => {
            const types = filters.types.includes(k.key)
              ? filters.types.filter((t) => t !== k.key)
              : [...filters.types, k.key];
            apply({ ...filters, types });
          }}
        >
          <Badge kind={k.key} count={count(k.key)} />
        </button>
      ))}
    </div>
  );
  const empty = (
    <div className="net-message">
      <p>No matching connections.</p>
      <button onClick={reset}>Reset filters and search</button>
    </div>
  );
  return (
    <main className="net" id="main-content" data-view={graph ? 'graph' : 'list'}>
      <header className="net-top">
        {back}
        {!mobile && heading}
        {mobile ? (
          <button className="net-depth" onClick={openFilters}>
            {filters.depth} hop{filters.depth === 2 ? 's' : ''}
          </button>
        ) : (
          <Depth value={filters.depth} change={(depth) => apply({ ...filters, depth })} />
        )}
      </header>
      <section className="net-side">
        <label className="net-search">
          <Search size={16} />
          <input
            type="search"
            aria-label="Search connections"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setLimit(80);
            }}
            placeholder="Search company, ticker, or bill…"
          />
        </label>
        {mobile && (
          <>
            {heading}
            <div className="net-tabs">
              <div className="net-switch">
                <button aria-pressed={!graph} onClick={() => setGraph(false)}>
                  <List size={16} />
                  List
                </button>
                <button aria-pressed={graph} onClick={() => setGraph(true)}>
                  <Network size={16} />
                  Graph
                </button>
              </div>
              <button className="net-filter" onClick={openFilters}>
                <SlidersHorizontal size={16} />
                Filters
              </button>
            </div>
          </>
        )}
        {!mobile && categories}
        {mobile && !graph && (
          <div className="net-summary">
            {kinds
              .filter((k) => count(k.key) > 0)
              .map((k) => (
                <Badge key={k.key} kind={k.key} count={count(k.key)} />
              ))}
          </div>
        )}
        <div className="net-results" ref={listRef}>
          <div className="net-between net-label">
            <span>{filters.year ? 'Through ' + filters.year : 'All years'}</span>
            <span aria-live="polite">
              {Math.min(limit, matches.length)} of {matches.length} shown
            </span>
          </div>
          {matches.slice(0, limit).map((row) => (
            <RecordCard
              key={rowKey(row)}
              row={row}
              active={!mobile && row === selected}
              onSelect={() => {
                select(row);
                if (mobile) setInspect(true);
              }}
            />
          ))}
          {!matches.length && empty}
          {matches.length > limit && (
            <button className="net-primary" onClick={() => setLimit(limit + 80)}>
              Show {Math.min(80, matches.length - limit)} more
            </button>
          )}
          {limit > 80 && <button onClick={() => setLimit(80)}>Show fewer</button>}
        </div>
      </section>
      {(!mobile || graph) && (
        <section className="net-stage" aria-label="Influence graph">
          {!mobile && (
            <div className="net-time">
              <b>Timeline</b>
              <Timeline
                years={years}
                year={filters.year}
                change={(year) => setFilters((prev) => ({ ...prev, year }))}
              />
            </div>
          )}
          {!selected ? (
            empty
          ) : filters.depth === 2 ? (
            <div className="net-two">
              <p>
                Sampled two-hop network · {view.edges.length} connections. Select a node to open its profile.
              </p>
              <CanvasErrorBoundary fallbackHeight="400px">
                <Suspense fallback="Loading graph…">
                  <InfluenceGraph nodes={view.nodes} edges={view.edges} />
                </Suspense>
              </CanvasErrorBoundary>
            </div>
          ) : (
            <GroupedNetwork
              center={center}
              rows={matches}
              selected={selected}
              mobile={mobile}
              onSelect={select}
              onMore={more}
            />
          )}
          {mobile && selected && (
            <div className="net-selected">
              <div className="net-between">
                <span>Selected connection</span>
                <Badge kind={selected.edge.type} />
              </div>
              <strong>{selected.node.label}</strong>
              <div className="net-between">
                <span>{recordInfo(selected).detail}</span>
                <button className="net-primary" onClick={() => setInspect(true)}>
                  Inspect record
                </button>
              </div>
            </div>
          )}
        </section>
      )}
      {!mobile && <aside>{selected && <Detail row={selected} center={center.label} />}</aside>}
      {inspect && selected && (
        <Sheet name="Connection" close={() => setInspect(false)}>
          <Detail row={selected} center={center.label} />
        </Sheet>
      )}
      {draft && (
        <Sheet name="Filters" close={() => setDraft(null)}>
          <div className="net-options">
            <div className="net-between">
              <b className="net-caption">Relationship types</b>
              <button onClick={() => setDraft(defaults)}>Reset</button>
            </div>
            {kinds.map((k) => (
              <label key={k.key} data-kind={k.key}>
                <k.icon size={17} />
                {k.label}
                <span>{count(k.key)}</span>
                <input
                  type="checkbox"
                  checked={draft.types.includes(k.key)}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      types: e.target.checked
                        ? [...draft.types, k.key]
                        : draft.types.filter((t) => t !== k.key),
                    })
                  }
                />
              </label>
            ))}
            <h3 className="net-caption">Network depth</h3>
            <Depth value={draft.depth} change={(depth) => setDraft({ ...draft, depth })} />
            <h3 className="net-caption">Timeline · {draft.year ? 'Through ' + draft.year : 'All years'}</h3>
            <Timeline years={years} year={draft.year} change={(year) => setDraft({ ...draft, year })} />
          </div>
          <footer>
            <button onClick={() => setDraft({ ...defaults, types: [] })}>Clear all</button>
            <button className="net-primary" onClick={() => apply(draft)}>
              Apply filters
            </button>
          </footer>
        </Sheet>
      )}
    </main>
  );
}
