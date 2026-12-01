# WeThePeople project memory — market fundamentals

## December 1, 2026 production verification

[PR #190](https://github.com/wethepeople-place/WeThePeople/pull/190) merged as `6ddf52d` after reconciling the CI list with the Civic Guide and FEC tests. All 195 focused backend tests passed locally. PR CI passed backend, frontend, and mobile checks. Both dependency audits completed and reported the same counts as the previous main revision (11 Python and 36 frontend findings).

The first deploy stopped before replacing the backend because Docker required PID in the process listing. [PR #217](https://github.com/wethepeople-place/WeThePeople/pull/217) corrected the check. The FEC Actions queue was empty before the merge. The deploy also checked for a production importer before stopping the container. [Deployment and initial backfill](https://github.com/wethepeople-place/WeThePeople/actions/runs/46606703835) passed at `e54cacb`. The job attempted 677 targets, wrote 654 snapshots and returned no data for 23. Of those snapshots, 601 had at least one of market cap, trailing P/E or profit margin.

Live Finance verification exposed a dividend yield unit error. [PR #219](https://github.com/wethepeople-place/WeThePeople/pull/219) normalized Yahoo percentages at ingestion, repaired importer-owned rows once, corrected Finance source labels and mapped BRK.B to Yahoo's BRK-B. The 22 focused stock and smoke tests and all PR checks passed. The FEC queue was clear before the merge. [Final backend deploy](https://github.com/wethepeople-place/WeThePeople/actions/runs/46608811201/job/142508415012) reported `86a9eda755c0905af049de65b501b123e68f15f2`. [Guarded resume and production checks](https://github.com/wethepeople-place/WeThePeople/actions/runs/46608811201/job/142509074481) passed. It skipped 601 already-covered targets, wrote 53 snapshots and returned no data for 23. Berkshire gained coverage.

## Production coverage

Each eligible record is an active sector entity with a nonblank ticker. A covered record has a same-day snapshot matching its sector, entity ID and ticker, with at least one non-null displayed fundamental. An entity tracked in two sectors counts once in each sector.

| Sector | Covered | Eligible | Tickers missing all three fundamentals |
|---|---:|---:|---|
| Agriculture | 40 | 47 | AVV, CNHI, CVGW, FDP, K, SAFM, THS |
| Chemicals | 64 | 81 | AQUA, AVV, CCMP, CYT, FOE, FPCPF, GRA, KMRAF, KRA, OMN, RELIANCE, RNF, SOLVY, TNPSF, TSE, UNVR, UPL |
| Defense | 37 | 40 | SPR, TGI, VSTO |
| Education | 14 | 18 | ATGE, INST, PWSC, TWOU |
| Energy | 78 | 89 | AGR, CHK, CHX, CIVI, CTRA, HES, MAXN, MRO, NOVA, PXD, SWN |
| Finance | 107 | 119 | BK, CMA, COOP, DFS, FI, FLT, IBTX, NVEI, NYCB, PPBI, SNV, SQ |
| Health | 86 | 91 | AMED, CTLT, EXAS, HOLX, WBA |
| Technology | 96 | 99 | CFLT, HCP, PSTG |
| Telecom | 16 | 22 | ATUS, CNSL, DISH, FYBR, USM, WIN |
| Transportation | 64 | 71 | BMWYY, ERJ, HA, HYMTF, SAVE, SNCY, SPR |
| **Total** | **602** | **677** | **75 sector records** |

Of the remaining 75, the job returned no snapshot for 23 and wrote 52 without a displayed fundamental. The logs and coverage tables distinguish these from missing individual fields on covered records. The tracked universe includes obsolete symbols. CNH Industrial changed from CNHI to CNH in May 2024. Boeing acquired Spirit AeroSystems (SPR) in December 2025. Other gaps need issuer-specific review. Substituting an acquirer's fundamentals would misidentify the entity. [CNH notice](https://investors.cnh.com/news/news-details/2024/CNH-is-changing-its-NYSE-ticker-symbol-to-CNH-on-May-20-05-01-2024/default.aspx) · [Boeing notice](https://investors.boeing.com/investors/news/press-release-details/2025/Boeing-Completes-Acquisition-of-Spirit-AeroSystems/default.aspx)

## Live evidence

- [Defense Compare](https://app.wethepeople.place/defense/compare) showed AVAV at $5.10B, unavailable trailing P/E and −10.1% profit margin. AMTM showed $5.86B, 17.3 trailing P/E and 2.4% profit margin. The December 1 stock records and comparison API agreed on all three metrics before rounding. [AVAV snapshot](https://api.wethepeople.place/defense/companies/aerovironment/stock) · [AMTM snapshot](https://api.wethepeople.place/defense/companies/amentum/stock)
- [Finance Compare](https://app.wethepeople.place/finance/compare) showed Affirm at $21.36B and Aflac at $62.46B. A fresh Berkshire/Aflac comparison showed $1.22T and $62.46B, respectively. Aflac's corrected stored yield of 0.0203 displayed as 2.0%. [Aflac snapshot](https://api.wethepeople.place/finance/institutions/aflac/stock)
- Agriculture comparison values also matched December 1 stock records. AGCO market cap was $7,488,060,416 and ADM was $31,886,585,856. [Agriculture comparison API](https://api.wethepeople.place/agriculture/compare?ids=agco,adm)
- On the final deployed version the Guide reported AVAV market cap of $5,095,283,712, trailing P/E unavailable and snapshot date December 1, 2026. It cited the AeroVironment profile. All three matched the stored record.
- The live Civic Guide answered the JPMorgan Chase question with $855,929,520,128 market cap and 13.519714 trailing P/E, the December 1 snapshot date and a link to the company profile. Both values matched the underlying record exactly. Earlier, while Amentum's snapshot was missing during the import, the Guide cited its profile and reported the value unavailable. [JPMorgan profile](https://app.wethepeople.place/finance/jpmorgan) · [Underlying snapshot](https://api.wethepeople.place/finance/institutions/jpmorgan/stock)

[Sync stock fundamentals](https://github.com/wethepeople-place/WeThePeople/blob/main/.github/workflows/sync-stock-fundamentals.yml) is configured for 23:37 UTC Monday through Friday (06:37 Bangkok Tuesday through Saturday). It also runs after successful backend deployments containing importer changes and supports manual dispatch. Workflow concurrency and a shared-volume lock serialize production writes. Same-day covered rows are skipped.
