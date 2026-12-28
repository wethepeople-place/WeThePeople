import { useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import { getSiteIdentity } from '../siteIdentity';

const DEFAULT_TITLE = 'WeThePeople - Civic Feed, Public Data, and Action';
const DEFAULT_DESCRIPTION = 'Follow the civic feed, explore public data, track representatives and promises, and turn evidence into action.';
const INDEX_ROBOTS = 'index,follow,max-image-preview:large,max-snippet:-1,max-video-preview:-1';
const NOINDEX_ROBOTS = 'noindex,nofollow';

type Metadata = { title: string; description: string };

const EXACT_METADATA: Record<string, Metadata> = {
  '/': { title: DEFAULT_TITLE, description: DEFAULT_DESCRIPTION },
  '/about': { title: "About WeThePeople - Let's Fix America", description: 'Learn how WeThePeople connects nonpartisan public evidence, community discussion, representatives, promises, and action.' },
  '/agenda': { title: "The People's Agenda | WeThePeople", description: 'Explore national and community priorities connected to evidence, representatives, laws, elections, and action.' },
  '/promises': { title: 'Candidate Promises & Commitments | WeThePeople', description: 'Search candidates and follow sourced promises, policy commitments, evidence, and public outcomes.' },
  '/politics': { title: 'Politics Dashboard | WeThePeople', description: 'Explore representatives, legislation, committees, votes, activity, and public accountability records.' },
  '/politics/people': { title: 'Representatives & Public Officials | WeThePeople', description: 'Search public officials and review their legislation, votes, donors, trades, promises, and activity.' },
  '/politics/legislation': { title: 'Federal Legislation Tracker | WeThePeople', description: 'Track bills, official actions, sponsors, plain-language summaries, and ways to contact your representatives.' },
  '/politics/committees': { title: 'Congressional Committees | WeThePeople', description: 'Explore congressional committees, memberships, jurisdiction, legislation, and influence.' },
  '/politics/activity': { title: 'Government Activity | WeThePeople', description: 'Follow recent legislative activity, votes, public records, and official actions.' },
  '/politics/trades': { title: 'Congressional Trades | WeThePeople', description: 'Review congressional financial disclosures and trace reported stock trades to public officials.' },
  '/politics/find-rep': { title: 'Find Your Representatives | WeThePeople', description: 'Find the local, school-board, state, and federal officials who represent your address.' },
  '/politics/states': { title: 'Politics by State | WeThePeople', description: 'Explore state-level representatives, legislation, elections, and public records.' },
  '/jobs': { title: 'Federal Jobs | WeThePeople', description: 'Search current federal jobs and connect public-service opportunities to the issues you care about.' },
  '/act': { title: 'Take Civic Action | WeThePeople', description: 'Contact representatives, follow legislation, prepare to vote, and choose a specific civic action.' },
  '/run-for-office': { title: 'How to Run for Office | WeThePeople', description: 'Choose an office and follow a practical, state-aware path to becoming a candidate.' },
  '/discuss': { title: 'Civic Discussions | WeThePeople', description: 'Join evidence-linked civic conversations with transparent moderation and source context.' },
  '/forecasts': { title: 'Community Forecasts | WeThePeople', description: 'Make non-monetary civic forecasts with transparent resolution rules and public evidence.' },
  '/sectors': { title: 'Public Data by Sector | WeThePeople', description: 'Explore public records across finance, health, technology, energy, defense, transportation, agriculture, and more.' },
  '/influence': { title: 'Follow the Money in Politics | WeThePeople', description: 'Trace lobbying, donations, contracts, enforcement, trades, and political influence.' },
  '/influence/closed-loops': { title: 'Influence Loops | WeThePeople', description: 'Review evidence-linked relationships among lobbying, donations, committees, legislation, and contracts.' },
  '/influence/network': { title: 'Political Influence Network | WeThePeople', description: 'Explore relationships among public officials, companies, donations, lobbying, contracts, and legislation.' },
  '/influence/money-flow': { title: 'Political Money Flow | WeThePeople', description: 'Trace money flows among companies, lobbying, campaign donations, and public officials.' },
  '/influence/timeline': { title: 'Influence Timeline | WeThePeople', description: 'Review lobbying, donations, contracts, enforcement, and political activity over time.' },
  '/influence/anomalies': { title: 'Public-Record Anomalies | WeThePeople', description: 'Review unusual patterns detected across public lobbying, trade, contract, donation, and enforcement records.' },
  '/finance': { title: 'Finance & Political Influence | WeThePeople', description: 'Explore finance-sector lobbying, contracts, enforcement, institutions, and political influence.' },
  '/health': { title: 'Health Industry & Government | WeThePeople', description: 'Explore health-sector companies, lobbying, contracts, enforcement, policy, and public data.' },
  '/technology': { title: 'Technology Industry & Government | WeThePeople', description: 'Explore technology companies, lobbying, contracts, enforcement, patents, and political influence.' },
  '/energy': { title: 'Energy Industry & Government | WeThePeople', description: 'Explore energy companies, lobbying, contracts, enforcement, policy, and political influence.' },
  '/defense': { title: 'Defense Industry & Government | WeThePeople', description: 'Explore defense contractors, federal contracts, lobbying, enforcement, and political influence.' },
  '/transportation': { title: 'Transportation Industry & Government | WeThePeople', description: 'Explore transportation companies, contracts, lobbying, enforcement, and public policy.' },
  '/agriculture': { title: 'Agriculture Industry & Government | WeThePeople', description: 'Explore agriculture companies, subsidies, contracts, lobbying, enforcement, and public policy.' },
  '/chemicals': { title: 'Chemical Industry & Government | WeThePeople', description: 'Explore chemical companies, lobbying, contracts, enforcement, and environmental records.' },
  '/telecom': { title: 'Telecommunications & Government | WeThePeople', description: 'Explore telecom companies, lobbying, contracts, enforcement, and communications policy.' },
  '/education': { title: 'Education Industry & Government | WeThePeople', description: 'Explore education institutions, companies, lobbying, contracts, enforcement, and public policy.' },
  '/government': { title: 'Government Data | WeThePeople', description: 'Explore public institutions, civic records, and evidence about how government works.' },
  '/courts': { title: 'Court Cases & Judicial Records | WeThePeople', description: 'Explore court cases and public judicial records connected to civic issues.' },
  '/methodology': { title: 'Methodology & Data Sources | WeThePeople', description: 'Review WeThePeople data sources, methods, limitations, and evidence standards.' },
  '/cite': { title: 'How to Cite WeThePeople', description: 'Use recommended citations and source attribution for WeThePeople data and public records.' },
  '/privacy': { title: 'Privacy Policy | WeThePeople', description: 'Read the WeThePeople privacy policy.' },
  '/terms': { title: 'Terms of Use | WeThePeople', description: 'Read the WeThePeople terms of use.' },
  '/disclaimer': { title: 'Data Disclaimer | WeThePeople', description: 'Review important limitations and disclaimers for public data displayed by WeThePeople.' },
  '/api': { title: 'Public Data API | WeThePeople', description: 'Review access options for WeThePeople public-data APIs.' },
  '/api/docs': { title: 'API Documentation | WeThePeople', description: 'Browse WeThePeople public-data API documentation.' },
  '/pricing': { title: 'Plans & Access | WeThePeople', description: 'Review WeThePeople plans and data-access options.' },
  '/login': { title: 'Log In | WeThePeople', description: 'Log in to your WeThePeople account.' },
  '/signup': { title: 'Create an Account | WeThePeople', description: 'Create a WeThePeople account.' },
  '/forgot-password': { title: 'Reset Your Password | WeThePeople', description: 'Request a WeThePeople password reset.' },
  '/reset-password': { title: 'Choose a New Password | WeThePeople', description: 'Complete a WeThePeople password reset.' },
  '/account': { title: 'Your Account | WeThePeople', description: 'Manage your WeThePeople account.' },
  '/saved': { title: 'Saved Items | WeThePeople', description: 'Review your saved WeThePeople items.' },
  '/search': { title: 'Search | WeThePeople', description: 'Search WeThePeople.' },
  '/act/moderation': { title: 'Action Moderation | WeThePeople', description: 'Review civic action submissions.' },
};

const NOINDEX_PATHS = new Set([
  '/account', '/saved', '/login', '/signup', '/forgot-password', '/reset-password',
  '/act/moderation', '/forecasts/moderation', '/search',
]);

const ISSUE_LABELS: Record<string, string> = {
  'hemp-cannabis': 'Hemp & Cannabis',
  'police-conduct': 'Police Conduct',
  'ai-safety': 'AI Safety',
  wars: 'Wars',
  'housing-rent': 'Housing & Rent',
  'education-student-debt': 'Education & Student Debt',
  'jobs-unemployment': 'Jobs & Unemployment',
  'poverty-hunger-homelessness': 'Poverty, Hunger & Homelessness',
  'taxes': 'Taxes & Tax Reform',
  'climate-environment': 'Environment & Climate',
  'crime-violence': 'Crime & Violence',
  'health-care-costs': 'Health Care Costs',
  'food-costs-security': 'Food Costs & Food Security',
  'federal-budget-debt': 'Federal Budget & Debt',
  'welfare-entitlements': 'Welfare & Entitlement Reform',
  wages: 'Wages & Minimum Wage',
  'government-corruption': 'Government Corruption & Fraud',
  'social-security': 'Social Security',
  'trade-tariffs': 'Trade & Tariffs',
};

function normalizePath(pathname: string) {
  const clean = pathname.replace(/\/+$/, '');
  return clean || '/';
}

function canonicalPath(pathname: string) {
  if (pathname === '/videos' || pathname === '/watch') return '/';
  if (pathname.startsWith('/videos/')) return pathname.replace('/videos/', '/watch/');
  if (pathname === '/civic') return '/agenda';
  if (pathname === '/citation' || pathname === '/how-to-cite') return '/cite';
  if (pathname === '/plans') return '/pricing';
  if (pathname === '/docs') return '/api/docs';
  if (pathname === '/developers' || pathname === '/data') return '/api';
  return pathname;
}

function humanize(value: string) {
  return decodeURIComponent(value)
    .replace(/[-_]+/g, ' ')
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function metadataFor(pathname: string): Metadata {
  const exact = EXACT_METADATA[pathname];
  if (exact) return exact;

  const issue = pathname.match(/^\/issues\/([^/]+)$/);
  if (issue) {
    const label = ISSUE_LABELS[issue[1]] || humanize(issue[1]);
    return {
      title: `${label} Issue Hub | WeThePeople`,
      description: `Explore evidence, videos, legislation, representatives, jobs, and civic action related to ${label}.`,
    };
  }

  const promise = pathname.match(/^\/promises\/([^/]+)(?:\/[^/]+)?$/);
  if (promise) return {
    title: `${humanize(promise[1])} Promises & Commitments | WeThePeople`,
    description: `Review sourced promises, policy commitments, evidence, and public outcomes for ${humanize(promise[1])}.`,
  };

  const person = pathname.match(/^\/politics\/people\/([^/]+)$/);
  if (person) return {
    title: `${humanize(person[1])} - Public Record | WeThePeople`,
    description: `Review legislation, votes, committees, donors, trades, promises, and public activity for ${humanize(person[1])}.`,
  };

  const bill = pathname.match(/^\/politics\/bill\/([^/]+)$/);
  if (bill) return {
    title: `${humanize(bill[1])} - Bill Details | WeThePeople`,
    description: `Review the summary, status, sponsors, actions, official sources, and representative contact options for ${humanize(bill[1])}.`,
  };

  const watch = pathname.match(/^\/watch\/([^/]+)$/);
  if (watch) return {
    title: 'Civic Video & Discussion | WeThePeople',
    description: 'Watch a civic video, examine its source and context, join the discussion, and choose an action.',
  };

  const sectorEntity = pathname.match(/^\/(finance|health|technology|energy|defense|transportation|agriculture|chemicals|telecom|education)\/([^/]+)$/);
  if (sectorEntity) return {
    title: `${humanize(sectorEntity[2])} - Public Records | WeThePeople`,
    description: `Explore public contracts, lobbying, enforcement, political spending, and source records connected to ${humanize(sectorEntity[2])}.`,
  };

  return { title: DEFAULT_TITLE, description: DEFAULT_DESCRIPTION };
}

function setMeta(selector: string, attributes: Record<string, string>) {
  let element = document.head.querySelector<HTMLMetaElement>(selector);
  if (!element) {
    element = document.createElement('meta');
    document.head.appendChild(element);
  }
  Object.entries(attributes).forEach(([name, value]) => element!.setAttribute(name, value));
}

export default function SeoRouteMetadata() {
  const location = useLocation();
  const site = getSiteIdentity();

  useEffect(() => {
    const path = normalizePath(location.pathname);
    const canonicalRoute = canonicalPath(path);
    const canonical = `${site.origin}${canonicalRoute}`;
    const metadata = metadataFor(canonicalRoute);
    const title = metadata.title.replaceAll('WeThePeople', site.name);
    const description = metadata.description.replaceAll('WeThePeople', site.name);
    const noindex = NOINDEX_PATHS.has(path) || path.endsWith('/moderation') || canonicalRoute !== path;

    document.title = title;
    setMeta('meta[name="description"]', { name: 'description', content: description });
    setMeta('meta[name="robots"]', { name: 'robots', content: noindex ? NOINDEX_ROBOTS : INDEX_ROBOTS });
    setMeta('meta[property="og:title"]', { property: 'og:title', content: title });
    setMeta('meta[property="og:description"]', { property: 'og:description', content: description });
    setMeta('meta[property="og:url"]', { property: 'og:url', content: canonical });
    setMeta('meta[name="twitter:title"]', { name: 'twitter:title', content: title });
    setMeta('meta[name="twitter:description"]', { name: 'twitter:description', content: description });

    let canonicalLink = document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]');
    if (!canonicalLink) {
      canonicalLink = document.createElement('link');
      canonicalLink.rel = 'canonical';
      document.head.appendChild(canonicalLink);
    }
    canonicalLink.href = canonical;
  }, [location.pathname, site]);

  return null;
}

