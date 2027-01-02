import { useRef, useState } from 'react';
import { Maximize, Minus, Plus } from 'lucide-react';
import type { NetworkConnection, NetworkNode } from '../api/influence';
import { kinds, recordInfo } from './NetworkConnections';

interface Props {
  center: NetworkNode;
  rows: NetworkConnection[];
  selected: NetworkConnection;
  onSelect: (row: NetworkConnection) => void;
  onMore: (kind: string) => void;
  mobile: boolean;
}

export default function GroupedNetwork({ center, rows, selected, onSelect, onMore, mobile }: Props) {
  const [zoom, setZoom] = useState(1);
  const scroll = useRef<HTMLDivElement>(null);
  const active = selected.edge.type;
  const words = center.label.trim().split(/\s+/);
  const compact = words.length > 3 || words.some((word) => word.length > (mobile ? 6 : 8));
  const rootLabel = compact
    ? center.ticker ||
      words
        .slice(0, 3)
        .map((word) => word[0])
        .join('')
    : center.label;
  const groups = kinds
    .map((k) => ({ ...k, items: rows.filter((row) => row.edge.type === k.key) }))
    .filter((g) => g.items.length);
  const group = groups.find((g) => g.key === active)!;
  const others = groups.filter((g) => g !== group);
  const leaves = [selected, ...group.items.filter((item) => item !== selected).slice(0, 1)];
  const more = group.items.length - leaves.length;
  // Normalized anchors keep the connectors attached to the HTML controls at every zoom level.
  const root = mobile ? [50, 42] : [54, 48];
  const branch = mobile ? [50, 65] : [29, 48];
  const rest = mobile
    ? [
        [23, 14],
        [77, 14],
        [20, 39],
        [80, 39],
      ]
    : [
        [79, 24],
        [79, 71],
        [47, 13],
        [47, 85],
      ];
  const slots = mobile
    ? [
        [18, 87],
        [50, 87],
        [82, 87],
      ]
    : [
        [20, 21],
        [20, 74],
        [21, 89],
      ];
  const pos = ([x, y]: number[]) => ({ left: x + '%', top: y + '%' });
  const line = (a: number[], b: number[], type: string, highlight = false) => (
    <line
      key={b.join('-')}
      x1={a[0]}
      y1={a[1]}
      x2={b[0]}
      y2={b[1]}
      data-kind={type}
      stroke="var(--ink)"
      strokeWidth={highlight ? 3 : 1.6}
      opacity={highlight ? 1 : 0.5}
      vectorEffect="non-scaling-stroke"
    />
  );
  function scale(value: number) {
    setZoom(value);
    requestAnimationFrame(() => {
      const el = scroll.current;
      if (el) el.scrollTo((el.scrollWidth - el.clientWidth) / 2, (el.scrollHeight - el.clientHeight) / 2);
    });
  }
  return (
    <div className="net-map">
      <div className="net-tools">
        <button aria-label="Zoom in" disabled={zoom >= 2} onClick={() => scale(zoom + 0.25)}>
          <Plus size={17} />
        </button>
        <button aria-label="Zoom out" disabled={zoom <= 1} onClick={() => scale(zoom - 0.25)}>
          <Minus size={17} />
        </button>
        <button aria-label="Fit graph" onClick={() => scale(1)}>
          <Maximize size={15} />
        </button>
      </div>
      <div ref={scroll} className="net-scroll">
        <div className="net-diagram" style={{ width: zoom * 100 + '%', height: zoom * 100 + '%' }}>
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {line(root, branch, active, true)}
            {others.map((g, i) => line(root, rest[i], g.key))}
            {leaves.map((_, i) => line(branch, slots[i], active, i === 0))}
            {more > 0 && line(branch, slots[2], active)}
          </svg>
          <div className="net-root" style={pos(root)} title={center.label}>
            <strong>{rootLabel}</strong>
          </div>
          {others.map((g, i) => (
            <button
              key={g.key}
              className="net-group"
              style={pos(rest[i])}
              data-kind={g.key}
              onClick={() => onSelect(g.items[0])}
            >
              {g.items.length} {g.label}
              <small>Expand</small>
            </button>
          ))}
          <button
            className="net-group net-active"
            data-kind={active}
            style={pos(branch)}
            onClick={() => onMore(active)}
          >
            {group.items.length} {group.label}
            <small>View list</small>
          </button>
          {leaves.map((row, i) => (
            <button
              key={row.node.id}
              className="net-leaf"
              aria-pressed={i === 0}
              title={row.node.label}
              style={pos(slots[i])}
              onClick={() => onSelect(row)}
            >
              <strong>{row.node.label}</strong>
              <small>{recordInfo(row).detail}</small>
            </button>
          ))}
          {more > 0 && (
            <button className="net-leaf" style={pos(slots[2])} onClick={() => onMore(active)}>
              +{more} more
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
