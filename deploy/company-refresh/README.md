# InterServer company refresh

Use the shared SQLite writer on InterServer. The five timer units use UTC with up to five minutes of jitter. SEC checks the last 120 days of recent submissions and requires a matching CIK and ticker. It preserves previously stored filings. Review skipped issuers and EDGAR errors in the service journal. Never infer that a skipped issuer has zero disclosures.

The supplemental EDGAR pass checks a reviewed list of depositary programs, Solvay exempt offerings and TD Bank US Holding applications. It compares the directory name and SEC source identity, then verifies the primary document before insertion. Exchange removal notices require a matching issuer CIK and equity class in the XML even when a ticker has disappeared. The importer leaves company identifiers intact. Cached runs skip documents that have never been downloaded.

Install `wtp-company@fuel.service.d/maintenance.conf` under the matching directory in `/etc/systemd/system` and reload systemd. The fuel downloader returns status 75 on HTTP 503 before opening SQLite. Only this service retries that status after six hours. The regular daily timer remains in place.

Finance reads quarterly FDIC BankFind reports for verified operating banks, Federal Reserve releases and the public FRED CSV series. Monetary amounts are converted from thousands to dollars. The identifier changes are guarded by the previous certificate and the reporting bank name. Bank reports cover subsidiaries and do not represent consolidated parent accounts.

The weekly NHTSA bulk import starts at vehicle model year 2015. Campaigns and complaints are counted once by NHTSA identifier. The representative vehicle in a campaign does not list every affected trim. Complaint narratives and VINs are excluded. Ratings rotate through six model years, one year a day. Fuel uses the official vehicle ZIP and fails visibly on an upstream outage.

Install the five refresh_company_*.py modules under /usr/local/lib/politicsgram-company, owned by root, and copy the service and timer files to /etc/systemd/system. Ensure /srv/wethepeople/data/company-sync is writable by wtp. Verify the service template and timers with systemd-analyze verify, reload systemd, then enable each timer. Use journalctl -u wtp-company@sec.service and substitute finance, vehicles, ratings or fuel to check results. Stop and disable the matching timer to pause future imports.

The separate repair_company_ciks module is a one-time migration. Take a checked database backup before applying. Run via python -m jobs.repair_company_ciks DATABASE CACHE to validate and add --apply only after reviewing the identities. It will skip missing evidence and abort if an existing ID has changed. It does not remove or transfer historical filings or change full refresh timestamps.
