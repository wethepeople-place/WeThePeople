import { getSiteIdentity } from '../siteIdentity';
import React from 'react';
import LongformDoc, {
  type LongformSection,
} from '../components/LongformDoc';
import { LEGAL_LAST_UPDATED } from '../config';

const pg = import.meta.env.VITE_SITE_IDENTITY === 'politicsgram';
const { privacyEmail } = getSiteIdentity();

// Content for the Privacy Policy page. Four sections covering what we collect,
// what we don't, user rights, and our cookie posture. Rendered via the shared
// <LongformDoc> template.
const SECTIONS: LongformSection[] = [
  {
    num: 1,
    id: 'collect',
    title: 'What we collect',
    list: [
      'Email (only if you create an account or subscribe to the digest)',
      'Your private Civic Forecast choice, the Forecast question, and timestamps when you choose to participate',
      'ZIP code (only if you use Find My Rep â€” never persisted)',
      pg ? 'If you agree, Google Analytics receives a browser identifier, device information, broad page categories and the referring site to measure visits, traffic sources and engagement. Google processes your IP address to estimate general location.' : 'Anonymous usage analytics via a self-hosted instance (no third-party trackers)',
    ],
  },
  {
    num: 2,
    id: 'dont',
    title: "What we don't collect",
    list: [
      pg ? 'We disable advertising features and do not send account IDs, searches or individual Forecast choices to Google Analytics.' : 'No ad-tech cookies. No Facebook Pixel, no Google Analytics, no Segment.',
      'No precise geolocation.',
      'No political-affiliation inference.',
      'No sale, sharing, advertising profile, or public participant list based on Civic Forecast choices.',
    ],
  },
  {
    num: 3,
    id: 'rights',
    title: 'Your rights',
    body: [
      `Email ${privacyEmail} to export, correct, or delete your data. We respond within 30 days.`,
    ],
  },
  {
    num: 4,
    id: 'forecasts',
    title: 'Civic Forecast privacy',
    body: [
      'Your individual Forecast choices are private and are not included in logs, URLs, analytics, public profiles, or participant lists. Public totals and shares remain hidden until at least five real participants respond. Choices are used only to save your prediction and calculate thresholded community aggregates. Account exports include your choices, and account anonymization deletes them. Identifiable choices are retained while a Forecast is active and for no more than 12 months after final resolution while we implement the approved de-identification schedule.',
    ],
  },
  {
    num: 5,
    id: 'cookies',
    title: 'Cookies',
    body: [
      pg ? 'We use first-party cookies for sign-in. We store your analytics choice in this browser. Only if you allow analytics, Google Analytics sets first-party cookies that expire after 90 days of inactivity. Open Analytics preferences below and choose Decline to stop future measurement and remove those cookies. This does not erase previously collected data.' : 'Session cookies only, first-party, for authentication. No third-party cookies of any kind.',
    ],
  },
];

export default function PrivacyPolicyPage() {
  return (
    <LongformDoc
      overline="Privacy"
      title="What we collect and don't."
      lastUpdated={pg ? 'December 31, 2026' : LEGAL_LAST_UPDATED}
      extras={pg && <div className="flex flex-col items-start gap-4">
        <button className="rounded-lg border px-4 py-2 font-semibold" onClick={() => window.dispatchEvent(new Event('pg:analytics-settings'))}>Analytics preferences</button>
        <a className="underline" href="https://policies.google.com/technologies/partner-sites">How Google uses information from sites that use its services</a>
      </div>}
      sections={SECTIONS}
    />
  );
}
