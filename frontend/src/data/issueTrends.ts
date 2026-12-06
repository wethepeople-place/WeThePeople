import type { EvidenceSeries, IssueSource } from '../api/issues';

type AnnualValue = readonly [year: number, value: number];

const retrievedAt = '2026-12-01T00:00:00Z';
const source = (publisher: string, url: string): IssueSource => ({ publisher, url, retrieved_at: retrievedAt });

function annualSeries(
  key: string,
  title: string,
  unit: string,
  publisher: string,
  url: string,
  values: readonly AnnualValue[],
): EvidenceSeries {
  const seriesSource = source(publisher, url);
  return {
    key,
    title,
    unit,
    geography: { type: 'country', id: 'US' },
    source: seriesSource,
    observations: values.map(([year, value]) => ({
      date: `${year}-12-31`,
      value,
      source_record_id: `${key}-${year}`,
      source: seriesSource,
    })),
  };
}

const censusMigration = annualSeries(
  'census-net-international-migration-2021-2025', 'Net international migration to the United States', 'people',
  'U.S. Census Bureau, Population Estimates Program',
  'https://www2.census.gov/programs-surveys/popest/datasets/2020-2025/state/totals/NST-EST2025-ALLDATA.csv',
  [[2021, 376026], [2022, 1672112], [2023, 2264137], [2024, 2734468], [2025, 1262202]],
);
const gdpGrowth = annualSeries(
  'bea-real-gdp-growth', 'Real gross domestic product growth', 'percent',
  'U.S. Bureau of Economic Analysis via FRED', 'https://fred.stlouisfed.org/series/A191RL1A225NBEA',
  [[2021, 6.3], [2022, 2.4], [2023, 2.9], [2024, 3.0], [2025, 2.3]],
);
const uninsuredRate = annualSeries(
  'census-uninsured-rate', 'People without health insurance', 'percent',
  'U.S. Census Bureau, Current Population Survey', 'https://www.census.gov/library/publications/2026/demo/p60-291.html',
  [[2021, 8.3], [2022, 7.9], [2023, 8.0], [2024, 8.0], [2025, 7.9]],
);
const cpi = annualSeries(
  'bls-consumer-price-index', 'Consumer Price Index', 'index 1982-84=100',
  'U.S. Bureau of Labor Statistics via FRED', 'https://fred.stlouisfed.org/series/CPIAUCSL',
  [[2021, 280.845], [2022, 298.832], [2023, 308.741], [2024, 317.604], [2025, 326.031]],
);
const rentCpi = annualSeries(
  'bls-rent-primary-residence-cpi', 'Rent of primary residence price index', 'index 1982-84=100',
  'U.S. Bureau of Labor Statistics via FRED', 'https://fred.stlouisfed.org/series/CUUR0000SEHA',
  [[2021, 349.136], [2022, 370.199], [2023, 399.643], [2024, 420.060], [2025, 434.889]],
);
const tuitionCpi = annualSeries(
  'bls-college-tuition-fees-cpi', 'College tuition and fees price index', 'index Dec. 1997=100',
  'U.S. Bureau of Labor Statistics via FRED', 'https://fred.stlouisfed.org/series/CUSR0000SEEB01',
  [[2021, 798.837], [2022, 824.931], [2023, 846.897], [2024, 879.172], [2025, 904.622]],
);
const unemployment = annualSeries(
  'bls-unemployment-rate', 'Unemployment rate', 'percent',
  'U.S. Bureau of Labor Statistics via FRED', 'https://fred.stlouisfed.org/series/UNRATE',
  [[2021, 3.9], [2022, 3.5], [2023, 3.8], [2024, 4.1], [2025, 4.4]],
);
const hourlyEarnings = annualSeries(
  'bls-average-hourly-earnings', 'Average hourly earnings, total private', 'USD per hour',
  'U.S. Bureau of Labor Statistics via FRED', 'https://fred.stlouisfed.org/series/CES0500000003',
  [[2021, 31.39], [2022, 32.94], [2023, 34.29], [2024, 35.69], [2025, 37.02]],
);
const povertyRate = annualSeries(
  'census-official-poverty-rate', 'Official poverty rate', 'percent',
  'U.S. Census Bureau via FRED', 'https://fred.stlouisfed.org/series/PPAAUS00000A156NCEN',
  [[2020, 11.9], [2021, 12.8], [2022, 12.6], [2023, 12.5], [2024, 12.1]],
);
const federalReceiptsShare = annualSeries(
  'bea-federal-receipts-share-gdp', 'Federal receipts as a share of GDP', 'percent of GDP',
  'U.S. Office of Management and Budget via FRED', 'https://fred.stlouisfed.org/series/FYFRGDA188S',
  [[2021, 17.03868], [2022, 18.78808], [2023, 15.95379], [2024, 16.74122], [2025, 16.96175]],
);
const energyCo2 = annualSeries(
  'eia-energy-related-co2', 'U.S. energy-related carbon dioxide emissions', 'million metric tons',
  'U.S. Energy Information Administration', 'https://www.eia.gov/environment/emissions/carbon/',
  [[2021, 4906], [2022, 4945], [2023, 4799], [2024, 4789], [2025, 4904]],
);
const violentCrime = annualSeries(
  'fbi-violent-crime-rate', 'Violent crime rate', 'offenses per 100,000 people',
  'Federal Bureau of Investigation, Crime Data Explorer',
  'https://cde.ucr.cjis.gov/LATEST/resources/reports/UCR%20Summary%20of%20Reported%20Crimes%20in%20the%20Nation%202024.pdf',
  [[2020, 392.3], [2021, 370.4], [2022, 389.6], [2023, 379.5], [2024, 359.1]],
);
const medicalCpi = annualSeries(
  'bls-medical-care-cpi', 'Medical care price index', 'index 1982-84=100',
  'U.S. Bureau of Labor Statistics via FRED', 'https://fred.stlouisfed.org/series/CPIMEDSL',
  [[2021, 531.045], [2022, 552.002], [2023, 554.406], [2024, 570.110], [2025, 588.092]],
);
const foodCpi = annualSeries(
  'bls-food-cpi', 'Food price index', 'index 1982-84=100',
  'U.S. Bureau of Labor Statistics via FRED', 'https://fred.stlouisfed.org/series/CPIUFDSL',
  [[2021, 287.812], [2022, 317.813], [2023, 326.434], [2024, 334.464], [2025, 344.632]],
);
const debtShare = annualSeries(
  'treasury-federal-debt-share-gdp', 'Federal debt as a share of GDP', 'percent of GDP',
  'U.S. Department of the Treasury and U.S. Bureau of Economic Analysis via FRED',
  'https://fred.stlouisfed.org/series/GFDEGDQ188S',
  [[2021, 119.31269], [2022, 117.35098], [2023, 119.45309], [2024, 121.01285], [2025, 122.41233]],
);
const corruptionConvictions = annualSeries(
  'doj-public-corruption-convictions', 'Federal public-corruption convictions', 'convictions',
  'U.S. Department of Justice, Public Integrity Section', 'https://www.justice.gov/criminal/criminal-pin/file/1567196/dl',
  [[2019, 734], [2020, 469], [2021, 598], [2022, 589], [2023, 550]],
);
const socialSecurityBeneficiaries = annualSeries(
  'ssa-oasdi-beneficiaries', 'Social Security beneficiaries', 'people',
  'Social Security Administration, Office of the Chief Actuary', 'https://www.ssa.gov/oact/STATS/OASDIbenies.html',
  [[2021, 65228238], [2022, 65994457], [2023, 67076966], [2024, 68455973], [2025, 70451490]],
);
const tradeDeficit = annualSeries(
  'census-bea-trade-deficit', 'Goods and services trade deficit', 'USD billions, December',
  'U.S. Census Bureau and U.S. Bureau of Economic Analysis via FRED', 'https://fred.stlouisfed.org/series/BOPGSTB',
  [[2021, 77.887], [2022, 68.374], [2023, 61.283], [2024, 96.849], [2025, 76.078]],
);

const marijuanaPastYearUse = annualSeries(
  'samhsa-past-year-marijuana-use',
  'People reporting marijuana use in the past year',
  'million people age 12+',
  'SAMHSA, 2025 National Survey on Drug Use and Health',
  'https://www.samhsa.gov/data/sites/default/files/reports/rpt57150/2025-nsduh-annual-national-html/2025-nsduh-annual-national.htm',
  [[2021, 53.181], [2022, 61.901], [2023, 61.816], [2024, 64.194], [2025, 61.590]],
);

/** The blue-bar public outcome shown first on every Agenda issue guide. */
export const ISSUE_TRENDS: Record<string, EvidenceSeries> = {
  immigration: censusMigration,
  economy: gdpGrowth,
  'health-care-reform': uninsuredRate,
  'cost-of-living': cpi,
  inflation: cpi,
  'housing-rent': rentCpi,
  'education-student-debt': tuitionCpi,
  'jobs-unemployment': unemployment,
  'poverty-hunger-homelessness': povertyRate,
  taxes: federalReceiptsShare,
  'climate-environment': energyCo2,
  'crime-violence': violentCrime,
  'health-care-costs': medicalCpi,
  'food-costs-security': foodCpi,
  'federal-budget-debt': debtShare,
  'welfare-entitlements': povertyRate,
  wages: hourlyEarnings,
  'government-corruption': corruptionConvictions,
  'social-security': socialSecurityBeneficiaries,
  'trade-tariffs': tradeDeficit,
  'hemp-cannabis': marijuanaPastYearUse,
};

export const AGENDA_TOPIC_SLUGS = Object.freeze(Object.keys(ISSUE_TRENDS));

