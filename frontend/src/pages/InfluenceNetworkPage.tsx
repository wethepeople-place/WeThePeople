import React, { useEffect, useState, useCallback, useRef } from 'react';
import { Link, useParams, useNavigate } from 'react-router-dom';
import { Search, Share2, ArrowLeft } from 'lucide-react';
import NetworkWorkspace from '../components/NetworkWorkspace';
import { getApiBaseUrl } from '../api/client';

const API_BASE = getApiBaseUrl();

// ── Search ──

interface SearchResult {
  id: string;
  label: string;
  type: string; // 'person' | 'finance' | 'health' | 'tech' | 'energy' | ...
  subtitle?: string;
}

async function searchEntities(q: string): Promise<SearchResult[]> {
  if (!q || q.length < 2) return [];
  try {
    const res = await fetch(`${API_BASE}/search?q=${encodeURIComponent(q)}&limit=10`);
    if (!res.ok) return [];
    const data = await res.json();

    const results: SearchResult[] = [];
    if (Array.isArray(data.politicians)) {
      for (const p of data.politicians) {
        results.push({
          id: p.person_id,
          label: p.name || p.display_name,
          type: 'person',
          subtitle: [p.party, p.state, p.chamber].filter(Boolean).join(' · '),
        });
      }
    }
    if (Array.isArray(data.companies)) {
      for (const c of data.companies) {
        results.push({
          id: c.entity_id,
          label: c.name || c.display_name,
          type: c.sector || 'company',
          subtitle: c.sector || '',
        });
      }
    }
    return results;
  } catch (err) {
    // Search swallows errors and returns []; the caller can't tell the
    // difference between "no matches" and "search backend down". Log so
    // the failure is at least visible in dev tools.
    console.warn('[InfluenceNetworkPage] searchEntities failed:', err);
    return [];
  }
}

const EXAMPLES: { label: string; type: string; id: string }[] = [
  { label: 'Nancy Pelosi', type: 'person', id: 'nancy_pelosi' },
  { label: 'Ted Cruz', type: 'person', id: 'ted_cruz' },
  { label: 'JPMorgan Chase', type: 'finance', id: 'jpmorgan' },
  { label: 'Pfizer', type: 'health', id: 'pfizer' },
  { label: 'Alphabet (Google)', type: 'tech', id: 'alphabet' },
  { label: 'ExxonMobil', type: 'energy', id: 'exxonmobil' },
];

// ── Shared styles ──

const pageShell: React.CSSProperties = {
  minHeight: '100vh',
  background: 'var(--color-bg)',
  color: 'var(--color-text-1)',
  display: 'flex',
  flexDirection: 'column',
};

const topBarStyle: React.CSSProperties = {
  borderBottom: '1px solid var(--color-border)',
  background: 'var(--color-nav-bg)',
  backdropFilter: 'blur(8px)',
  padding: '14px 24px',
};

const backLink: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  gap: '6px',
  fontFamily: 'var(--font-mono)',
  fontSize: '12px',
  color: 'var(--color-text-2)',
  textDecoration: 'none',
  transition: 'color 0.2s',
};

const titleBlock: React.CSSProperties = {
  display: 'flex',
  alignItems: 'center',
  gap: '8px',
};

export default function InfluenceNetworkPage() {
  const { entityType, entityId } = useParams<{ entityType?: string; entityId?: string }>();
  const navigate = useNavigate();

  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState<SearchResult[]>([]);
  const [searchOpen, setSearchOpen] = useState(false);
  const searchContainerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    if (!searchQuery || searchQuery.length < 2) {
      setSearchResults([]);
      return;
    }
    const timer = setTimeout(() => {
      searchEntities(searchQuery).then((r) => { if (!cancelled) setSearchResults(r); });
    }, 300);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [searchQuery]);

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (searchContainerRef.current && !searchContainerRef.current.contains(e.target as Node)) {
        setSearchOpen(false);
      }
    }
    function handleEscape(e: KeyboardEvent) {
      if (e.key === 'Escape') setSearchOpen(false);
    }
    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleEscape);
    };
  }, []);

  const handleSelectEntity = useCallback(
    (result: SearchResult) => {
      setSearchQuery('');
      setSearchResults([]);
      setSearchOpen(false);
      const typeMap: Record<string, string> = { technology: 'tech' };
      const mappedType = typeMap[result.type] || result.type;
      navigate(`/influence/network/${mappedType}/${result.id}`);
    },
    [navigate],
  );


  if (entityType && entityId) {
    return <NetworkWorkspace key={entityType + ':' + entityId} type={entityType} id={entityId} />;
  }
  return (
    <main id="main-content" style={pageShell}>
      {/* Top bar */}
      <div style={topBarStyle}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '16px', flexWrap: 'wrap' }}>
          <Link
            to="/influence"
            style={backLink}
            onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--color-accent-text)'; }}
            onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--color-text-2)'; }}
          >
            <ArrowLeft size={14} /> Influence Explorer
          </Link>

          <div style={titleBlock}>
            <Share2 size={16} style={{ color: 'var(--color-accent-text)' }} />
            <h1
              style={{
                fontFamily: 'var(--font-body)',
                fontSize: '15px',
                fontWeight: 700,
                color: 'var(--color-text-1)',
                margin: 0,
                letterSpacing: '-0.01em',
              }}
            >
              Influence Network
            </h1>
          </div>

          {/* Search */}
          <div ref={searchContainerRef} style={{ position: 'relative', marginLeft: 'auto', width: '288px' }}>
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
                padding: '8px 12px',
                borderRadius: '10px',
                border: '1px solid var(--color-border)',
                background: 'var(--color-surface)',
              }}
            >
              <Search size={14} style={{ color: 'var(--color-text-3)' }} />
              <input
                type="text"
                aria-label="Search person or company" placeholder="Search person or company…"
                value={searchQuery}
                onChange={(e) => {
                  setSearchQuery(e.target.value);
                  setSearchOpen(true);
                }}
                onFocus={() => setSearchOpen(true)}
                style={{
                  flex: 1,
                  background: 'transparent',
                  border: 'none',
                  outline: 'none',
                  color: 'var(--color-text-1)',
                  fontFamily: 'var(--font-body)',
                  fontSize: '13px',
                }}
              />
            </div>
            {searchOpen && searchResults.length > 0 && (
              <div
                style={{
                  position: 'absolute',
                  top: '100%',
                  left: 0,
                  right: 0,
                  marginTop: '4px',
                  zIndex: 50,
                  borderRadius: '10px',
                  border: '1px solid var(--color-border)',
                  background: 'var(--color-surface-2)',
                  boxShadow: '0 8px 24px rgba(0,0,0,0.4)',
                  maxHeight: '260px',
                  overflowY: 'auto',
                }}
              >
                {searchResults.map((r) => (
                  <button
                    key={`${r.type}:${r.id}`}
                    onClick={() => handleSelectEntity(r)}
                    style={{
                      width: '100%',
                      textAlign: 'left',
                      padding: '10px 14px',
                      background: 'transparent',
                      border: 'none',
                      cursor: 'pointer',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      transition: 'background 0.15s',
                    }}
                    onMouseEnter={(e) => { e.currentTarget.style.background = 'rgba(235,229,213,0.04)'; }}
                    onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent'; }}
                  >
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontFamily: 'var(--font-body)', fontSize: '13px', color: 'var(--color-text-1)', fontWeight: 500 }}>
                        {r.label}
                      </div>
                      <div style={{ fontFamily: 'var(--font-mono)', fontSize: '11px', color: 'var(--color-text-3)' }}>
                        {r.subtitle}
                      </div>
                    </div>
                    <span
                      style={{
                        fontFamily: 'var(--font-mono)',
                        fontSize: '10px',
                        color: 'var(--color-text-3)',
                        textTransform: 'uppercase',
                        letterSpacing: '0.08em',
                        marginLeft: '12px',
                      }}
                    >
                      {r.type}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>

      </div>
          <div
            style={{
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              minHeight: '60vh',
              gap: '20px',
              padding: '48px 24px',
            }}
          >
            <Share2 size={56} style={{ color: 'var(--color-accent-text)', opacity: 0.4 }} />
            <h2
              style={{
                fontFamily: 'var(--font-display)',
                fontStyle: 'italic',
                fontWeight: 900,
                fontSize: 'clamp(32px, 5vw, 52px)',
                lineHeight: 1.05,
                letterSpacing: '-0.02em',
                margin: 0,
                color: 'var(--color-text-1)',
                textAlign: 'center',
              }}
            >
              Influence <span style={{ color: 'var(--color-accent-text)' }}>network</span> graph
            </h2>
            <p
              style={{
                fontFamily: 'var(--font-body)',
                fontSize: '15px',
                lineHeight: 1.6,
                color: 'var(--color-text-2)',
                textAlign: 'center',
                maxWidth: '560px',
                margin: 0,
              }}
            >
              Explore the web of connections between politicians, companies, lobbying groups, and
              legislation. Search for a person or company above, or try one of the examples below.
            </p>
            <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'center', gap: '10px', marginTop: '8px' }}>
              {EXAMPLES.map((ex) => (
                <button
                  key={ex.id}
                  onClick={() => navigate(`/influence/network/${ex.type}/${ex.id}`)}
                  style={{
                    padding: '10px 18px',
                    borderRadius: '10px',
                    border: '1px solid var(--color-border)',
                    background: 'var(--color-surface)',
                    color: 'var(--color-text-2)',
                    fontFamily: 'var(--font-body)',
                    fontSize: '13px',
                    fontWeight: 500,
                    cursor: 'pointer',
                    transition: 'all 0.2s',
                  }}
                  onMouseEnter={(e) => {
                    e.currentTarget.style.borderColor = 'rgba(197,160,40,0.33)';
                    e.currentTarget.style.background = 'var(--color-accent-dim)';
                    e.currentTarget.style.color = 'var(--color-accent-text)';
                  }}
                  onMouseLeave={(e) => {
                    e.currentTarget.style.borderColor = 'rgba(235,229,213,0.08)';
                    e.currentTarget.style.background = 'var(--color-surface)';
                    e.currentTarget.style.color = 'var(--color-text-2)';
                  }}
                >
                  {ex.label}
                </button>
              ))}
            </div>
          </div>
    </main>
  );
}
