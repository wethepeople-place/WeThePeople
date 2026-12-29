import { Building2 } from 'lucide-react';
import { ProfileRecordCard, ProfileRecordMeta, ProfileSection } from '../components/sector/SectorProfileLayout';
import snapshot from './nammoSubsidiaryAwards.json';

export const subsidiaryCount = snapshot.groups.reduce((total, group) => total + group.awards.length, 0);

export function hasNammoAwards(id?: string, name?: string) {
  return id === 'nammo' && name === 'Nammo AS';
}

const usd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });

export default function NammoSubsidiaryAwards({ accent }: { accent: string }) {
  return (
    <ProfileSection title="Subsidiary contracts" count={subsidiaryCount} icon={Building2} accent={accent}>
      <p style={{ color: 'var(--color-text-2)', lineHeight: 1.6, marginBottom: 16 }}>
        USAspending lists Nammo AS as the parent of these {snapshot.groups.length} recipients.
        These awards are excluded from direct contract totals. Reviewed {snapshot.reviewed}.
      </p>
      {snapshot.groups.map(({ name, uei, awards }) => (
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
