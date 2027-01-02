import { CandlestickChart, FileText, Gavel, HandCoins, Megaphone } from 'lucide-react';
import type { NetworkConnection, NetworkNode } from '../api/influence';

export const kinds = [
  { key: 'donation', label: 'Donations', icon: HandCoins },
  { key: 'lobbying', label: 'Lobbying', icon: Megaphone },
  { key: 'trade', label: 'Trades', icon: CandlestickChart },
  { key: 'legislation', label: 'Bills', icon: Gavel },
  { key: 'contract', label: 'Contracts', icon: FileText },
];

export function Badge({ kind, count }: { kind: string; count?: number }) {
  const entry = kinds.find((k) => k.key === kind)!;
  return (
    <span className="net-badge" data-kind={kind}>
      <entry.icon size={14} />
      {count} {entry.label}
    </span>
  );
}

export function target(node: NetworkNode) {
  if (node.person_id) return '/influence/network/person/' + encodeURIComponent(node.person_id);
  if (node.entity_id)
    return '/influence/network/' + node.entity_type + '/' + encodeURIComponent(node.entity_id);
  if (node.bill_id) return '/politics/bill/' + encodeURIComponent(node.bill_id);
  return null;
}

export function recordInfo({ node, edge }: NetworkConnection) {
  const count = edge.count ?? 1;
  const amount =
    edge.amount != null && edge.type !== 'trade'
      ? edge.amount.toLocaleString('en-US', { style: 'currency', currency: 'USD', minimumFractionDigits: 0 })
      : '';
  const years = (edge.years?.length ? edge.years : edge.year ? [edge.year] : []).join(', ');
  const records = count + (edge.type === 'trade' ? ' disclosed trade' : ' record') + (count === 1 ? '' : 's');
  const bill = node.bill_id?.replace(
    /^([a-z]+)(\d+)-\d+$/i,
    (_, prefix: string, num: string) => prefix.toUpperCase().split('').join('.') + '. ' + num,
  );
  const detail = bill
    ? [edge.role, bill].filter(Boolean).join(' · ')
    : [records, amount].filter(Boolean).join(' · ');
  return { amount, records, detail, years, symbols: edge.symbols?.join(', ') || node.ticker };
}

export function RecordCard({
  row,
  active,
  onSelect,
}: {
  row: NetworkConnection;
  active: boolean;
  onSelect: () => void;
}) {
  const info = recordInfo(row);
  return (
    <button className="net-card" aria-pressed={active} onClick={onSelect}>
      <span className="net-between">
        <strong>
          {row.node.label} {info.symbols && <code>{info.symbols}</code>}
        </strong>
        <Badge kind={row.edge.type} />
      </span>
      <span className="net-between net-meta">
        <span>{info.detail}</span>
        <small>{info.years}</small>
      </span>
    </button>
  );
}
