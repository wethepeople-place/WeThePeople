import { useLocation } from 'react-router-dom';
import StatusPage from '../components/StatusPage';

const tools: Record<string, string> = {
  '/technology/patents': 'Patent search',
  '/health/pipeline': 'Clinical trial pipeline',
  '/health/fda-approvals': 'FDA approvals',
  '/finance/insider-trades': 'Insider trades',
  '/finance/market-movers': 'Market movers',
  '/finance/news': 'Financial news',
  '/finance/complaints': 'Consumer complaints',
};

export default function MovedToResearchPage() {
  const { pathname } = useLocation();
  const sectorPath = pathname.split('/').slice(0, 2).join('/');
  return (
    <StatusPage
      title={tools[pathname] || 'Research'}
      message="This research tool is currently unavailable."
      actions={[{ label: 'Back to the sector dashboard', primary: true, to: sectorPath }]}
    />
  );
}
