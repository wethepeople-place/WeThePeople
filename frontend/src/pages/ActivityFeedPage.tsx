
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Activity, CheckCircle, Clock, Database, ExternalLink, FileText, RefreshCw, Vote, XCircle } from 'lucide-react';
import { motion } from 'framer-motion';

import { apiClient } from '../api/client';
import type { ActivitySourceStatus, LegislativeActivityEvent, LegislativeActivityResponse } from '../api/types';
import BillSummaryPoints from '../components/BillSummaryPoints';
import { PoliticsSectorHeader } from '../components/SectorHeader';

const PAGE_SIZE = 20;
type ActivityFilter = 'all' | 'bill' | 'vote';

const pageShell: React.CSSProperties = {
  minHeight: '100vh', background: 'var(--color-bg)', color: 'var(--color-text-1)',
};
const contentWrap: React.CSSProperties = { maxWidth: 1100, margin: '0 auto' };
const mono: React.CSSProperties = {
  fontFamily: "'JetBrains Mono', 'Fira Code', monospace", fontSize: 10, color: 'var(--color-text-3)',
};

function formatEventDate(value: string | null) {
  if (!value) return { day: '--', month: '---', full: 'Date unavailable' };
  const date = new Date(value);
  return {
    day: String(date.getDate()),
    month: date.toLocaleDateString('en-US', { month: 'short' }).toUpperCase(),
    full: date.toLocaleDateString('en-US', { month: 'long', day: 'numeric', year: 'numeric' }),
  };
}

function formatTimestamp(value: string | null) {
  if (!value) return 'Not reported';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'Not reported';
  return date.toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
}

function sourceStatusStyle(status: ActivitySourceStatus['status']): React.CSSProperties {
  if (status === 'healthy') return { color: 'var(--color-green)', background: 'rgba(61,184,122,.14)' };
  if (status === 'failed') return { color: 'var(--color-red)', background: 'rgba(230,57,70,.14)' };
  if (status === 'overdue') return { color: 'var(--color-accent-text)', background: 'var(--color-accent-dim)' };
  return { color: 'var(--color-text-2)', background: 'var(--color-surface-2)' };
}

function SourceHealth({ source }: { source: ActivitySourceStatus }) {
  return (
    <div style={{ borderBottom: '1px solid var(--color-border)', padding: '12px 0' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
        <span style={{ fontFamily: "'Inter', sans-serif", fontSize: 12 }}>{source.label}</span>
        <span style={{ ...mono, ...sourceStatusStyle(source.status), borderRadius: 999, padding: '3px 7px', textTransform: 'uppercase' }}>
          {source.status}
        </span>
      </div>
      <div style={{ ...mono, marginTop: 5 }}>
        Last sync: {formatTimestamp(source.last_run)} � every {source.expected_interval_hours}h
      </div>
    </div>
  );
}

function VoteBreakdown({ event }: { event: LegislativeActivityEvent }) {
  const yea = event.yea_count || 0;
  const nay = event.nay_count || 0;
  const present = event.present_count || 0;
  const notVoting = event.not_voting_count || 0;
  const total = yea + nay + present + notVoting;
  if (!total) return null;
  return (
    <div style={{ marginTop: 14 }}>
      <div style={{ display: 'flex', height: 8, overflow: 'hidden', borderRadius: 999, background: 'var(--color-surface-2)' }}>
        {yea > 0 && <div style={{ width: `${(yea / total) * 100}%`, background: 'var(--color-green)' }} />}
        {nay > 0 && <div style={{ width: `${(nay / total) * 100}%`, background: 'var(--color-red)' }} />}
        {(present + notVoting) > 0 && <div style={{ width: `${((present + notVoting) / total) * 100}%`, background: 'var(--color-text-3)' }} />}
      </div>
      <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginTop: 7 }}>
        <span style={{ ...mono, color: 'var(--color-green)' }}>{yea} Yea</span>
        <span style={{ ...mono, color: 'var(--color-red)' }}>{nay} Nay</span>
        {present > 0 && <span style={mono}>{present} Present</span>}
        {notVoting > 0 && <span style={mono}>{notVoting} Not voting</span>}
      </div>
    </div>
  );
}

function EventCard({ event, index }: { event: LegislativeActivityEvent; index: number }) {
  const date = formatEventDate(event.date);
  const isVote = event.event_type === 'vote';
  const resultText = (event.result || event.bill_status || '').toLowerCase();
  const positive = /passed|agreed|confirmed|enacted/.test(resultText);
  const negative = /failed|rejected|vetoed|not agreed/.test(resultText);
  const hasBill = event.bill_type && event.bill_number && event.bill_congress;
  const context = event.committee || event.chamber || (isVote ? 'Congress' : 'Legislative action');

  return (
    <motion.article
      className="activity-event"
      initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.25, delay: Math.min(index, 8) * 0.035 }}
      style={{ position: 'relative', display: 'flex', gap: 20, padding: '16px 0' }}
    >
      <div className="activity-event-marker" style={{ position: 'relative', zIndex: 1, flexShrink: 0 }}>
        <div style={{
          display: 'flex', alignItems: 'center', justifyContent: 'center', height: 48, width: 48,
          borderRadius: '50%', border: '2px solid var(--color-border)',
          background: isVote ? 'var(--color-accent-dim)' : 'rgba(74,127,222,.12)',
        }}>
          {isVote ? <Vote size={18} style={{ color: 'var(--color-accent-text)' }} /> : <FileText size={18} style={{ color: 'var(--color-dem)' }} />}
        </div>
      </div>

      <div className="activity-event-card" style={{ flex: 1, minWidth: 0, borderRadius: 14, border: '1px solid var(--color-border)', background: 'var(--color-surface)', padding: 20 }}>
        <div className="activity-event-heading" style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 14 }}>
          <div style={{ minWidth: 0 }}>
            <div style={{ ...mono, textTransform: 'uppercase', color: isVote ? 'var(--color-accent-text)' : 'var(--color-dem)', marginBottom: 7 }}>
              {isVote ? `Roll call${event.roll_number ? ` #${event.roll_number}` : ''}` : 'Bill action'}
            </div>
            <h2 style={{ margin: 0, fontFamily: "'Inter', sans-serif", fontSize: 15, fontWeight: 650, lineHeight: 1.45 }}>
              {event.title}
            </h2>
          </div>
          <div className="activity-event-date" title={date.full} style={{ flexShrink: 0, textAlign: 'right' }}>
            <div style={{ ...mono, fontSize: 20, fontWeight: 700, color: 'var(--color-text-2)', lineHeight: 1 }}>{date.day}</div>
            <div style={{ ...mono, marginTop: 3 }}>{date.month}</div>
          </div>
        </div>

        {event.summary && <p style={{ margin: '10px 0 0', fontFamily: "'Inter', sans-serif", fontSize: 13, lineHeight: 1.6, color: 'var(--color-text-2)' }}>{event.summary}</p>}
        {isVote && <VoteBreakdown event={event} />}
        {event.bill_summary && (
          <BillSummaryPoints summary={event.bill_summary} title={event.bill_title || event.title} label="What this legislation does" maxPoints={4} />
        )}

        <div className="activity-event-footer" style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginTop: 14 }}>
          <span style={{ ...mono, textTransform: 'capitalize' }}>{context}</span>
          {hasBill && (
            <Link
              to={`/politics/bill/${event.bill_type!.toLowerCase()}${event.bill_number}-${event.bill_congress}`}
              style={{ ...mono, borderRadius: 4, background: 'rgba(74,127,222,.14)', padding: '3px 7px', color: 'var(--color-dem)', textDecoration: 'none' }}
            >
              {event.bill_type!.toUpperCase()} {event.bill_number}
            </Link>
          )}
          {(event.result || event.bill_status) && (
            <span style={{
              ...mono, display: 'inline-flex', alignItems: 'center', gap: 4, borderRadius: 4, padding: '3px 7px',
              color: positive ? 'var(--color-green)' : negative ? 'var(--color-red)' : 'var(--color-accent-text)',
              background: positive ? 'rgba(61,184,122,.14)' : negative ? 'rgba(230,57,70,.14)' : 'var(--color-accent-dim)',
            }}>
              {positive ? <CheckCircle size={9} /> : negative ? <XCircle size={9} /> : <Clock size={9} />}
              {event.result || event.bill_status!.replace(/_/g, ' ')}
            </span>
          )}
          {event.source_url && (
            <a className="activity-event-source" href={event.source_url} target="_blank" rel="noopener noreferrer" style={{ ...mono, marginLeft: 'auto', display: 'inline-flex', alignItems: 'center', gap: 4, textDecoration: 'none' }}>
              Official source <ExternalLink size={10} />
            </a>
          )}
        </div>
      </div>
    </motion.article>
  );
}

function PageButton({ active, disabled, onClick, children }: React.PropsWithChildren<{ active?: boolean; disabled?: boolean; onClick: () => void }>) {
  return (
    <button type="button" disabled={disabled} onClick={onClick} style={{
      minWidth: 34, height: 34, borderRadius: 8, border: '1px solid var(--color-border)', cursor: disabled ? 'not-allowed' : 'pointer',
      background: active ? 'var(--color-accent)' : 'var(--color-surface)', color: active ? '#111' : 'var(--color-text-2)', opacity: disabled ? .45 : 1,
    }}>{children}</button>
  );
}

export default function ActivityFeedPage() {
  const [data, setData] = useState<LegislativeActivityResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [currentPage, setCurrentPage] = useState(1);
  const [activityFilter, setActivityFilter] = useState<ActivityFilter>('all');

  const loadData = useCallback(async (background = false) => {
    background ? setRefreshing(true) : setLoading(true);
    setError(null);
    try { setData(await apiClient.getRecentActivity(100)); }
    catch (err) { setError(err instanceof Error ? err.message : 'Failed to load activity feed'); }
    finally { setLoading(false); setRefreshing(false); }
  }, []);

  useEffect(() => { void loadData(); }, [loadData]);
  useEffect(() => {
    const intervalMs = Math.max(60, data?.auto_refresh_seconds || 300) * 1000;
    const timer = window.setInterval(() => void loadData(true), intervalMs);
    return () => window.clearInterval(timer);
  }, [data?.auto_refresh_seconds, loadData]);

  const events = data?.events || [];
  const filteredEvents = useMemo(() => {
    if (activityFilter === 'vote') return events.filter((event) => event.event_type === 'vote');
    if (activityFilter === 'bill') return events.filter((event) => event.event_type !== 'vote');
    return events;
  }, [activityFilter, events]);
  const totalPages = Math.max(1, Math.ceil(filteredEvents.length / PAGE_SIZE));
  const visibleEvents = useMemo(
    () => filteredEvents.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE),
    [filteredEvents, currentPage],
  );

  const changeFilter = (filter: ActivityFilter) => {
    setActivityFilter(filter);
    setCurrentPage(1);
  };

  if (loading && !data) return <div style={{ ...pageShell, display: 'grid', placeItems: 'center' }}><RefreshCw className="animate-spin" /></div>;

  return (
    <div style={pageShell}>
      <div className="activity-content-wrap" style={contentWrap}>
        <div className="activity-page-hero" style={{ marginBottom: 38 }}>
          <div style={{ marginBottom: 24 }}><PoliticsSectorHeader /></div>
          <div style={{ ...mono, display: 'inline-flex', alignItems: 'center', gap: 7, border: '1px solid var(--color-border)', borderRadius: 999, padding: '6px 12px', color: 'var(--color-accent-text)' }}>
            <Activity size={12} /> CONGRESSIONAL ACTIVITY
          </div>
          <h1 className="activity-page-title" style={{ margin: '18px 0 10px', fontFamily: "'Playfair Display', Georgia, serif", fontStyle: 'italic', fontWeight: 900, fontSize: 'clamp(36px, 5vw, 56px)', lineHeight: 1.05 }}>
            What just <span style={{ color: 'var(--color-accent-text)' }}>happened</span>
          </h1>
          <p style={{ margin: 0, maxWidth: 720, fontFamily: "'Inter', sans-serif", fontSize: 15, lineHeight: 1.65, color: 'var(--color-text-2)' }}>
            Official bill actions and roll-call votes, ordered by when they happened in Congress.
          </p>
        </div>

        {error && <div role="alert" style={{ marginBottom: 20, border: '1px solid rgba(230,57,70,.4)', borderRadius: 10, padding: 12, color: 'var(--color-red)' }}>{error} <button type="button" onClick={() => void loadData()}>Retry</button></div>}

        <div className="activity-filter-bar" role="group" aria-label="Filter congressional activity" style={{ display: 'flex', gap: 8, marginBottom: 16 }}>
          {([
            ['all', 'All activity'],
            ['bill', 'Bill actions'],
            ['vote', 'Roll-call votes'],
          ] as Array<[ActivityFilter, string]>).map(([filter, label]) => {
            const active = activityFilter === filter;
            return (
              <button
                className="activity-filter-button"
                key={filter}
                type="button"
                aria-pressed={active}
                onClick={() => changeFilter(filter)}
                style={{
                  minHeight: 38,
                  padding: '8px 12px',
                  border: `1px solid ${active ? 'var(--color-accent)' : 'var(--color-border)'}`,
                  borderRadius: 8,
                  background: active ? 'var(--color-accent-dim)' : 'var(--color-surface)',
                  color: active ? 'var(--color-accent-text)' : 'var(--color-text-2)',
                  fontFamily: "'Inter', sans-serif",
                  fontSize: 12,
                  fontWeight: 700,
                  cursor: 'pointer',
                }}
              >
                {label}
              </button>
            );
          })}
        </div>

        <div className="activity-feed-grid" data-testid="activity-feed-grid">
          <main className="activity-timeline" style={{ position: 'relative' }}>
            {filteredEvents.length > 0 && <div className="activity-timeline-rail" style={{ position: 'absolute', left: 23, top: 0, bottom: 0, width: 1, background: 'var(--color-border)' }} />}
            {visibleEvents.map((event, index) => <EventCard key={event.id} event={event} index={index} />)}
            {filteredEvents.length === 0 && !error && (
              <div style={{ border: '1px solid var(--color-border)', borderRadius: 14, padding: 40, textAlign: 'center', background: 'var(--color-surface)' }}>
                <Activity size={30} style={{ color: 'var(--color-text-3)' }} />
                <h2>{events.length === 0 ? 'No congressional events are available yet' : 'No events match this filter'}</h2>
                <p style={{ color: 'var(--color-text-2)' }}>{events.length === 0 ? 'The feed will populate after the Congress synchronizers complete.' : 'Choose another activity type to continue browsing.'}</p>
              </div>
            )}
            {totalPages > 1 && (
              <div style={{ display: 'flex', justifyContent: 'center', gap: 8, marginTop: 28, flexWrap: 'wrap' }}>
                <PageButton disabled={currentPage === 1} onClick={() => { setCurrentPage((p) => Math.max(1, p - 1)); window.scrollTo({ top: 0, behavior: 'smooth' }); }}></PageButton>
                {Array.from({ length: totalPages }, (_, index) => index + 1).map((page) => <PageButton key={page} active={page === currentPage} onClick={() => { setCurrentPage(page); window.scrollTo({ top: 0, behavior: 'smooth' }); }}>{page}</PageButton>)}
                <PageButton disabled={currentPage === totalPages} onClick={() => { setCurrentPage((p) => Math.min(totalPages, p + 1)); window.scrollTo({ top: 0, behavior: 'smooth' }); }}></PageButton>
              </div>
            )}
          </main>

          <aside className="activity-votes-sidebar">
            <div style={{ position: 'sticky', top: 100, border: '1px solid var(--color-border)', borderRadius: 14, background: 'var(--color-surface)', padding: 18 }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <Database size={15} style={{ color: 'var(--color-accent-text)' }} />
                  <h2 style={{ ...mono, margin: 0, color: 'var(--color-text-2)', textTransform: 'uppercase', letterSpacing: '.08em' }}>Data freshness</h2>
                </div>
                <button type="button" aria-label="Refresh activity" onClick={() => void loadData(true)} disabled={refreshing} style={{ border: 0, background: 'transparent', color: 'var(--color-text-2)', cursor: 'pointer' }}>
                  <RefreshCw size={15} className={refreshing ? 'animate-spin' : ''} />
                </button>
              </div>
              <div style={{ marginTop: 15, padding: 12, borderRadius: 10, background: 'var(--color-surface-2)' }}>
                <div style={mono}>LATEST CONGRESSIONAL EVENT</div>
                <div style={{ marginTop: 5, fontFamily: "'Inter', sans-serif", fontSize: 13 }}>{formatTimestamp(data?.latest_event_at || null)}</div>
                <div style={{ ...mono, marginTop: 8 }}>Feed checked {formatTimestamp(data?.generated_at || null)}</div>
              </div>
              <div style={{ marginTop: 8 }}>{(data?.sources || []).map((source) => <SourceHealth key={source.job} source={source} />)}</div>
              <p style={{ ...mono, margin: '14px 0 0', lineHeight: 1.5 }}>This page checks for updated data every five minutes while open.</p>
            </div>
          </aside>
        </div>
      </div>
    </div>
  );
}
