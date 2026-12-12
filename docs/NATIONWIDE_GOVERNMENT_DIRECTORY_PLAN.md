# Nationwide Government Directory

## Outcome

The ACT experience will resolve a full U.S. street address to the user's current
state and local government without depending on ZIP-only guesses.  Federal
records remain on the existing Congress.gov/House/Census pipeline.  A single
Cicero `official` lookup supplies the hard-to-maintain state and local layer.

## Data pipeline

1. Accept structured street, city, state, and ZIP input over `POST /lookup/address`.
2. Normalize the address in memory and create an HMAC-SHA256 digest.
3. Check the persistent digest cache before any paid request.
4. Enforce a persistent daily credit limit and record the attempted paid lookup.
5. Request Cicero's `official` resource once and discard federal results.
6. Normalize state executives, state legislators, county/city executives,
   councils, and any returned school officials into one stable response.
7. Cross-reference free Google Civic division identifiers when configured.
8. Store only the normalized public result and address digest for 30 days.
   Never store or log the raw residential address.

## Source ownership

| Layer | Source | Cost |
| --- | --- | --- |
| U.S. House and Senate | Existing House, Census and Congress.gov pipeline | Existing/free |
| Political divisions | Google Civic `divisionsByAddress` | Free quota |
| State executive and legislature | Cicero initially; official/Open States adapters later | One shared paid call |
| County and municipal officials | Cicero | Same paid call |
| School district boundaries | Census/Google/Cicero coverage | Free or same lookup |
| School-board officials and special districts | Coverage-dependent; add official local adapters where absent | Incremental |
| Active election logistics | Existing Google Civic election pipeline | Free quota |

## Cost controls

- Provider integration is disabled by default.
- One cache miss consumes at most one Cicero credit.
- Default hard ceiling: 25 provider calls per UTC day.
- Successful results are cached for 30 days.
- The cache key is an HMAC digest, not a reversible address.
- A paid-call audit records only provider, digest, status, count, and time.
- Admin-only status endpoint: `GET /lookup/address/status`.

## Configuration

```text
WTP_CICERO_LOOKUP_ENABLED=0
CICERO_API_KEY=
CICERO_API_KEY_FILE=
WTP_CICERO_DAILY_CREDIT_LIMIT=25
WTP_CIVIC_ADDRESS_CACHE_DAYS=30
WTP_CIVIC_ADDRESS_CACHE_SECRET=
WTP_CIVIC_ADDRESS_CACHE_SECRET_FILE=
```

Production should use the file-backed secret variables.  Enable the provider
only after credits and the API key are present.

## Rollout

1. Deploy schema and disabled provider adapter.
2. Add the Cicero key and purchase the 1,000-record pilot.
3. Test a small address matrix: unincorporated county, incorporated city,
   township, independent city, consolidated city/county, and split districts.
4. Enable for a controlled cohort with the 25-credit daily ceiling.
5. Compare results against official government pages and record coverage gaps.
6. Expose state/local cards on ACT after the validation matrix passes.
7. Add state or local official adapters only where vendor coverage is missing.
