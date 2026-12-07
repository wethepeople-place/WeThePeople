export type PromiseCoverage = {
  sourceLabel: string;
  sourceUrl: string;
  sourceType: string;
  reviewedSections: number;
  totalSections: number;
  reviewedOn: string;
  scope: string;
  evidencePolicy: string;
  criteria: Record<string, string>;
};

const LAWLER_SOURCE = 'https://www.lawlerforcongress.com/issues/';

const COVERAGE: Record<string, PromiseCoverage> = {
  michael_lawler: {
    sourceLabel: 'Mike Lawler for Congress — Issues',
    sourceUrl: LAWLER_SOURCE,
    sourceType: 'Official campaign platform',
    reviewedSections: 15,
    totalSections: 15,
    reviewedOn: '2026-12-07',
    scope: 'All 15 priority sections shown on the official campaign issues index.',
    evidencePolicy: 'Only explicitly named or editorially linked legislation is shown. Broad topic-keyword matches are excluded.',
    criteria: {
      'Deliver tax relief so families keep more of what they earn': 'Look for enacted or advanced tax provisions that deliver the campaign’s stated SALT, child-credit, Social Security, tips, overtime, childcare, school-supply, or youth-sports relief.',
      'Make healthcare more affordable and accessible': 'Look for concrete action that lowers premiums or treatment costs, preserves coverage, expands the healthcare workforce, or improves access to care.',
      'Protect Social Security, Medicare, and Medicaid': 'Look for votes and legislation that protect benefits, eligibility, and program funding, while flagging actions that reduce coverage or benefits.',
      'Lower energy costs and end New York’s energy crisis': 'Look for measurable action on energy supply, Indian Point, natural-gas infrastructure, permitting, grid reliability, and household energy costs.',
      'Support law enforcement and crack down on crime': 'Look for legislation and funding that support police and first responders, strengthen public safety, or establish the specific criminal penalties described by the campaign.',
      'Stop waste, fraud, and abuse in federal spending': 'Look for independently measurable spending reductions, anti-fraud protections, oversight, or votes that materially increase or reduce federal deficits.',
      'Honor and support veterans and their families': 'Look for enacted or advanced improvements to veterans’ healthcare, transportation, housing, toxic-exposure protection, benefits, and family support.',
      'Secure the border and support immigration reform': 'Look for action on border enforcement and fentanyl trafficking alongside the promised reforms to legal immigration and workforce pathways.',
      'Improve housing affordability and home ownership': 'Look for legislation that expands housing supply, reduces regulatory barriers or rental costs, or creates credible homeownership assistance.',
      'Protect IVF services and find common ground on abortion': 'Look for concrete protection of IVF, contraception, and stated abortion exceptions, including votes that support or contradict those positions.',
      'Improve education and support parental rights': 'Look for action on school choice, career education, student-loan affordability, curriculum transparency, and the parental-rights policies described by the campaign.',
      'Promote a balanced, sensible approach on guns': 'Look for action supporting lawful ownership while advancing the stated safe-storage, red-flag, warrant, school-safety, and background-check measures.',
      'Ensure a strong national defense and military preparedness': 'Look for defense-authorisation votes and legislation that strengthen readiness, alliances, diplomacy, and counterterrorism as described by the campaign.',
      'Defend and support Israel': 'Look for votes and legislation supporting Israel, countering antisemitism, advancing regional normalisation, and addressing Iranian financing.',
      'Preserve the environment and responsible energy policy': 'Look for measurable protections for air, water, the Hudson River, climate resilience, and responsible energy or agricultural policy.',
    },
  },
};

export function getPromiseCoverage(personId: string) {
  return COVERAGE[personId] || null;
}

export function promiseSourceType(personId: string) {
  return COVERAGE[personId]?.sourceType || null;
}
