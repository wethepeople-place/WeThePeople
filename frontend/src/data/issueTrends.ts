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
  'census-net-international-migration-2021-2025',
  'Net international migration to the United States',
  'people',
  'U.S. Census Bureau, Population Estimates Program',
  'https://www2.census.gov/programs-surveys/popest/datasets/2020-2025/state/totals/NST-EST2025-ALLDATA.csv',
  [[2021, 376026], [2022, 1672112], [2023, 2264137], [2024, 2734468], [2025, 1262202]],
);

const immigrationFunding = annualSeries(
  'dhs-cbp-ice-budget-authority-2021-2025',
  'CBP + ICE federal funding',
  'USD billions',
  'U.S. Department of Homeland Security, FY 2021-2025 Future Years Homeland Security Program',
  'https://www.dhs.gov/sites/default/files/publications/ocfo_-_fy_2021-2025_fyhsp_-_executive_summary.pdf',
  [[2021, 28.63], [2022, 29.64], [2023, 30.44], [2024, 31.29], [2025, 32.11]],
);

const gdpGrowth = annualSeries(
  'bea-real-gdp-growth', 'Real gross domestic product growth', 'percent',
  'U.S. Bureau of Economic Analysis via FRED', 'https://fred.stlouisfed.org/series/A191RL1A225NBEA',
  [[2021, 6.3], [2022, 2.4], [2023, 2.9], [2024, 3.0], [2025, 2.3]],
);
const gdp = annualSeries(
  'bea-gross-domestic-product', 'Gross domestic product', 'USD billions',
  'U.S. Bureau of Economic Analysis via FRED', 'https://fred.stlouisfed.org/series/GDPA',
  [[2021, 23745.848], [2022, 26059.709], [2023, 27825.886], [2024, 29380.991], [2025, 30861.292]],
);

const uninsuredRate = annualSeries(
  'census-uninsured-rate', 'People without health insurance', 'percent',
  'U.S. Census Bureau, Current Population Survey', 'https://www.census.gov/library/publications/2026/demo/p60-291.html',
  [[2021, 8.3], [2022, 7.9], [2023, 8.0], [2024, 8.0], [2025, 7.9]],
);
const healthSpending = annualSeries(
  'bea-health-care-spending', 'Personal health-care spending', 'USD billions',
  'U.S. Bureau of Economic Analysis via FRED', 'https://fred.stlouisfed.org/series/DHLCRC1A027NBEA',
  [[2021, 2642.027], [2022, 2818.254], [2023, 3063.935], [2024, 3327.162], [2025, 3569.081]],
);

const cpi = annualSeries(
  'bls-consumer-price-index', 'Consumer Price Index', 'index 1982-84=100',
  'U.S. Bureau of Labor Statistics via FRED', 'https://fred.stlouisfed.org/series/CPIAUCSL',
  [[2021, 280.845], [2022, 298.832], [2023, 308.741], [2024, 317.604], [2025, 326.031]],
);
const consumerSpending = annualSeries(
  'bea-personal-consumption-expenditures', 'Personal consumption expenditures', 'USD billions',
  'U.S. Bureau of Economic Analysis via FRED', 'https://fred.stlouisfed.org/series/PCECA',
  [[2021, 16114.831], [2022, 17670.764], [2023, 18772.629], [2024, 19822.499], [2025, 20870.150]],
);
const medianIncome = annualSeries(
  'census-real-median-personal-income', 'Real median personal income', '2025 USD',
  'U.S. Census Bureau via FRED', 'https://fred.stlouisfed.org/series/MEPAINUSA672N',
  [[2021, 44140], [2022, 44220], [2023, 44380], [2024, 46140], [2025, 46960]],
);

const rentCpi = annualSeries(
  'bls-rent-primary-residence-cpi', 'Rent of primary residence price index', 'index 1982-84=100',
  'U.S. Bureau of Labor Statistics via FRED', 'https://fred.stlouisfed.org/series/CUUR0000SEHA',
  [[2021, 349.136], [2022, 370.199], [2023, 399.643], [2024, 420.060], [2025, 434.889]],
);
const homePrice = annualSeries(
  'census-median-new-home-price', 'Median sales price of new houses', 'USD',
  'U.S. Census Bureau and U.S. Department of Housing and Urban Development via FRED', 'https://fred.stlouisfed.org/series/MSPUS',
  [[2021, 414000], [2022, 442600], [2023, 423200], [2024, 419300], [2025, 412300]],
);

const tuitionCpi = annualSeries(
  'bls-college-tuition-fees-cpi', 'College tuition and fees price index', 'index Dec. 1997=100',
  'U.S. Bureau of Labor Statistics via FRED', 'https://fred.stlouisfed.org/series/CUSR0000SEEB01',
  [[2021, 798.837], [2022, 824.931], [2023, 846.897], [2024, 879.172], [2025, 904.622]],
);
const studentLoans = annualSeries(
  'federal-reserve-student-loans', 'Student loans owned and securitized', 'USD millions',
  'Board of Governors of the Federal Reserve System via FRED', 'https://fred.stlouisfed.org/series/SLOAS',
  [[2020, 1693860.24], [2021, 1733415.18], [2022, 1764067.41], [2023, 1729139.13], [2024, 1777101.97]],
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
const socialBenefits = annualSeries(
  'bea-government-social-benefits', 'Government social benefit payments', 'USD billions',
  'U.S. Bureau of Economic Analysis via FRED', 'https://fred.stlouisfed.org/series/A063RC1A027NBEA',
  [[2021, 3691.936], [2022, 3023.153], [2023, 3108.175], [2024, 3354.891], [2025, 3624.087]],
);

const federalReceiptsShare = annualSeries(
  'bea-federal-receipts-share-gdp', 'Federal receipts as a share of GDP', 'percent of GDP',
  'U.S. Office of Management and Budget via FRED', 'https://fred.stlouisfed.org/series/FYFRGDA188S',
  [[2021, 17.03868], [2022, 18.78808], [2023, 15.95379], [2024, 16.74122], [2025, 16.96175]],
);
const federalReceipts = annualSeries(
  'bea-federal-current-receipts', 'Federal current receipts', 'USD billions, Q4 annual rate',
  'U.S. Bureau of Economic Analysis via FRED', 'https://fred.stlouisfed.org/series/FGRECPT',
  [[2021, 4682.797], [2022, 5119.376], [2023, 4934.482], [2024, 5324.423], [2025, 5917.818]],
);

const energyCo2 = annualSeries(
  'eia-energy-related-co2', 'U.S. energy-related carbon dioxide emissions', 'million metric tons',
  'U.S. Energy Information Administration', 'https://www.eia.gov/environment/emissions/carbon/',
  [[2021, 4906], [2022, 4945], [2023, 4799], [2024, 4789], [2025, 4904]],
);
const epaBudget = annualSeries(
  'epa-enacted-budget', 'EPA enacted budget', 'USD billions',
  'U.S. Environmental Protection Agency', 'https://www.epa.gov/planandbudget/budget',
  [[2021, 9.237153], [2022, 9.559485], [2023, 10.135433], [2024, 9.158894], [2025, 9.135171]],
);

const violentCrime = annualSeries(
  'fbi-violent-crime-rate', 'Violent crime rate', 'offenses per 100,000 people',
  'Federal Bureau of Investigation, Crime Data Explorer', 'https://cde.ucr.cjis.gov/LATEST/resources/reports/UCR%20Summary%20of%20Reported%20Crimes%20in%20the%20Nation%202024.pdf',
  [[2020, 392.3], [2021, 370.4], [2022, 389.6], [2023, 379.5], [2024, 359.1]],
);
const publicSafetySpending = annualSeries(
  'bea-public-order-safety-spending', 'Government public-order and safety spending', 'USD billions',
  'U.S. Bureau of Economic Analysis via FRED', 'https://fred.stlouisfed.org/series/G160081A027NBEA',
  [[2021, 444.272], [2022, 468.012], [2023, 495.263], [2024, 527.303], [2025, 547.666]],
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
const foodSpending = annualSeries(
  'bea-food-at-home-spending', 'Food purchased for off-premises consumption', 'USD billions',
  'U.S. Bureau of Economic Analysis via FRED', 'https://fred.stlouisfed.org/series/DFXARC1A027NBEA',
  [[2021, 1291.472], [2022, 1394.170], [2023, 1438.280], [2024, 1478.810], [2025, 1524.002]],
);

const debtShare = annualSeries(
  'treasury-federal-debt-share-gdp', 'Federal debt as a share of GDP', 'percent of GDP',
  'U.S. Department of the Treasury and U.S. Bureau of Economic Analysis via FRED', 'https://fred.stlouisfed.org/series/GFDEGDQ188S',
  [[2021, 119.31269], [2022, 117.35098], [2023, 119.45309], [2024, 121.01285], [2025, 122.41233]],
);
const totalDebt = annualSeries(
  'treasury-total-public-debt', 'Total public debt outstanding', 'USD trillions',
  'U.S. Department of the Treasury via FRED', 'https://fred.stlouisfed.org/series/GFDEBTN',
  [[2021, 29.617215], [2022, 31.419689], [2023, 34.001494], [2024, 36.218605], [2025, 38.514009]],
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
const socialSecurityBenefits = annualSeries(
  'ssa-oasi-benefits-paid', 'Old-Age and Survivors Insurance benefits paid', 'USD millions',
  'Social Security Administration, Annual Statistical Supplement', 'https://www.ssa.gov/policy/docs/statcomps/supplement/2025/4a.html',
  [[2020, 952388], [2021, 993167], [2022, 1088170], [2023, 1227389], [2024, 1316424]],
);

const tradeDeficit = annualSeries(
  'census-bea-trade-deficit', 'Goods and services trade deficit', 'USD billions, December',
  'U.S. Census Bureau and U.S. Bureau of Economic Analysis via FRED', 'https://fred.stlouisfed.org/series/BOPGSTB',
  [[2021, 77.887], [2022, 68.374], [2023, 61.283], [2024, 96.849], [2025, 76.078]],
);
const goodsExports = annualSeries(
  'census-bea-goods-exports', 'Goods exports', 'USD billions, December',
  'U.S. Census Bureau and U.S. Bureau of Economic Analysis via FRED', 'https://fred.stlouisfed.org/series/BOPGEXP',
  [[2021, 161.348], [2022, 169.429], [2023, 172.195], [2024, 170.109], [2025, 180.880]],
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
};

/** The mint money trend paired with each public outcome. */
export const ISSUE_MONEY_TRENDS: Record<string, EvidenceSeries> = {
  immigration: immigrationFunding,
  economy: gdp,
  'health-care-reform': healthSpending,
  'cost-of-living': consumerSpending,
  inflation: medianIncome,
  'housing-rent': homePrice,
  'education-student-debt': studentLoans,
  'jobs-unemployment': hourlyEarnings,
  'poverty-hunger-homelessness': socialBenefits,
  taxes: federalReceipts,
  'climate-environment': epaBudget,
  'crime-violence': publicSafetySpending,
  'health-care-costs': healthSpending,
  'food-costs-security': foodSpending,
  'federal-budget-debt': totalDebt,
  'welfare-entitlements': socialBenefits,
  wages: medianIncome,
  'government-corruption': publicSafetySpending,
  'social-security': socialSecurityBenefits,
  'trade-tariffs': goodsExports,
};

export const AGENDA_TOPIC_SLUGS = Object.freeze(Object.keys(ISSUE_TRENDS));

