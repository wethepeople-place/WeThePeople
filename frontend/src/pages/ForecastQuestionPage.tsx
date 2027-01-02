import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { fetchExternalForecastById, fetchForecastById, type ExternalForecastMarket, type ForecastMarket } from '../api/civic';
import { ForecastDetails } from '../components/OfficialFeedCard';
import { PoliticsSectorHeader } from '../components/SectorHeader';

export default function ForecastQuestionPage() {
  const { kind, id } = useParams();
  if (kind !== 'market' && kind !== 'external') return <Link to="/forecasts">All forecasts</Link>;
  return <Question key={`${kind}-${id}`} external={kind === 'external'} id={Number(id)} />;
}

function Question({ external, id }: { external: boolean; id: number }) {
  const [market, setMarket] = useState<ExternalForecastMarket | ForecastMarket>();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!Number.isSafeInteger(id) || id <= 0) { setFailed(true); return; }
    let active = true;
    const request = external ? fetchExternalForecastById(id) : fetchForecastById(id);
    request.then((data) => { if (active) setMarket(data); })
      .catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [external, id]);

  return <div className="forecast-page modern-theme-page min-h-screen bg-[#0B1326] text-[#DAE2FD]">
    <PoliticsSectorHeader />
    <main className="mx-auto max-w-2xl px-4 py-8">
      <Link to="/forecasts" className="text-sm font-bold text-sky-200 underline">All forecasts</Link>
      {!market ? <p role="status" className="mt-6">{failed ? 'This forecast is unavailable.' : 'Loading forecast…'}</p> : <>
        <h1 className="mt-5 text-2xl font-bold text-white">{market.question}</h1>
        <ForecastDetails initialChoice={market.current_user_choice} item={{
          id: String(id), headline: market.question,
          event_type: 'status' in market && market.status === 'resolved' ? 'forecast_resolved' : 'forecast_opened',
          forecast_status: 'status' in market ? market.status : 'open',
          forecast_closes_at: market.closes_at,
          forecast_market_id: external ? null : id,
          forecast_external_id: external ? id : null,
          forecast_resolved_option: 'resolved_option' in market ? market.resolved_option : null,
          forecast_options: 'outcomes' in market
            ? market.outcomes.map(option => ({ ...option, probability: option.probability / 100 }))
            : market.options,
        }} />
        {'status' in market && market.status !== 'open' && <p className="mt-4 font-bold">Status · {market.status} {market.resolved_option}</p>}
        {market.context_bullets?.length ? <ul className="mt-5 list-disc space-y-2 pl-5">{market.context_bullets.map((text, index) => <li key={index}>{text}</li>)}</ul> : null}
        {market.source_url && <a href={market.source_url} target="_blank" rel="noopener noreferrer" className="mt-5 inline-block font-bold text-sky-200 underline">View source</a>}
      </>}
    </main>
  </div>;
}
