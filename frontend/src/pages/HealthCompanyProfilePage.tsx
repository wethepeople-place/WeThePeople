import React, { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import {
  FileText, Landmark, Scale, AlertTriangle, Activity, Pill,
} from 'lucide-react';
import {
  SectorProfileLayout,
  ProfileSection,
  ProfileSummaryGrid,
  ProfileRecordCard,
  ProfileRecordMeta,
  ProfileRecordList,
} from '../components/sector/SectorProfileLayout';
import { SECTOR_MAP } from '../components/sector/sectorConfig';
import { getApiBaseUrl } from '../api/client';
import { fmtDollar, fmtNum, fmtDate , sanitizeContractTitle } from '../utils/format';
import {
  getHealthCompanyDetail,
  getHealthCompanyRecalls,
  getHealthCompanyTrials,
  getHealthCompanyPayments,
  getHealthCompanyPaymentSummary,
  getHealthCompanyFilings,
  getHealthCompanyStock,
  getHealthCompanyLobbying,
  getHealthCompanyLobbySummary,
  getHealthCompanyContracts,
  getHealthCompanyEnforcement,
  type CompanyDetail,
  type RecallItem,
  type ClinicalTrialItem,
  type PaymentItem,
  type PaymentSummary,
  type HealthFiling,
  type HealthStockSnapshot,
  type HealthLobbyingFiling,
  type HealthLobbySummary,
  type HealthContractItem,
  type HealthEnforcementAction,
} from '../api/health';

type TabKey = 'lobbying' | 'contracts' | 'enforcement' | 'trials' | 'payments' | 'recalls';
type LoadMoreKey = TabKey | 'filings';

function mergeRecords<T extends { id: number }>(current: T[], incoming: T[]): T[] {
  const seen = new Set(current.map((record) => record.id));
  return [...current, ...incoming.filter((record) => !seen.has(record.id))];
}

function LoadMoreButton({
  loaded,
  total,
  loading,
  onClick,
}: {
  loaded: number;
  total: number;
  loading: boolean;
  onClick: () => void;
}) {
  if (loaded >= total) return null;
  const remaining = total - loaded;
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={loading}
      style={{
        width: '100%',
        marginTop: '14px',
        padding: '12px 16px',
        borderRadius: '10px',
        border: '1px solid rgba(235,229,213,0.12)',
        background: 'rgba(235,229,213,0.04)',
        color: 'var(--color-text-1)',
        fontFamily: 'var(--font-mono)',
        fontSize: '12px',
        fontWeight: 700,
        cursor: loading ? 'wait' : 'pointer',
        opacity: loading ? 0.65 : 1,
      }}
    >
      {loading ? 'Loading…' : `Show more · ${remaining.toLocaleString()} remaining`}
    </button>
  );
}

function DataCoverageNote({ children }: { children: string }) {
  return (
    <div style={{
      marginBottom: '14px',
      color: 'var(--color-text-3)',
      fontFamily: 'var(--font-mono)',
      fontSize: '11px',
      lineHeight: 1.55,
    }}>
      {children}
    </div>
  );
}

function recallAccent(cls: string | null): string {
  if (!cls) return 'var(--color-text-3)';
  if (cls.includes('I') && !cls.includes('II') && !cls.includes('III')) return 'var(--color-red)';
  if (cls.includes('II') && !cls.includes('III')) return 'var(--color-accent)';
  if (cls.includes('III')) return 'var(--color-dem)';
  return 'var(--color-text-3)';
}

function trialStatusAccent(status: string | null): string {
  if (!status) return 'var(--color-text-3)';
  const lower = status.toLowerCase();
  if (lower.includes('recruit') && !lower.includes('not')) return 'var(--color-green)';
  if (lower.includes('active') || lower.includes('not yet')) return 'var(--color-accent)';
  if (lower.includes('completed')) return 'var(--color-dem)';
  return 'var(--color-red)';
}

export default function HealthCompanyProfilePage() {
  const { companyId } = useParams<{ companyId: string }>();
  const config = SECTOR_MAP.health;
  const accent = config.accent;

  const [activeTab, setActiveTab] = useState<TabKey>('lobbying');
  const [detail, setDetail] = useState<CompanyDetail | null>(null);
  const [stock, setStock] = useState<HealthStockSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [trends, setTrends] = useState<{ years: number[]; series: Record<string, number[]> } | null>(null);

  const [lobbying, setLobbying] = useState<HealthLobbyingFiling[]>([]);
  const [lobbyTotal, setLobbyTotal] = useState(0);
  const [lobbySummary, setLobbySummary] = useState<HealthLobbySummary | null>(null);
  const [lobbyingLoaded, setLobbyingLoaded] = useState(false);

  const [contracts, setContracts] = useState<HealthContractItem[]>([]);
  const [contractTotal, setContractTotal] = useState(0);
  const [contractsLoaded, setContractsLoaded] = useState(false);

  const [enforcement, setEnforcement] = useState<HealthEnforcementAction[]>([]);
  const [enforcementTotal, setEnforcementTotal] = useState(0);
  const [totalPenalties, setTotalPenalties] = useState(0);
  const [enforcementLoaded, setEnforcementLoaded] = useState(false);

  const [trials, setTrials] = useState<ClinicalTrialItem[]>([]);
  const [trialTotal, setTrialTotal] = useState(0);
  const [trialsLoaded, setTrialsLoaded] = useState(false);

  const [recalls, setRecalls] = useState<RecallItem[]>([]);
  const [recallTotal, setRecallTotal] = useState(0);
  const [recallsLoaded, setRecallsLoaded] = useState(false);

  const [payments, setPayments] = useState<PaymentItem[]>([]);
  const [paymentTotal, setPaymentTotal] = useState(0);
  const [paymentSummary, setPaymentSummary] = useState<PaymentSummary | null>(null);
  const [filings, setFilings] = useState<HealthFiling[]>([]);
  const [filingTotal, setFilingTotal] = useState(0);
  const [paymentsLoaded, setPaymentsLoaded] = useState(false);
  const [loadingMore, setLoadingMore] = useState<LoadMoreKey | null>(null);

  useEffect(() => {
    if (!companyId) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    Promise.all([
      getHealthCompanyDetail(companyId),
      getHealthCompanyStock(companyId).catch(() => ({ stock: null })),
    ])
      .then(([d, s]) => {
        if (cancelled) return;
        setDetail(d);
        setStock(s.stock || null);
      })
      .catch((e) => { if (!cancelled) setError(e.message); })
      .finally(() => { if (!cancelled) setLoading(false); });
    fetch(`${getApiBaseUrl()}/health/companies/${encodeURIComponent(companyId)}/trends`)
      .then((r) => r.ok ? r.json() : null)
      .then((d) => { if (!cancelled && d) setTrends(d); })
      .catch((err) => { console.warn('[HealthCompanyProfilePage] fetch failed:', err); });
    return () => { cancelled = true; };
  }, [companyId]);

  useEffect(() => {
    if (!companyId) return;
    if (activeTab === 'lobbying' && !lobbyingLoaded) {
      Promise.all([
        getHealthCompanyLobbying(companyId, { limit: 100 }),
        getHealthCompanyLobbySummary(companyId).catch(() => null),
      ]).then(([l, s]) => {
        setLobbying(l.filings || []); setLobbyTotal(l.total);
        if (s) setLobbySummary(s);
        setLobbyingLoaded(true);
      }).catch((err) => { console.warn('[HealthCompanyProfilePage] fetch failed:', err); });
    }
    if (activeTab === 'contracts' && !contractsLoaded) {
      getHealthCompanyContracts(companyId, { limit: 100 }).then((r) => {
        setContracts(r.contracts || []); setContractTotal(r.total); setContractsLoaded(true);
      }).catch((err) => { console.warn('[HealthCompanyProfilePage] fetch failed:', err); });
    }
    if (activeTab === 'enforcement' && !enforcementLoaded) {
      getHealthCompanyEnforcement(companyId, { limit: 100 }).then((r) => {
        setEnforcement(r.actions || []); setEnforcementTotal(r.total);
        setTotalPenalties(r.total_penalties || 0);
        setEnforcementLoaded(true);
      }).catch((err) => { console.warn('[HealthCompanyProfilePage] fetch failed:', err); });
    }
    if (activeTab === 'trials' && !trialsLoaded) {
      getHealthCompanyTrials(companyId, { limit: 100 }).then((r) => {
        setTrials(r.trials || []); setTrialTotal(r.total); setTrialsLoaded(true);
      }).catch((err) => { console.warn('[HealthCompanyProfilePage] fetch failed:', err); });
    }
    if (activeTab === 'recalls' && !recallsLoaded) {
      getHealthCompanyRecalls(companyId, { limit: 100 }).then((r) => {
        setRecalls(r.recalls || []); setRecallTotal(r.total); setRecallsLoaded(true);
      }).catch((err) => { console.warn('[HealthCompanyProfilePage] fetch failed:', err); });
    }
    if (activeTab === 'payments' && !paymentsLoaded) {
      Promise.all([
        getHealthCompanyPayments(companyId, { limit: 100 }),
        getHealthCompanyPaymentSummary(companyId).catch(() => null),
        getHealthCompanyFilings(companyId, { limit: 100 }),
      ]).then(([p, s, f]) => {
        setPayments(p.payments || []);
        setPaymentTotal(p.total);
        if (s) setPaymentSummary(s);
        setFilings(f.filings || []);
        setFilingTotal(f.total);
        setPaymentsLoaded(true);
      }).catch((err) => { console.warn('[HealthCompanyProfilePage] fetch failed:', err); });
    }
  }, [activeTab, companyId, lobbyingLoaded, contractsLoaded, enforcementLoaded, trialsLoaded, recallsLoaded, paymentsLoaded]);

  async function loadMore(kind: LoadMoreKey) {
    if (!companyId || loadingMore) return;
    setLoadingMore(kind);
    try {
      if (kind === 'lobbying') {
        const response = await getHealthCompanyLobbying(companyId, { limit: 100, offset: lobbying.length });
        setLobbying((current) => mergeRecords(current, response.filings || []));
        setLobbyTotal(response.total);
      } else if (kind === 'contracts') {
        const response = await getHealthCompanyContracts(companyId, { limit: 100, offset: contracts.length });
        setContracts((current) => mergeRecords(current, response.contracts || []));
        setContractTotal(response.total);
      } else if (kind === 'enforcement') {
        const response = await getHealthCompanyEnforcement(companyId, { limit: 100, offset: enforcement.length });
        setEnforcement((current) => mergeRecords(current, response.actions || []));
        setEnforcementTotal(response.total);
        setTotalPenalties(response.total_penalties || 0);
      } else if (kind === 'trials') {
        const response = await getHealthCompanyTrials(companyId, { limit: 100, offset: trials.length });
        setTrials((current) => mergeRecords(current, response.trials || []));
        setTrialTotal(response.total);
      } else if (kind === 'recalls') {
        const response = await getHealthCompanyRecalls(companyId, { limit: 100, offset: recalls.length });
        setRecalls((current) => mergeRecords(current, response.recalls || []));
        setRecallTotal(response.total);
      } else if (kind === 'payments') {
        const response = await getHealthCompanyPayments(companyId, { limit: 100, offset: payments.length });
        setPayments((current) => mergeRecords(current, response.payments || []));
        setPaymentTotal(response.total);
      } else if (kind === 'filings') {
        const response = await getHealthCompanyFilings(companyId, { limit: 100, offset: filings.length });
        setFilings((current) => mergeRecords(current, response.filings || []));
        setFilingTotal(response.total);
      }
    } catch (err) {
      console.warn('[HealthCompanyProfilePage] load more failed:', err);
    } finally {
      setLoadingMore(null);
    }
  }

  const profileDetail = detail ? {
    company_id: detail.company_id,
    display_name: detail.display_name,
    ticker: detail.ticker,
    sector_type: detail.sector_type,
    headquarters: detail.headquarters,
    logo_url: detail.logo_url,
    sec_cik: detail.sec_cik,
    sanctions_status: detail.sanctions_status,
    ai_profile_summary: detail.ai_profile_summary,
    enforcement_count: detail.enforcement_count,
  } : null;

  const profileStock = stock ? {
    market_cap: stock.market_cap,
    pe_ratio: stock.pe_ratio,
    profit_margin: stock.profit_margin,
  } : null;

  const lobbyCount = lobbyingLoaded ? lobbyTotal : (detail?.lobbying_count ?? 0);
  const contractCount = contractsLoaded ? contractTotal : (detail?.contract_count ?? 0);
  const enforcementCount = enforcementLoaded ? enforcementTotal : (detail?.enforcement_count ?? 0);
  const trialCount = trialsLoaded ? trialTotal : (detail?.trial_count ?? 0);
  const recallCount = recallsLoaded ? recallTotal : (detail?.recall_count ?? 0);
  const paymentCount = paymentsLoaded ? paymentTotal : (detail?.payment_count ?? 0);
  const filingCount = paymentsLoaded ? filingTotal : (detail?.filing_count ?? 0);

  const tabs = [
    {
      key: 'lobbying',
      label: 'Lobbying',
      icon: Scale,
      count: lobbyCount,
      render: () => (
        <ProfileSection title="Lobbying Filings" icon={Scale} count={lobbyCount} accent={accent}>
          <DataCoverageNote>Senate LDA filings since 2020 · exact parent and verified subsidiary matches</DataCoverageNote>
          {lobbySummary && (
            <ProfileSummaryGrid accent={accent} items={[
              { label: 'Total Filings', value: fmtNum(lobbySummary.total_filings) },
              { label: 'Total Spend', value: fmtDollar(lobbySummary.total_income) },
            ]} />
          )}
          <ProfileRecordList
            empty="No lobbying filings found"
            records={lobbying.map((f) => (
              <ProfileRecordCard
                key={f.id}
                accent={accent}
                title={f.registrant_name || 'Lobbying Filing'}
                amount={f.income != null && f.income > 0 ? fmtDollar(f.income) : undefined}
                amountAccent="var(--color-green)"
                description={f.lobbying_issues || null}
                url={f.filing_uuid ? `https://lda.senate.gov/filings/filing/${f.filing_uuid}/` : null}
                meta={<ProfileRecordMeta items={[
                  ...(f.filing_year ? [{ value: `${f.filing_year} ${f.filing_period || ''}`.trim() }] : []),
                  ...(f.government_entities ? [{ value: f.government_entities }] : []),
                ]} />}
              />
            ))}
          />
          {lobbyingLoaded && (
            <LoadMoreButton
              loaded={lobbying.length}
              total={lobbyCount}
              loading={loadingMore === 'lobbying'}
              onClick={() => loadMore('lobbying')}
            />
          )}
        </ProfileSection>
      ),
    },
    {
      key: 'contracts',
      label: 'Contracts',
      icon: Landmark,
      count: contractCount,
      render: () => (
        <ProfileSection title="Government Contracts" icon={Landmark} count={contractCount} accent={accent}>
          <DataCoverageNote>USAspending contract awards since 2015 · parent and verified legal entities</DataCoverageNote>
          <ProfileRecordList
            empty="No matched USAspending contracts found"
            records={contracts.map((c) => (
              <ProfileRecordCard
                key={c.id}
                accent={accent}
                title={sanitizeContractTitle(c.description, 'Government Contract')}
                amount={c.award_amount != null ? fmtDollar(c.award_amount) : undefined}
                amountAccent="var(--color-green)"
                url={c.award_id ? `https://www.usaspending.gov/award/${c.award_id}` : null}
                meta={<ProfileRecordMeta items={[
                  ...(c.awarding_agency ? [{ value: c.awarding_agency }] : []),
                  ...(c.start_date ? [{ value: fmtDate(c.start_date) }] : []),
                  ...(c.contract_type ? [{ value: c.contract_type }] : []),
                ]} />}
              />
            ))}
          />
          {contractsLoaded && (
            <LoadMoreButton
              loaded={contracts.length}
              total={contractCount}
              loading={loadingMore === 'contracts'}
              onClick={() => loadMore('contracts')}
            />
          )}
        </ProfileSection>
      ),
    },
    {
      key: 'enforcement',
      label: 'Enforcement',
      icon: AlertTriangle,
      count: enforcementCount,
      render: () => (
        <ProfileSection title="Enforcement Actions" icon={AlertTriangle} count={enforcementCount} accent={accent}>
          <DataCoverageNote>Official DOJ and FDA records plus matched Federal Register enforcement actions</DataCoverageNote>
          {enforcementLoaded && (
            <ProfileSummaryGrid accent={accent} items={[
              { label: 'Actions', value: fmtNum(enforcementTotal), accent: 'var(--color-red)' },
              { label: 'Total Penalties', value: fmtDollar(totalPenalties), accent: 'var(--color-red)' },
            ]} />
          )}
          <ProfileRecordList
            empty="No enforcement actions found"
            records={enforcement.map((a) => (
              <ProfileRecordCard
                key={a.id}
                accent={accent}
                title={a.case_title || 'Enforcement Action'}
                amount={a.penalty_amount != null && a.penalty_amount > 0 ? fmtDollar(a.penalty_amount) : undefined}
                amountAccent="var(--color-red)"
                description={a.description || null}
                url={a.case_url || null}
                meta={<ProfileRecordMeta items={[
                  ...(a.source ? [{ value: a.source, accent: 'var(--color-red)' }] : []),
                  ...(a.enforcement_type ? [{ value: a.enforcement_type }] : []),
                  ...(a.case_date ? [{ value: fmtDate(a.case_date) }] : []),
                ]} />}
              />
            ))}
          />
          {enforcementLoaded && (
            <LoadMoreButton
              loaded={enforcement.length}
              total={enforcementCount}
              loading={loadingMore === 'enforcement'}
              onClick={() => loadMore('enforcement')}
            />
          )}
        </ProfileSection>
      ),
    },
    {
      key: 'trials',
      label: 'Drug Pipeline',
      icon: Activity,
      count: trialCount,
      render: () => (
        <ProfileSection title="Clinical Trials" icon={Activity} count={trialCount} accent={accent}>
          <ProfileRecordList
            empty="No clinical trials on record"
            records={trials.map((t) => (
              <ProfileRecordCard
                key={t.id}
                accent={accent}
                title={t.title || 'Untitled Trial'}
                amount={t.phase || undefined}
                url={t.nct_id ? `https://clinicaltrials.gov/study/${t.nct_id}` : null}
                description={t.conditions || null}
                meta={<ProfileRecordMeta items={[
                  ...(t.overall_status ? [{ value: t.overall_status, accent: trialStatusAccent(t.overall_status) }] : []),
                  ...(t.nct_id ? [{ value: t.nct_id }] : []),
                  ...(t.enrollment != null ? [{ value: `Target: ${t.enrollment.toLocaleString()}` }] : []),
                ]} />}
              />
            ))}
          />
          {trialsLoaded && (
            <LoadMoreButton
              loaded={trials.length}
              total={trialCount}
              loading={loadingMore === 'trials'}
              onClick={() => loadMore('trials')}
            />
          )}
        </ProfileSection>
      ),
    },
    {
      key: 'payments',
      label: 'Payments & Filings',
      icon: FileText,
      count: paymentCount + filingCount,
      render: () => (
        <>
          <ProfileSection title="CMS Open Payments" icon={FileText} count={paymentCount} accent={accent}>
            <DataCoverageNote>CMS General Payments · program years 2019–2025 · verified reporting companies</DataCoverageNote>
            {paymentSummary && (
              <ProfileSummaryGrid accent={accent} items={[
                { label: 'Total Payments', value: fmtNum(paymentSummary.total_payments) },
                { label: 'Total Amount', value: fmtDollar(paymentSummary.total_amount), accent: 'var(--color-red)' },
                { label: 'Categories', value: fmtNum(Object.keys(paymentSummary.by_nature).length) },
                { label: 'Specialties', value: fmtNum(Object.keys(paymentSummary.by_specialty).length) },
              ]} />
            )}
            <ProfileRecordList
              empty="No payment records found"
              records={payments.map((p) => (
                <ProfileRecordCard
                  key={p.id}
                  accent={accent}
                  title={p.physician_name || 'Unknown Physician'}
                  amount={p.amount != null ? fmtDollar(p.amount) : undefined}
                  amountAccent="var(--color-red)"
                  meta={<ProfileRecordMeta items={[
                    ...(p.payment_nature ? [{ value: p.payment_nature, accent: 'var(--color-dem)' }] : []),
                    ...(p.physician_specialty ? [{ value: p.physician_specialty }] : []),
                    ...(p.state ? [{ value: p.state }] : []),
                    ...(p.payment_date ? [{ value: fmtDate(p.payment_date) }] : []),
                  ]} />}
                />
              ))}
            />
            {paymentsLoaded && (
              <LoadMoreButton
                loaded={payments.length}
                total={paymentCount}
                loading={loadingMore === 'payments'}
                onClick={() => loadMore('payments')}
              />
            )}
          </ProfileSection>
          <ProfileSection title="SEC Filings" icon={FileText} count={filingCount} accent={accent}>
            <ProfileRecordList
              empty="No SEC filings found"
              records={filings.map((f) => (
                <ProfileRecordCard
                  key={f.id}
                  accent={accent}
                  title={f.description || f.form_type || 'Filing'}
                  amount={f.form_type || undefined}
                  url={f.primary_doc_url || f.filing_url || null}
                  meta={<ProfileRecordMeta items={[
                    ...(f.filing_date ? [{ value: fmtDate(f.filing_date) }] : []),
                  ]} />}
                />
              ))}
            />
            {paymentsLoaded && (
              <LoadMoreButton
                loaded={filings.length}
                total={filingCount}
                loading={loadingMore === 'filings'}
                onClick={() => loadMore('filings')}
              />
            )}
          </ProfileSection>
        </>
      ),
    },
    {
      key: 'recalls',
      label: 'Recalls',
      icon: Pill,
      count: recallCount,
      render: () => (
        <ProfileSection title="FDA Recalls" icon={Pill} count={recallCount} accent={accent}>
          <DataCoverageNote>FDA drug and medical-device recalls · parent and verified subsidiary names</DataCoverageNote>
          <ProfileRecordList
            empty="No matched FDA drug or device recalls found"
            records={recalls.map((r) => (
              <ProfileRecordCard
                key={r.id}
                accent={accent}
                title={r.product_description || 'Product Recall'}
                amount={r.classification || undefined}
                amountAccent={recallAccent(r.classification)}
                description={r.reason_for_recall || null}
                meta={<ProfileRecordMeta items={[
                  ...(r.status ? [{ value: r.status.toUpperCase(), accent: r.status.toLowerCase().includes('ongoing') ? 'var(--color-red)' : undefined }] : []),
                  ...(r.recall_number ? [{ value: r.recall_number }] : []),
                  ...(r.recall_initiation_date ? [{ value: fmtDate(r.recall_initiation_date) }] : []),
                ]} />}
              />
            ))}
          />
          {recallsLoaded && (
            <LoadMoreButton
              loaded={recalls.length}
              total={recallCount}
              loading={loadingMore === 'recalls'}
              onClick={() => loadMore('recalls')}
            />
          )}
        </ProfileSection>
      ),
    },
  ];

  return (
    <SectorProfileLayout
      config={config}
      detail={profileDetail}
      stock={profileStock}
      trends={trends}
      tabs={tabs}
      activeTab={activeTab}
      onChangeTab={(k) => setActiveTab(k as TabKey)}
      loading={loading}
      error={error}
      companyIdParam={companyId || ''}
      companiesPath="/health/companies"
    />
  );
}
