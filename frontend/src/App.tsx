import React, { Suspense } from "react";
import { BrowserRouter, Routes, Route, Navigate, useLocation, useParams } from "react-router-dom";
import { Analytics } from "@vercel/analytics/react";
import { SpeedInsights } from "@vercel/speed-insights/react";
import { AuthProvider } from "./contexts/AuthContext";
import PoliticsLayout from "./layouts/PoliticsLayout";
import FinanceLayout from "./layouts/FinanceLayout";
import TechLayout from "./layouts/TechLayout";
import HealthLayout from "./layouts/HealthLayout";
import EnergyLayout from "./layouts/EnergyLayout";
import TransportationLayout from "./layouts/TransportationLayout";
import DefenseLayout from "./layouts/DefenseLayout";
import ChemicalsLayout from "./layouts/ChemicalsLayout";
import AgricultureLayout from "./layouts/AgricultureLayout";
import TelecomLayout from "./layouts/TelecomLayout";
import EducationLayout from "./layouts/EducationLayout";
// VerifyLayout removed — verification moved to verify.wethepeople.place
import DashboardLayout from "./layouts/DashboardLayout";
import ErrorBoundary from "./components/ErrorBoundary";
import lazyWithRefresh from "./lib/lazyWithRefresh";
// ChatAgent is mounted on every non-landing page but its
// implementation (~30 KB minified, including the JetBrains-Mono
// monospace shenanigans + the suggestion list) is rarely used by the
// average visitor. Lazy-load so the chunk only ships when the user
// actually navigates somewhere it gets mounted, and even then the
// initial bundle parse doesn't block on it.
const CivicGuide = lazyWithRefresh(() => import("./components/ChatAgent"));
import EcosystemNav from "./components/EcosystemNav";
import CivicJourneyNav from "./components/CivicJourneyNav";
import RouteScrollManager from "./components/RouteScrollManager";

// ── Lazy-loaded pages ──

const SectorsPage = lazyWithRefresh(() => import("./pages/SectorsPage"));
const IssueDetailPage = lazyWithRefresh(() => import("./pages/IssueDetailPage"));
const SolutionsPage = lazyWithRefresh(() => import("./pages/SolutionsPage"));
const SolutionDetailPage = lazyWithRefresh(() => import("./pages/SolutionDetailPage"));
const DiscussionsPage = lazyWithRefresh(() => import("./pages/DiscussionsPage"));
const DiscussionDetailPage = lazyWithRefresh(() => import("./pages/DiscussionDetailPage"));
const DiscussionReplyPage = lazyWithRefresh(() => import("./pages/DiscussionReplyPage"));
const WatchVideoPage = lazyWithRefresh(() => import("./pages/WatchVideoPage"));
const SavedVideosPage = lazyWithRefresh(() => import("./pages/SavedVideosPage"));
const GovernmentPage = lazyWithRefresh(() => import("./pages/GovernmentPage"));
const CourtsPage = lazyWithRefresh(() => import("./pages/CourtsPage"));
const CourtCasePage = lazyWithRefresh(() => import("./pages/CourtCasePage"));
const PoliticsDashboardPage = lazyWithRefresh(() => import("./pages/PoliticsDashboardPage"));
const PeoplePage = lazyWithRefresh(() => import("./pages/PeoplePage"));
const PersonProfilePage = lazyWithRefresh(() => import("./pages/PersonProfilePage"));
const ClaimDetailPage = lazyWithRefresh(() => import("./pages/ClaimDetailPage"));
const BillDetailPage = lazyWithRefresh(() => import("./pages/BillDetailPage"));
const VoteDetailPage = lazyWithRefresh(() => import("./pages/VoteDetailPage"));
const ComparePageNew = lazyWithRefresh(() => import("./pages/ComparePageNew"));
const PressToolsPage = lazyWithRefresh(() => import("./pages/PressToolsPage"));
const ActivityFeedPage = lazyWithRefresh(() => import("./pages/ActivityFeedPage"));
// Balance of Power is rendered inline in PoliticsDashboardPage — the standalone
// page has been removed.
const LegislationTrackerPage = lazyWithRefresh(() => import("./pages/LegislationTrackerPage"));
const CommitteesPage = lazyWithRefresh(() => import("./pages/CommitteesPage"));
const RepresentativeLookupPage = lazyWithRefresh(() => import("./pages/RepresentativeLookupPage"));
const ActHubPage = lazyWithRefresh(() => import("./pages/ActHubPage"));
const ActModerationPage = lazyWithRefresh(() => import("./pages/ActModerationPage"));
const ElectionsPage = lazyWithRefresh(() => import("./pages/ElectionsPage"));
const ForecastDiscoveryPage = lazyWithRefresh(() => import("./pages/ForecastDiscoveryPage"));

function ElectionsEntry() {
  const location = useLocation();
  const isEmbedded = new URLSearchParams(location.search).get("embed") === "1";

  return isEmbedded
    ? <ElectionsPage />
    : <Navigate to="/act#act-option-vote" replace />;
}
const ComingSoonPage = lazyWithRefresh(() => import("./pages/ComingSoonPage"));
const FinanceDashboardPage = lazyWithRefresh(() => import("./pages/FinanceDashboardPage"));
const InstitutionPage = lazyWithRefresh(() => import("./pages/InstitutionPage"));
// News / Insider Trades / Market Movers all live on wtp-research now; routes
// below redirect via MovedToResearchPage.
const FinanceComparePage = lazyWithRefresh(() => import("./pages/FinanceComparePage"));
const InstitutionDirectoryPage = lazyWithRefresh(() => import("./pages/InstitutionDirectoryPage"));
const TechDashboardPage = lazyWithRefresh(() => import("./pages/TechDashboardPage"));
const TechCompaniesPage = lazyWithRefresh(() => import("./pages/TechCompaniesPage"));
const TechComparePage = lazyWithRefresh(() => import("./pages/TechComparePage"));
const TechCompanyProfilePage = lazyWithRefresh(() => import("./pages/TechCompanyProfilePage"));
// PatentSearchPage moved to wtp-research; /technology/patents redirects via
// MovedToResearchPage.
// LobbyingBreakdownPage / ContractTimelinePage / EnforcementTrackerPage
// were lazy-imported here but never referenced by any <Route>, so they
// were pulling weight in the bundle for nothing. The mobile app still
// has equivalent screens; if a web route ever needs them, restore the
// imports alongside the matching <Route> definitions.
const HealthDashboardPage = lazyWithRefresh(() => import("./pages/HealthDashboardPage"));
const HealthCompaniesPage = lazyWithRefresh(() => import("./pages/HealthCompaniesPage"));
const HealthComparePage = lazyWithRefresh(() => import("./pages/HealthComparePage"));
const HealthCompanyProfilePage = lazyWithRefresh(() => import("./pages/HealthCompanyProfilePage"));
// Drug lookup is deliberately not exposed in the UI; the underlying endpoints
// stay live. Pipeline + FDA Approvals moved to wtp-research and redirect via
// MovedToResearchPage.
const EnergyDashboardPage = lazyWithRefresh(() => import("./pages/EnergyDashboardPage"));
const EnergyCompaniesPage = lazyWithRefresh(() => import("./pages/EnergyCompaniesPage"));
const EnergyCompanyProfilePage = lazyWithRefresh(() => import("./pages/EnergyCompanyProfilePage"));
const EnergyComparePage = lazyWithRefresh(() => import("./pages/EnergyComparePage"));
const TransportationDashboardPage = lazyWithRefresh(() => import("./pages/TransportationDashboardPage"));
const TransportationCompaniesPage = lazyWithRefresh(() => import("./pages/TransportationCompaniesPage"));
const TransportationCompanyProfilePage = lazyWithRefresh(() => import("./pages/TransportationCompanyProfilePage"));
const TransportationComparePage = lazyWithRefresh(() => import("./pages/TransportationComparePage"));
const DefenseDashboardPage = lazyWithRefresh(() => import("./pages/DefenseDashboardPage"));
const DefenseCompaniesPage = lazyWithRefresh(() => import("./pages/DefenseCompaniesPage"));
const DefenseCompanyProfilePage = lazyWithRefresh(() => import("./pages/DefenseCompanyProfilePage"));
const DefenseComparePage = lazyWithRefresh(() => import("./pages/DefenseComparePage"));
const ChemicalsDashboardPage = lazyWithRefresh(() => import("./pages/ChemicalsDashboardPage"));
const ChemicalsCompaniesPage = lazyWithRefresh(() => import("./pages/ChemicalsCompaniesPage"));
const ChemicalsCompanyProfilePage = lazyWithRefresh(() => import("./pages/ChemicalsCompanyProfilePage"));
const ChemicalsComparePage = lazyWithRefresh(() => import("./pages/ChemicalsComparePage"));
const AgricultureDashboardPage = lazyWithRefresh(() => import("./pages/AgricultureDashboardPage"));
const AgricultureCompaniesPage = lazyWithRefresh(() => import("./pages/AgricultureCompaniesPage"));
const AgricultureCompanyProfilePage = lazyWithRefresh(() => import("./pages/AgricultureCompanyProfilePage"));
const AgricultureComparePage = lazyWithRefresh(() => import("./pages/AgricultureComparePage"));
const TelecomDashboardPage = lazyWithRefresh(() => import("./pages/TelecomDashboardPage"));
const TelecomCompaniesPage = lazyWithRefresh(() => import("./pages/TelecomCompaniesPage"));
const TelecomCompanyProfilePage = lazyWithRefresh(() => import("./pages/TelecomCompanyProfilePage"));
const TelecomComparePage = lazyWithRefresh(() => import("./pages/TelecomComparePage"));
const EducationDashboardPage = lazyWithRefresh(() => import("./pages/EducationDashboardPage"));
const EducationCompaniesPage = lazyWithRefresh(() => import("./pages/EducationCompaniesPage"));
const EducationCompanyProfilePage = lazyWithRefresh(() => import("./pages/EducationCompanyProfilePage"));
const EducationComparePage = lazyWithRefresh(() => import("./pages/EducationComparePage"));
const CongressionalTradesPage = lazyWithRefresh(() => import("./pages/CongressionalTradesPage"));
const StateExplorerPage = lazyWithRefresh(() => import("./pages/StateExplorerPage"));
const StateDashboardPage = lazyWithRefresh(() => import("./pages/StateDashboardPage"));
const InfluenceExplorerPage = lazyWithRefresh(() => import("./pages/InfluenceExplorerPage"));
const InfluenceMapPage = lazyWithRefresh(() => import("./pages/InfluenceMapPage"));
const InfluenceNetworkPage = lazyWithRefresh(() => import("./pages/InfluenceNetworkPage"));
const SectorLobbyingPage = lazyWithRefresh(() => import("./pages/SectorLobbyingPage"));
const SectorContractsPage = lazyWithRefresh(() => import("./pages/SectorContractsPage"));
const SectorEnforcementPage = lazyWithRefresh(() => import("./pages/SectorEnforcementPage"));
// ComplaintsDashboardPage moved to wtp-research; /finance/complaints redirects
// via MovedToResearchPage.
const ClosedLoopPage = lazyWithRefresh(() => import("./pages/ClosedLoopPage"));
const MoneyFlowPage = lazyWithRefresh(() => import("./pages/MoneyFlowPage"));
const DataExplorerPage = lazyWithRefresh(() => import("./pages/DataExplorerPage"));
const DataStoryPage = lazyWithRefresh(() => import("./pages/DataStoryPage"));
const InfluenceTimelinePage = lazyWithRefresh(() => import("./pages/InfluenceTimelinePage"));
const AnomaliesPage = lazyWithRefresh(() => import("./pages/AnomaliesPage"));
// Verify pages removed — verification moved to verify.wethepeople.place
const CivicHubPage = lazyWithRefresh(() => import("./pages/CivicHubPage"));
const AgendaPage = lazyWithRefresh(() => import("./pages/AgendaPage"));
const PromiseDetailPage = lazyWithRefresh(() => import("./pages/PromiseDetailPage"));
const BadgesPage = lazyWithRefresh(() => import("./pages/BadgesPage"));
const CivicVerifyPage = lazyWithRefresh(() => import("./pages/CivicVerifyPage"));
const CivicStatePage = lazyWithRefresh(() => import("./pages/CivicStatePage"));
const DigestSignupPage = lazyWithRefresh(() => import("./pages/DigestSignupPage"));
const LoginPage = lazyWithRefresh(() => import("./pages/LoginPage"));
const SignupPage = lazyWithRefresh(() => import("./pages/SignupPage"));
const ForgotPasswordPage = lazyWithRefresh(() => import("./pages/ForgotPasswordPage"));
const ResetPasswordPage = lazyWithRefresh(() => import("./pages/ResetPasswordPage"));
const AccountPage = lazyWithRefresh(() => import("./pages/AccountPage"));
const ZipLookupPage = lazyWithRefresh(() => import("./pages/ZipLookupPage"));
// Stories moved to the Journal site — routes redirect via MovedToJournalPage
const MovedToJournalPage = lazyWithRefresh(() => import("./pages/MovedToJournalPage"));
const MovedToResearchPage = lazyWithRefresh(() => import("./pages/MovedToResearchPage"));
const NotFoundPage = lazyWithRefresh(() => import("./pages/NotFoundPage"));
const PrivacyPolicyPage = lazyWithRefresh(() => import("./pages/PrivacyPolicyPage"));
const TermsOfUsePage = lazyWithRefresh(() => import("./pages/TermsOfUsePage"));
const DisclaimerPage = lazyWithRefresh(() => import("./pages/DisclaimerPage"));
const AboutPage = lazyWithRefresh(() => import("./pages/AboutPage"));
const CitePage = lazyWithRefresh(() => import("./pages/CitePage"));
const ApiAccessPage = lazyWithRefresh(() => import("./pages/ApiAccessPage"));
const ApiDocsPage = lazyWithRefresh(() => import("./pages/ApiDocsPage"));
const PricingPage = lazyWithRefresh(() => import("./pages/PricingPage"));
const MethodologyPage = lazyWithRefresh(() => import("./pages/MethodologyPage"));

/**
 * Redirect /<sector>/companies/<id> -> /<sector>/<id> (or /<sector>/institutions/<id>
 * -> /<sector>/<id> for finance).
 *
 * The actual detail route uses /:companyId at the sector root, but most
 * external links and Twitter-bot-built URLs use the longer /<sector>/companies/<id>
 * form by analogy with the listing pages. Without these redirects those
 * URLs hit NotFoundPage.
 */
function SectorRedirect({ to }: { to: string }) {
  const params = useParams();
  const id = params.id;
  if (!id) return <Navigate to={to} replace />;
  return <Navigate to={`${to}/${id}`} replace />;
}

// The friendly help assistant stays available on every full page. Embedded
// pages omit app chrome so the parent page provides a single assistant.
//
// The EcosystemNav is a 52px sticky bar pinned at top:0 on every page,
// and now hosts the auth controls on its right side. The previous
// floating UserMenu pill at top-[10px] right-4 is gone because it
// routinely overlapped EcosystemNav's right-side WTP identifier on
// pages like /civic. Auth lives in exactly one place now.
const GlobalOverlays: React.FC = () => {
  // Null fallback: ChatAgent is a floating button that materializes
  // once its chunk lands. There's nothing to paint while it's loading,
  // and the spinner used for full-route Suspense would look out of place
  // as a floating overlay.
  return (
    <Suspense fallback={null}>
      <CivicGuide />
    </Suspense>
  );
};

const AppChrome: React.FC = () => {
  const { search } = useLocation();
  const isEmbedded = new URLSearchParams(search).get('embed') === '1' || window.self !== window.top;
  if (isEmbedded) return null;
  return <><EcosystemNav active="core" /><CivicJourneyNav /><GlobalOverlays /></>;
};

const App: React.FC = () => (
  <ErrorBoundary>
    <AuthProvider>
    <BrowserRouter>
      {/* Cross-site switcher — renders on every page so users can jump to
          Verify / Research / Journal without hunting for a link. Sticky at
          top:0 with z-[60]; the per-page SiteHeader / SectorHeader stick
          right below it (top-[52px], z-50). */}
      <AppChrome />
      <RouteScrollManager />
      <Suspense fallback={
        <div className="flex h-screen items-center justify-center bg-slate-950">
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-blue-500 border-t-transparent" />
        </div>
      }>
        <Routes>
          {/* The video feed is the primary public entry point. Keep /videos
              canonical so video scroll/navigation always produces one URL. */}
          <Route path="/" element={<Navigate to="/videos" replace />} />
          <Route path="/sectors" element={<SectorsPage />} />
          <Route path="/issues/:slug" element={<IssueDetailPage />} />
          <Route path="/issues/:slug/solutions" element={<SolutionsPage />} />
          <Route path="/issues/:slug/solutions/:solutionId" element={<SolutionDetailPage />} />
          <Route path="/discuss" element={<DiscussionsPage />} />
          <Route path="/proposals" element={<DiscussionsPage />} />
          <Route path="/discuss/:postId" element={<DiscussionDetailPage />} />
          <Route path="/discuss/:postId/reply" element={<DiscussionReplyPage />} />
          <Route path="/watch" element={<WatchVideoPage />} />
          <Route path="/watch/:videoId" element={<WatchVideoPage />} />
          <Route path="/videos" element={<WatchVideoPage />} />
          <Route path="/videos/:videoId" element={<WatchVideoPage />} />
          <Route path="/government" element={<GovernmentPage />} />
          <Route path="/courts" element={<CourtsPage />} />
          <Route path="/courts/:caseId" element={<CourtCasePage />} />

          {/*
            Capture the natural /<sector>/companies/<id> guess that 404'd
            because the actual entity-detail route is /<sector>/<id>. This
            catches social-share links from external sites and Twitter
            bot output that uses the longer form. Caught in the
            2026-05-03 deep probe.
          */}
          <Route path="/health/companies/:id" element={<SectorRedirect to="/health" />} />
          <Route path="/tech/companies/:id" element={<SectorRedirect to="/tech" />} />
          <Route path="/energy/companies/:id" element={<SectorRedirect to="/energy" />} />
          <Route path="/defense/companies/:id" element={<SectorRedirect to="/defense" />} />
          <Route path="/transportation/companies/:id" element={<SectorRedirect to="/transportation" />} />
          <Route path="/chemicals/companies/:id" element={<SectorRedirect to="/chemicals" />} />
          <Route path="/agriculture/companies/:id" element={<SectorRedirect to="/agriculture" />} />
          <Route path="/education/companies/:id" element={<SectorRedirect to="/education" />} />
          <Route path="/telecom/companies/:id" element={<SectorRedirect to="/telecom" />} />
          {/* /finance/institutions/<id> -> /finance/<id> (the canonical
              detail route uses :institution_id directly under /finance/). */}
          <Route path="/finance/institutions/:id" element={<SectorRedirect to="/finance" />} />

          {/* Politics section — all wrapped in PoliticsLayout (FloatingLines bg) */}
          <Route path="/politics" element={<PoliticsLayout><PoliticsDashboardPage /></PoliticsLayout>} />
          <Route path="/politics/people" element={<PoliticsLayout><PeoplePage /></PoliticsLayout>} />
          <Route path="/politics/activity" element={<PoliticsLayout><ActivityFeedPage /></PoliticsLayout>} />
          {/* Balance of Power is merged into the dashboard above; /politics/power
              is no longer a valid route and falls through to NotFoundPage. */}
          <Route path="/politics/people/:person_id" element={<PoliticsLayout><PersonProfilePage /></PoliticsLayout>} />
          <Route path="/politics/claim/:claim_id" element={<PoliticsLayout><ClaimDetailPage /></PoliticsLayout>} />
          <Route path="/politics/bill/:bill_id" element={<PoliticsLayout><BillDetailPage /></PoliticsLayout>} />
          <Route path="/politics/vote/:vote_id" element={<PoliticsLayout><VoteDetailPage /></PoliticsLayout>} />
          <Route path="/politics/compare" element={<PoliticsLayout><ComparePageNew /></PoliticsLayout>} />
          <Route path="/politics/legislation" element={<PoliticsLayout><LegislationTrackerPage /></PoliticsLayout>} />
          <Route path="/politics/committees" element={<PoliticsLayout><CommitteesPage /></PoliticsLayout>} />
          <Route path="/politics/find-rep" element={<PoliticsLayout><RepresentativeLookupPage /></PoliticsLayout>} />
          <Route path="/act" element={<ActHubPage />} />
          <Route path="/act/moderation" element={<ActModerationPage />} />
          <Route path="/elections" element={<ElectionsEntry />} />
          <Route path="/forecasts" element={<ForecastDiscoveryPage />} />
          <Route path="/politics/trades" element={<PoliticsLayout><CongressionalTradesPage /></PoliticsLayout>} />
          <Route path="/politics/lobbying" element={<PoliticsLayout><SectorLobbyingPage /></PoliticsLayout>} />
          <Route path="/politics/contracts" element={<PoliticsLayout><SectorContractsPage /></PoliticsLayout>} />
          <Route path="/politics/enforcement" element={<PoliticsLayout><SectorEnforcementPage /></PoliticsLayout>} />
          <Route path="/politics/states" element={<PoliticsLayout><StateExplorerPage /></PoliticsLayout>} />
          <Route path="/politics/states/:stateCode" element={<PoliticsLayout><StateDashboardPage /></PoliticsLayout>} />
          <Route path="/politics/press" element={<PoliticsLayout><DashboardLayout><PressToolsPage /></DashboardLayout></PoliticsLayout>} />

          {/* Cross-sector Influence Explorer */}
          <Route path="/influence" element={<InfluenceExplorerPage />} />
          <Route path="/influence/map" element={<InfluenceMapPage />} />
          <Route path="/influence/network" element={<InfluenceNetworkPage />} />
          <Route path="/influence/network/:entityType/:entityId" element={<InfluenceNetworkPage />} />
          <Route path="/influence/closed-loops" element={<PoliticsLayout><ClosedLoopPage /></PoliticsLayout>} />
          <Route path="/influence/money-flow" element={<MoneyFlowPage />} />
          <Route path="/influence/explorer" element={<DataExplorerPage />} />
          <Route path="/influence/story" element={<DataStoryPage />} />
          <Route path="/influence/timeline" element={<InfluenceTimelinePage />} />
          <Route path="/influence/anomalies" element={<AnomaliesPage />} />

          {/* Finance section — all wrapped in FinanceLayout (Waves bg) */}
          <Route path="/finance" element={<FinanceLayout><FinanceDashboardPage /></FinanceLayout>} />
          {/* Moved to WTP Research */}
          <Route path="/finance/news" element={<MovedToResearchPage />} />
          <Route path="/finance/insider-trades" element={<MovedToResearchPage />} />
          <Route path="/finance/institutions" element={<FinanceLayout><InstitutionDirectoryPage /></FinanceLayout>} />
          {/* Path alias — /finance/companies is what visitors guess from
              the rest of the platform (defense/companies, health/companies
              etc.). Without this it falls into the /:institution_id
              wildcard below and renders "Institution not found." */}
          <Route path="/finance/companies" element={<FinanceLayout><InstitutionDirectoryPage /></FinanceLayout>} />
          <Route path="/finance/compare" element={<FinanceLayout><FinanceComparePage /></FinanceLayout>} />
          <Route path="/finance/market-movers" element={<MovedToResearchPage />} />
          <Route path="/finance/lobbying" element={<FinanceLayout><SectorLobbyingPage /></FinanceLayout>} />
          <Route path="/finance/contracts" element={<FinanceLayout><SectorContractsPage /></FinanceLayout>} />
          <Route path="/finance/enforcement" element={<FinanceLayout><SectorEnforcementPage /></FinanceLayout>} />
          <Route path="/finance/complaints" element={<MovedToResearchPage />} />
          <Route path="/finance/:institution_id" element={<FinanceLayout><InstitutionPage /></FinanceLayout>} />

          {/* Technology section — all wrapped in TechLayout (MagicRings bg) */}
          <Route path="/technology" element={<TechLayout><TechDashboardPage /></TechLayout>} />
          <Route path="/technology/companies" element={<TechLayout><TechCompaniesPage /></TechLayout>} />
          <Route path="/technology/compare" element={<TechLayout><TechComparePage /></TechLayout>} />
          <Route path="/technology/patents" element={<MovedToResearchPage />} />
          <Route path="/technology/lobbying" element={<TechLayout><SectorLobbyingPage /></TechLayout>} />
          <Route path="/technology/contracts" element={<TechLayout><SectorContractsPage /></TechLayout>} />
          <Route path="/technology/enforcement" element={<TechLayout><SectorEnforcementPage /></TechLayout>} />
          <Route path="/technology/:companyId" element={<TechLayout><TechCompanyProfilePage /></TechLayout>} />

          {/* Health section — all wrapped in HealthLayout (Silk bg) */}
          <Route path="/health" element={<HealthLayout><HealthDashboardPage /></HealthLayout>} />
          <Route path="/health/companies" element={<HealthLayout><HealthCompaniesPage /></HealthLayout>} />
          <Route path="/health/compare" element={<HealthLayout><HealthComparePage /></HealthLayout>} />
          {/* Pipeline + FDA Approvals moved to WTP Research. Drug Lookup is
              deliberately not exposed here — the data stays in the backend. */}
          <Route path="/health/pipeline" element={<MovedToResearchPage />} />
          <Route path="/health/fda-approvals" element={<MovedToResearchPage />} />
          <Route path="/health/lobbying" element={<HealthLayout><SectorLobbyingPage /></HealthLayout>} />
          <Route path="/health/contracts" element={<HealthLayout><SectorContractsPage /></HealthLayout>} />
          <Route path="/health/enforcement" element={<HealthLayout><SectorEnforcementPage /></HealthLayout>} />
          <Route path="/health/:companyId" element={<HealthLayout><HealthCompanyProfilePage /></HealthLayout>} />

          {/* Energy section — all wrapped in EnergyLayout (blur-blob bg) */}
          <Route path="/energy" element={<EnergyLayout><EnergyDashboardPage /></EnergyLayout>} />
          <Route path="/energy/companies" element={<EnergyLayout><EnergyCompaniesPage /></EnergyLayout>} />
          <Route path="/energy/compare" element={<EnergyLayout><EnergyComparePage /></EnergyLayout>} />
          <Route path="/energy/lobbying" element={<EnergyLayout><SectorLobbyingPage /></EnergyLayout>} />
          <Route path="/energy/contracts" element={<EnergyLayout><SectorContractsPage /></EnergyLayout>} />
          <Route path="/energy/enforcement" element={<EnergyLayout><SectorEnforcementPage /></EnergyLayout>} />
          <Route path="/energy/:companyId" element={<EnergyLayout><EnergyCompanyProfilePage /></EnergyLayout>} />

          {/* Transportation section — all wrapped in TransportationLayout */}
          <Route path="/transportation" element={<TransportationLayout><TransportationDashboardPage /></TransportationLayout>} />
          <Route path="/transportation/companies" element={<TransportationLayout><TransportationCompaniesPage /></TransportationLayout>} />
          <Route path="/transportation/compare" element={<TransportationLayout><TransportationComparePage /></TransportationLayout>} />
          <Route path="/transportation/lobbying" element={<TransportationLayout><SectorLobbyingPage /></TransportationLayout>} />
          <Route path="/transportation/contracts" element={<TransportationLayout><SectorContractsPage /></TransportationLayout>} />
          <Route path="/transportation/enforcement" element={<TransportationLayout><SectorEnforcementPage /></TransportationLayout>} />
          <Route path="/transportation/:companyId" element={<TransportationLayout><TransportationCompanyProfilePage /></TransportationLayout>} />

          {/* Defense section — all wrapped in DefenseLayout */}
          <Route path="/defense" element={<DefenseLayout><DefenseDashboardPage /></DefenseLayout>} />
          <Route path="/defense/companies" element={<DefenseLayout><DefenseCompaniesPage /></DefenseLayout>} />
          <Route path="/defense/compare" element={<DefenseLayout><DefenseComparePage /></DefenseLayout>} />
          <Route path="/defense/lobbying" element={<DefenseLayout><SectorLobbyingPage /></DefenseLayout>} />
          <Route path="/defense/contracts" element={<DefenseLayout><SectorContractsPage /></DefenseLayout>} />
          <Route path="/defense/enforcement" element={<DefenseLayout><SectorEnforcementPage /></DefenseLayout>} />
          <Route path="/defense/:companyId" element={<DefenseLayout><DefenseCompanyProfilePage /></DefenseLayout>} />

          {/* Chemicals section — all wrapped in ChemicalsLayout */}
          <Route path="/chemicals" element={<ChemicalsLayout><ChemicalsDashboardPage /></ChemicalsLayout>} />
          <Route path="/chemicals/companies" element={<ChemicalsLayout><ChemicalsCompaniesPage /></ChemicalsLayout>} />
          <Route path="/chemicals/compare" element={<ChemicalsLayout><ChemicalsComparePage /></ChemicalsLayout>} />
          <Route path="/chemicals/lobbying" element={<ChemicalsLayout><SectorLobbyingPage /></ChemicalsLayout>} />
          <Route path="/chemicals/contracts" element={<ChemicalsLayout><SectorContractsPage /></ChemicalsLayout>} />
          <Route path="/chemicals/enforcement" element={<ChemicalsLayout><SectorEnforcementPage /></ChemicalsLayout>} />
          <Route path="/chemicals/:companyId" element={<ChemicalsLayout><ChemicalsCompanyProfilePage /></ChemicalsLayout>} />

          {/* Agriculture section — all wrapped in AgricultureLayout */}
          <Route path="/agriculture" element={<AgricultureLayout><AgricultureDashboardPage /></AgricultureLayout>} />
          <Route path="/agriculture/companies" element={<AgricultureLayout><AgricultureCompaniesPage /></AgricultureLayout>} />
          <Route path="/agriculture/compare" element={<AgricultureLayout><AgricultureComparePage /></AgricultureLayout>} />
          <Route path="/agriculture/lobbying" element={<AgricultureLayout><SectorLobbyingPage /></AgricultureLayout>} />
          <Route path="/agriculture/contracts" element={<AgricultureLayout><SectorContractsPage /></AgricultureLayout>} />
          <Route path="/agriculture/enforcement" element={<AgricultureLayout><SectorEnforcementPage /></AgricultureLayout>} />
          <Route path="/agriculture/:companyId" element={<AgricultureLayout><AgricultureCompanyProfilePage /></AgricultureLayout>} />

          {/* Telecommunications section — all wrapped in TelecomLayout */}
          <Route path="/telecom" element={<TelecomLayout><TelecomDashboardPage /></TelecomLayout>} />
          <Route path="/telecom/companies" element={<TelecomLayout><TelecomCompaniesPage /></TelecomLayout>} />
          <Route path="/telecom/compare" element={<TelecomLayout><TelecomComparePage /></TelecomLayout>} />
          <Route path="/telecom/lobbying" element={<TelecomLayout><SectorLobbyingPage /></TelecomLayout>} />
          <Route path="/telecom/contracts" element={<TelecomLayout><SectorContractsPage /></TelecomLayout>} />
          <Route path="/telecom/enforcement" element={<TelecomLayout><SectorEnforcementPage /></TelecomLayout>} />
          <Route path="/telecom/:companyId" element={<TelecomLayout><TelecomCompanyProfilePage /></TelecomLayout>} />

          {/* Education section — all wrapped in EducationLayout */}
          <Route path="/education" element={<EducationLayout><EducationDashboardPage /></EducationLayout>} />
          <Route path="/education/companies" element={<EducationLayout><EducationCompaniesPage /></EducationLayout>} />
          <Route path="/education/compare" element={<EducationLayout><EducationComparePage /></EducationLayout>} />
          <Route path="/education/lobbying" element={<EducationLayout><SectorLobbyingPage /></EducationLayout>} />
          <Route path="/education/contracts" element={<EducationLayout><SectorContractsPage /></EducationLayout>} />
          <Route path="/education/enforcement" element={<EducationLayout><SectorEnforcementPage /></EducationLayout>} />
          <Route path="/education/:companyId" element={<EducationLayout><EducationCompanyProfilePage /></EducationLayout>} />

          {/* Agenda is canonical; keep /civic as a compatibility redirect. */}
          <Route path="/agenda" element={<AgendaPage />} />
          <Route path="/civic" element={<Navigate to="/agenda" replace />} />
          <Route path="/civic/state/:state" element={<CivicStatePage />} />
          <Route path="/civic/promises" element={<CivicHubPage />} />
          <Route path="/civic/promises/:promiseId" element={<PromiseDetailPage />} />
          <Route path="/civic/proposals" element={<CivicHubPage />} />
          <Route path="/civic/annotations" element={<CivicHubPage />} />
          <Route path="/civic/badges" element={<BadgesPage />} />
          <Route path="/civic/verify" element={<CivicVerifyPage />} />

          {/* Stories — moved to the Journal site */}
          <Route path="/stories" element={<MovedToJournalPage />} />
          <Route path="/stories/:slug" element={<MovedToJournalPage />} />

          {/* Zip Code Lookup */}
          <Route path="/lookup" element={<ZipLookupPage />} />

          {/* Digest signup */}
          <Route path="/digest" element={<DigestSignupPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/signup" element={<SignupPage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/reset-password" element={<ResetPasswordPage />} />
          <Route path="/account" element={<AccountPage />} />
          <Route path="/saved" element={<SavedVideosPage />} />

          {/* Legal / Info pages */}
          <Route path="/privacy" element={<PrivacyPolicyPage />} />
          <Route path="/terms" element={<TermsOfUsePage />} />
          <Route path="/disclaimer" element={<DisclaimerPage />} />
          <Route path="/about" element={<AboutPage />} />
          <Route path="/cite" element={<CitePage />} />
          <Route path="/citation" element={<CitePage />} />
          <Route path="/how-to-cite" element={<CitePage />} />
          <Route path="/api" element={<ApiAccessPage />} />
          <Route path="/api/docs" element={<ApiDocsPage />} />
          <Route path="/docs" element={<ApiDocsPage />} />
          <Route path="/developers" element={<ApiAccessPage />} />
          <Route path="/data" element={<ApiAccessPage />} />
          <Route path="/pricing" element={<PricingPage />} />
          <Route path="/plans" element={<PricingPage />} />
          <Route path="/methodology" element={<MethodologyPage />} />

          {/* Coming Soon */}
          <Route path="/coming-soon/:slug" element={<ComingSoonPage />} />

          {/* 404 */}
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </Suspense>
      <Analytics />
      <SpeedInsights />
    </BrowserRouter>
    </AuthProvider>
  </ErrorBoundary>
);

export default App;
