import { Link } from 'react-router-dom';
import type { NetworkConnection } from '../api/influence';

const labels: Record<string, string> = {
  donation: 'Donation', trade: 'Disclosed trade', legislation: 'Bill', lobbying: 'Lobbying', contract: 'Contract',
};

export default function NetworkConnections({ rows }: { rows: NetworkConnection[] }) {
  return <details className="w-full text-sm">
    <summary className="cursor-pointer py-2 font-semibold">View direct connections as a list ({rows.length})</summary>
    <p className="mb-2 text-xs leading-5 text-[var(--color-text-3)]">
      Counts and amounts cover all recorded years. Donations use FEC candidate IDs. Trades include household disclosures.
      The timeline shows when a connection first appears.
    </p>
    <ul className="max-h-72 overflow-y-auto">
      {rows.map(({ node, edge }) => {
        const target = node.person_id ? `/influence/network/person/${node.person_id}`
          : node.entity_id ? `/influence/network/${node.entity_type}/${node.entity_id}`
          : node.bill_id ? `/politics/bill/${node.bill_id}` : null;
        const source = edge.type === 'donation' && edge.attribution ? 'https://www.fec.gov/data/committee/C00428623/'
          : edge.type === 'lobbying' && edge.attribution ? 'https://lda.gov/api/v1/filings/?client_name=Google%20Client%20Services&filing_year=2026' : null;
        return <li key={`${node.id}-${edge.type}`} className="border-t border-[var(--color-border)] py-3">
          {target ? <Link className="font-semibold underline underline-offset-2" to={target}>{node.label}</Link> : node.label}
          <div className="mt-1 flex flex-wrap gap-x-3 text-xs">
            <span>{labels[edge.type]}{edge.role ? ` · ${edge.role}` : ''}</span>
            {edge.symbols?.join(', ')}
            {edge.count != null && <span>{edge.count} {edge.count === 1 ? 'record' : 'records'}</span>}
            {edge.amount != null && edge.type !== 'trade' && <span>{edge.amount.toLocaleString('en-US', { style: 'currency', currency: 'USD' })}</span>}
            {edge.years?.length ? <span>{edge.years.join(', ')}</span> : null}
            {source && <a className="underline" href={source} target="_blank" rel="noopener noreferrer">{edge.attribution}</a>}
          </div>
        </li>;
      })}
    </ul>
  </details>;
}
