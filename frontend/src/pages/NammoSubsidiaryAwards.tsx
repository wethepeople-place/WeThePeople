import { useEffect, useState } from 'react';
import { getApiBaseUrl } from '../api/client';
import { Building2 } from 'lucide-react';
import { ProfileRecordCard, ProfileRecordMeta, ProfileSection } from '../components/sector/SectorProfileLayout';
import snapshot from './nammoSubsidiaryAwards.json';

export const subsidiaryCount = snapshot.groups.reduce((total, group) => total + group.awards.length, 0);

export function hasNammoAwards(id?: string, name?: string) {
  return id === 'nammo' && name === 'Nammo AS';
}

export function validateSnapshot(data: typeof snapshot) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(data.reviewed) || data.reviewed < snapshot.reviewed
    || data.groups.length !== snapshot.groups.length) return false;
  const ids = new Set<string>();
  return snapshot.groups.every(seed => {
    const group = data.groups.find(g => g.uei === seed.uei && g.name === seed.name);
    if (!group || !seed.awards.every(old => group.awards.some(a => a.id === old.id))) return false;
    return group.awards.every(a => {
      if (!/^CONT_AWD_[A-Za-z0-9_.-]+$/.test(a.id) || ids.has(a.id)
        || !Number.isFinite(a.amount) || typeof a.agency !== 'string'
        || typeof a.number !== 'string' || typeof a.date !== 'string'
        || !snapshot.groups.some(g => g.awards.some(old => old.parentUei === a.parentUei))) return false;
      ids.add(a.id);
      return true;
    });
  });
}

export function useSubsidiaryAwards(enabled: boolean) {
  const [data, setData] = useState(snapshot);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    fetch(getApiBaseUrl() + '/subsidiary-awards/nammo.json', { signal: controller.signal })
      .then(response => {
        if (!response.ok) throw new Error('Subsidiary feed unavailable');
        return response.json();
      })
      .then(next => {
        if (!controller.signal.aborted && validateSnapshot(next)) setData(next);
      })
      .catch(() => { /* Keep the dated, verified release snapshot. */ });
    return () => controller.abort();
  }, [enabled]);
  return data;
}

const usd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });

export default function NammoSubsidiaryAwards({ accent, data = snapshot }: { accent: string; data?: typeof snapshot }) {
  return (
    <ProfileSection title="Subsidiary contracts" count={data.groups.reduce((total, g) => total + g.awards.length, 0)} icon={Building2} accent={accent}>
      <p style={{ color: 'var(--color-text-2)', lineHeight: 1.6, marginBottom: 16 }}>
        USAspending lists Nammo AS as the parent of these {data.groups.length} recipients.
        These awards are excluded from direct contract totals. Verified {data.reviewed}.
      </p>
      {data.groups.map(({ name, uei, awards }) => (
        <details key={uei} style={{ borderTop: '1px solid var(--color-border)', padding: '14px 0' }}>
          <summary style={{ cursor: 'pointer', lineHeight: 1.6, fontWeight: 600, overflowWrap: 'anywhere' }}>
            {name} <span style={{ color: accent }}>({awards.length})</span>
          </summary>
          <div style={{ display: 'grid', gap: 10, marginTop: 12, gridTemplateColumns: 'minmax(0, 1fr)' }}>
            {awards.map(award => (
              <ProfileRecordCard
                key={award.id}
                accent={accent}
                title={award.number}
                amount={usd.format(award.amount)}
                url={'https://www.usaspending.gov/award/' + encodeURIComponent(award.id)}
                meta={<ProfileRecordMeta items={[
                  { value: award.agency }, { value: award.date },
                  { label: 'Recipient UEI', value: uei }, { label: 'Parent UEI', value: award.parentUei },
                ]} />}
              />
            ))}
          </div>
        </details>
      ))}
    </ProfileSection>
  );
}
