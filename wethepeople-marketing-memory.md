# WeThePeople marketing memory

Keep marketing material for WeThePeople here on the `wethepeople-marketing-memory` branch. Add dated entries for audience questions in their original wording, demo scripts, approved copy, and observations from real users or live tests. For product claims, record what someone can reproduce, the source, and any limitation. Mark proposed copy until approved.

## December 1, 2026 · Civic Guide live question bank

Tested on the public site from Find Your Rep. Questions 1–4 below ran in order in the same conversation. No message was sent to an elected official.

### 1. A demo that worked — company lobbying

> How much lobbying does WeThePeople show for Microsoft? Give me the number of filings, total dollars, and years covered.

The Guide answered with 195 filings and $35,534,000 in reported lobbying income for 2024–2026. It also gave each year's filing count and amount. All six annual figures matched the stored summary.

| Year | Filings | Reported lobbying income |
|---|---:|---:|
| 2024 | 70 | $12,814,000 |
| 2025 | 74 | $12,650,000 |
| 2026 | 51 | $10,070,000 |

Demo use: ask the question, show the year-by-year answer, then show the source. Attribute the totals to filings tracked by WeThePeople and date any figures used in public copy. The Guide cited the Microsoft profile and an example Senate filing. The profile destination had a separate rendering defect in the earlier click test. Recheck the live profile before recording a click-through demo. [Stored lobbying summary](https://api.wethepeople.place/tech/companies/microsoft/lobbying/summary) · [Technology profile fix](https://github.com/wethepeople-place/WeThePeople/pull/227)

### 2. Audience question — local action on immigration

> i live in reisterstown maryland, what can i do to impact immigration issue?

The Guide suggested contacting federal lawmakers, attending town halls, voting, and organizing locally. It cited senators Chris Van Hollen and Angela Alsobrooks and the House ZIP lookup. Its answer ended with “Below are concrete, practical steps you can take now.” No steps followed that sentence. It offered follow-up questions but no immigration bill or issue-specific action button.

Demo status: keep this exact question as a test of the core promise. A useful answer would give the resident a first step without assuming their position on immigration. The live immigration page already offers bill-specific “Contact your reps about this bill” buttons and a representative lookup that carries the issue forward. [Immigration bills](https://app.wethepeople.place/issues/immigration#legislation) · [Issue-specific representative lookup](https://app.wethepeople.place/politics/find-rep?issue=immigration)

### 3. Audience follow-up — act on a particular bill

> My ZIP is 21136. Show me one immigration bill I can act on, its current status, and a direct link to contact my representative about that bill.

The Guide displayed the literal placeholder `H.R. ___` and a placeholder for the status. Its sources included a member page, a ZIP lookup and example roll calls. The response supplied neither an identifiable bill nor the requested contact link. Hold this demo until the answer provides a real bill, a dated status, and a working contact action for that bill.

### 4. The Guide's own suggested follow-up

> Find an immigration bill currently in committee I can contact my representative about.

Clicking the suggested question returned “Failed to fetch.” One retry returned the daily-limit message while the counter still displayed one question remaining. This run produced no bill. Recheck both the suggested question and the counter before using this sequence in a demo.

### Earlier live question — Technology profile

> Find Microsoft (MSFT) in Technology. Cite its WeThePeople company profile and give me a button to open that same profile.

In the earlier live test, the Guide returned a citation and a profile button pointing to `/technology/microsoft`. The destination crashed when displaying the sector profile. The regression test in [PR #227](https://github.com/wethepeople-place/WeThePeople/pull/227) rendered the Microsoft Corporation heading after the profile button was clicked. The four-question run above tested answer quality.

### Owner's live demo experience

The owner's separate screenshot of the Reisterstown question showed the daily-limit message and zero questions remaining. That attempt produced no immigration answer. During the earlier live tests the allowance fell from four to the limit. The Guide counts requests per client IP over a rolling 24-hour window, so visitors testing from the same IP can share the allowance. Whether these two sessions shared an IP was unverified.

## December 2, 2026 · Live Guide allowance and Baltimore County crime question

PR #237 deployed a 100-question allowance per client IP per rolling 24 hours. The live API reported 91 remaining out of 100 on the test connection. After one answer the chat displayed 90 remaining. [Deployment](https://github.com/wethepeople-place/WeThePeople/actions/runs/46721889617)

> Where can I find official crime statistics for Baltimore County, Maryland, and what is the latest year you can verify?

The Guide named the county police, Maryland State Police and the FBI Crime Data Explorer. It provided no source links in the answer and claimed 2023 was the latest complete year on the county police website. The county has published a 2024 annual report. The test verified the quota fix. Hold the crime-data answer out of marketing demos until dated sources are checked. [Baltimore County Police 2024 annual report](https://www.baltimorecountymd.gov/files/departments/police/documents/2024annualreport.pdf)

### Reading a longer answer

> i live in 21136 - i want weedto be legalized. what can i do?

In the owner's screenshot, only the opening and part of the first step fit in the chat panel. Use this as a reading-view demo after release. Show a long answer opening at its first line, type a follow-up, then shrink the panel with the draft still in place. [Draft feature PR #239](https://github.com/wethepeople-place/WeThePeople/pull/239)
