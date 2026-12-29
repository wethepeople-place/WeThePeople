import { useEffect, useState } from 'react';
import { getApiBaseUrl } from '../api/client';
import { Building2 } from 'lucide-react';
import { ProfileRecordCard, ProfileRecordMeta, ProfileSection } from '../components/sector/SectorProfileLayout';
import nammo from './nammoSubsidiaryAwards.json';
import kratos from './kratosSubsidiaryAwards.json';
import parsons from './parsonsSubsidiaryAwards.json';

const profiles = [
  { id: 'nammo', name: 'Nammo AS', snapshot: nammo, since: 'October 2007' },
  { id: 'kratos', name: 'Kratos Defense & Security Solutions', snapshot: kratos, since: 'January 2026' },
  { id: 'parsons', name: 'Parsons Corporation', snapshot: parsons, since: 'January 2026' },
];
type Profile = typeof profiles[number];
type Snapshot = typeof nammo;

export function awardProfile(id?: string, name?: string) {
  return profiles.find(profile => profile.id === id && profile.name === name);
}

export function validateSnapshot(data: Snapshot, snapshot: Snapshot) {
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
        || !seed.awards.some(old => old.parentUei === a.parentUei)) return false;
      ids.add(a.id);
      return true;
    });
  });
}

export function useSubsidiaryAwards(profile?: Profile) {
  const [live, setLive] = useState<{ profile: Profile; data: Snapshot }>();
  useEffect(() => {
    if (!profile) return;
    const controller = new AbortController();
    fetch(getApiBaseUrl() + '/subsidiary-awards/' + profile.id + '.json', { signal: controller.signal })
      .then(response => {
        if (!response.ok) throw new Error('Subsidiary feed unavailable');
        return response.json();
      })
      .then(next => {
        if (!controller.signal.aborted && validateSnapshot(next, profile.snapshot)) setLive({ profile, data: next });
      })
      .catch(() => { /* Keep the dated, verified release snapshot. */ });
    return () => controller.abort();
  }, [profile]);
  return live && live.profile === profile ? live.data : profile?.snapshot;
}

const usd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });

export default function SubsidiaryAwards({ accent, data, profile }: { accent: string; data: Snapshot; profile: Profile }) {
  return (
    <ProfileSection title="Subsidiary contracts" count={data.groups.reduce((total, g) => total + g.awards.length, 0)} icon={Building2} accent={accent}>
      <p style={{ color: 'var(--color-text-2)', lineHeight: 1.6, marginBottom: 16 }}>
        USAspending names {profile.name} as the parent on these awards to selected recipients.
        Coverage includes contract activity since {profile.since}.
        These awards are excluded from direct contract totals. Verified {data.reviewed}.
      </p>
      {data.groups.map(({ name, uei, awards }) => (
        <details key={uei} style={{ borderTop: '1px solid var(--color-border)', padding: '14px 0' }}>
          <summary style={{ cursor: 'pointer', lineHeight: 1.6, fontWeight: 600, overflowWrap: 'anywhere' }}>
            {name} <span style={{ color: accent }}>({awards.length})</span>
            {data.groups.filter(g => g.name === name).length > 1 && (
              <small style={{ display: 'block', fontWeight: 400, color: 'var(--color-text-2)' }}>Recipient UEI {uei}</small>
            )}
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
