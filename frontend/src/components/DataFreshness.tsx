import { useEffect, useState } from 'react';
import { getApiBaseUrl } from '../api/client';

interface FreshnessItem {
  last_updated: string | null;
  record_count: number;
}

interface FreshnessData {
  lobbying: FreshnessItem;
  contracts: FreshnessItem;
  enforcement: FreshnessItem;
  trades: FreshnessItem;
  insider_trades: FreshnessItem;
}

function formatDate(dateStr: string | null): string {
  if (!dateStr) return 'N/A';
  try {
    const d = new Date(dateStr);
    return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
  } catch {
    return dateStr;
  }
}

function fmtCount(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`.replace('.0K', 'K');
  return n.toLocaleString();
}

export default function DataFreshness() {
  const [data, setData] = useState<FreshnessData | null>(null);

  useEffect(() => {
    const base = getApiBaseUrl();
    fetch(`${base}/influence/data-freshness`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => d && setData(d))
      .catch((err) => { console.warn('[DataFreshness] fetch failed:', err); });
  }, []);

  if (!data) return null;

  // Find the most recent date across all categories
  const allDates = [
    data.lobbying.last_updated,
    data.contracts.last_updated,
    data.enforcement.last_updated,
    data.trades.last_updated,
    data.insider_trades.last_updated,
  ].filter(Boolean) as string[];

  const mostRecent = allDates.length > 0
    ? allDates.sort().reverse()[0]
    : null;

  const segments = [
    { label: 'lobbying records', count: data.lobbying.record_count },
    { label: 'contracts', count: data.contracts.record_count },
    { label: 'enforcement actions', count: data.enforcement.record_count },
    { label: 'congressional trades', count: data.trades.record_count },
    { label: 'insider trades', count: data.insider_trades.record_count },
  ].filter((s) => s.count > 0);

  return (
    <div
      className="mt-4 flex w-full min-w-0 flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-xl border px-3 py-3 font-mono text-[11px] sm:px-4"
      style={{
        background: 'var(--color-surface)',
        borderColor: 'var(--color-border)',
        color: 'var(--color-text-3)',
      }}
    >
      <span className="inline-flex min-w-0 items-center gap-2 text-[var(--color-text-2)]">
        <span
          aria-hidden="true"
          className="h-2 w-2 shrink-0 rounded-full bg-[var(--color-accent)]"
        />
        <span>Platform-wide data as of {formatDate(mostRecent)}</span>
      </span>
      <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
        {segments.map((s) => (
          <span key={s.label} className="whitespace-nowrap">
            {fmtCount(s.count)} {s.label}
          </span>
        ))}
      </span>
    </div>
  );
}
