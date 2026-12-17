import { useState, type CSSProperties, type ReactNode } from 'react';
import { billSummaryToPoints } from '../utils/summaryPoints';

type CollectOptions = {
  summary?: string | null;
  title?: string;
  subjects?: Array<string | null | undefined>;
  additionalPoints?: Array<string | null | undefined>;
  maxPoints?: number;
  maxCharacters?: number;
};

type Props = CollectOptions & {
  label?: string;
  empty?: ReactNode;
  className?: string;
  containerStyle?: CSSProperties;
  labelStyle?: CSSProperties;
  listStyle?: CSSProperties;
  itemStyle?: CSSProperties;
  collapsedCount?: number;
};

export function collectBillSummaryPoints({
  summary,
  title = '',
  subjects = [],
  additionalPoints = [],
  maxPoints = 4,
  maxCharacters = 110,
}: CollectOptions): string[] {
  const sources = [summary, ...subjects, ...additionalPoints];
  const points: string[] = [];
  const seen = new Set<string>();

  for (const source of sources) {
    for (const point of billSummaryToPoints(source, source === summary ? title : '', maxPoints, maxCharacters)) {
      const key = point.toLocaleLowerCase();
      if (!point || seen.has(key)) continue;
      seen.add(key);
      points.push(point);
      if (points.length >= maxPoints) return points;
    }
  }

  return points;
}

/**
 * One presentation rule for bill and law explanations across the app:
 * concise, source-faithful, scan-friendly points with no paragraph dump.
 */
export default function BillSummaryPoints({
  summary,
  title = '',
  subjects = [],
  additionalPoints = [],
  maxPoints = 4,
  maxCharacters = 110,
  label = 'What this bill does',
  empty = null,
  className = '',
  containerStyle,
  labelStyle,
  listStyle,
  itemStyle,
  collapsedCount,
}: Props) {
  const [expanded, setExpanded] = useState(false);
  const points = collectBillSummaryPoints({
    summary,
    title,
    subjects,
    additionalPoints,
    maxPoints,
    maxCharacters,
  });

  if (points.length === 0) return empty ? <>{empty}</> : null;
  const canCollapse = Boolean(collapsedCount && points.length > collapsedCount);
  const visiblePoints = canCollapse && !expanded ? points.slice(0, collapsedCount) : points;

  return (
    <div
      className={className}
      style={{
        margin: '10px 0 9px',
        padding: '9px 11px',
        borderLeft: '2px solid var(--color-accent)',
        borderRadius: '0 7px 7px 0',
        background: 'rgba(197, 160, 40, 0.06)',
        ...containerStyle,
      }}
    >
      <div
        style={{
          fontFamily: "'Inter', sans-serif",
          fontSize: 10,
          fontWeight: 700,
          color: 'var(--color-accent-text)',
          letterSpacing: '0.06em',
          textTransform: 'uppercase',
          marginBottom: 5,
          ...labelStyle,
        }}
      >
        {label}
      </div>
      <ul
        aria-label={`${label} bullet points`}
        style={{ margin: 0, paddingLeft: 19, display: 'grid', gap: 5, listStyleType: 'disc', ...listStyle }}
      >
        {visiblePoints.map((point, index) => (
          <li
            key={`${index}-${point}`}
            style={{
              fontFamily: "'Inter', sans-serif",
              fontSize: 12,
              lineHeight: 1.45,
              color: 'var(--color-text-2)',
              paddingLeft: 2,
              ...itemStyle,
            }}
          >
            {point}
          </li>
        ))}
      </ul>
      {canCollapse && <button
        type="button"
        aria-expanded={expanded}
        onClick={() => setExpanded((value) => !value)}
        style={{ marginTop: 10, border: 0, padding: 0, background: 'transparent', color: 'var(--color-accent-text)', fontWeight: 800, fontSize: 12, cursor: 'pointer' }}
      >{expanded ? 'View less' : `View ${points.length - Number(collapsedCount)} more`}</button>}
    </div>
  );
}
