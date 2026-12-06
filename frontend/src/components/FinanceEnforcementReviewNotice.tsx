import React from 'react';
import { ExternalLink, ShieldAlert } from 'lucide-react';

const DIRECT_SOURCES = [
  ['SEC', 'https://www.sec.gov/enforcement-litigation'],
  ['CFPB', 'https://www.consumerfinance.gov/enforcement/actions/'],
  ['OCC', 'https://apps.occ.gov/EASearch/'],
  ['Federal Reserve', 'https://www.federalreserve.gov/supervisionreg/enforcement-actions.htm'],
  ['FDIC', 'https://orders.fdic.gov/s/'],
  ['DOJ', 'https://www.justice.gov/news'],
] as const;

export default function FinanceEnforcementReviewNotice({ compact = false }: { compact?: boolean }) {
  return (
    <section
      role="status"
      style={{
        border: '1px solid rgba(251, 191, 36, 0.3)',
        borderRadius: '14px',
        background: 'rgba(251, 191, 36, 0.07)',
        padding: compact ? '18px' : '24px',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: '14px' }}>
        <ShieldAlert size={24} color="#FBBF24" style={{ flexShrink: 0, marginTop: '2px' }} />
        <div>
          <h2 style={{ margin: 0, color: 'var(--color-text-1)', fontSize: compact ? '17px' : '21px' }}>
            Finance enforcement data is under source review
          </h2>
          <p style={{ margin: '8px 0 0', color: 'var(--color-text-2)', lineHeight: 1.6, maxWidth: '760px' }}>
            We temporarily removed enforcement counts and penalties after finding that broad Federal Register
            searches could attach unrelated notices to institutions. Records will return only after the named
            subject and source link are verified against direct regulator data.
          </p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px 14px', marginTop: '14px' }}>
            {DIRECT_SOURCES.map(([label, url]) => (
              <a
                key={label}
                href={url}
                target="_blank"
                rel="noopener noreferrer"
                style={{ color: '#FBBF24', fontSize: '13px', textDecoration: 'none' }}
              >
                {label} <ExternalLink size={11} style={{ display: 'inline' }} />
              </a>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}

