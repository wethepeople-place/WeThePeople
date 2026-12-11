# Research Agent prompt: promise batch 03

Continue the WeThePeople promise-research project with the next 20 eligible active members in roster order after Lloyd Smucker (roster position 310). Start at position 311. Skip anyone already researched in the original 10-person test or batches 01 and 02; document every skip and replacement. Use the roster and public office status current as of December 11, 2026.

Your task is research and evidence collection only. Do not publish records, assign kept/broken verdicts, or infer progress.

## Required standards

1. Verify each person's identity before research: canonical name, Bioguide ID, chamber, state or territory, party, current active-office status, and canonical WeThePeople `person_id` when available. A person who is no longer active must not be included as an active candidate.
2. Check WeThePeople for existing promises before producing new records. Retry transient 5xx responses with bounded backoff. If the duplicate check never succeeds, mark the candidate `held_duplicate_check` and do not label their records publish-ready.
3. Use primary evidence as the final source: official campaign sites, official House/Senate sites, official press releases or transcripts, official candidate questionnaires containing the candidate's own answers, and official social posts. A news article, Ballotpedia summary, advocacy page, or search-result snippet may help locate a source but is not sufficient final evidence.
4. Include only forward-looking, attributable commitments. Accept a specific promise, an explicit commitment to act, or a clear platform plank. Exclude accomplishments, biography, criticism of opponents, predictions, vague values, third-party claims, and generic issue descriptions without future action.
5. Every included record must carry one exact, contiguous verbatim quote from its cited source. Never join separated sentences or construct a composite quote. Confirm the quote independently against the live page, an official PDF, or a reliable archived capture.
6. Set `date_status=verified` only when the source itself supplies an exact publication date. A campaign cycle or Wayback capture may support `approximate`, but must never be represented as the publication date. Use `unverified` when neither is available.
7. A publish-ready record requires confidence of at least `0.82`, a successful independent quote check, a primary source, and no unresolved identity, attribution, date, duplication, or interpretation concern. Lower-confidence material belongs in the review or exclusion files, not the publishable parent/child arrays.
8. Prevent ballooning. Prefer 8-15 meaningful records per person and enforce a hard maximum of 25 total parent plus child records. Consolidate overlapping language into one promise. Use a broad parent only when its children are genuinely distinct, trackable commitments.
9. Children must be unique. Do not repeat the same quote or commitment in two children. Every child must have complete explicit fields rather than relying on implicit inheritance: `person_id`, `person_name`, `bioguide_id`, `source_type`, `campaign_cycle`, and the normal evidence fields.
10. Record references must consistently begin with the canonical `person_id`: `person_id_001`, `person_id_001_child_01`, and so on. Never switch to Bioguide-based prefixes.

## Canonical values

Use these source types only:

- `official_campaign`
- `official_office_issue`
- `official_press_release`
- `official_transcript`
- `official_questionnaire`
- `official_social`

Use the closest canonical category below. Do not invent a synonym:

- `agriculture`
- `civil_rights`
- `criminal_justice`
- `crypto`
- `defense`
- `democracy`
- `economic_justice`
- `economy`
- `education`
- `energy`
- `environment`
- `ethics`
- `foreign_policy`
- `guns`
- `healthcare`
- `housing`
- `immigration`
- `infrastructure`
- `labor`
- `lgbtq_rights`
- `reproductive_rights`
- `social_security`
- `tax_policy`
- `technology`
- `transportation`
- `tribal_sovereignty`
- `veterans`

Allowed commitment types are `campaign_promise`, `office_commitment`, and `policy_position`. Use `policy_position` only when the source still contains an explicit forward-looking action or priority; do not use it to rescue generic opinions.

## Required deliverable

Return one ZIP named `promise-research-batch-03.zip` containing:

1. `promise-research-batch-03.json` - exactly 20 candidate dossiers; publish-ready `parents` and `children`; separate `retrospective_excluded`, `human_review_items`, `candidate_notes`, `identity_discrepancies`, and `no_publishable_source` arrays.
2. `identity-check.json` - identity result and successful WeThePeople duplicate-check result for every candidate.
3. `final-verification-status.json` - exactly one entry for every parent and child record reference and no extra references. Allowed values: `verified`, `verified_pdf`, `verified_archive`, or a clearly named held status. Only values beginning with `verified` are publish-ready.
4. `per-candidate-totals.json` - parents, children, excluded, held, and total publish-ready records for each person; demonstrate the 25-record hard cap.
5. `quote-verification.json` - quote, source URL, verification method, and verification result for every publish-ready record.
6. `promise-research-batch-03-review.md` - concise summary of candidate selection, replacements, sources checked, exact-date coverage, duplicate checks, held records, and any judgment calls.

Before delivery, run a final machine check proving: unique record references; no orphan children; no duplicate child titles or quotes under one parent; no cross-candidate records; valid HTTPS source URLs; confidence between 0 and 1; all publish-ready confidence values at least 0.82; complete fields on parents and children; exact coverage by the verification map; and no more than 25 publish-ready records per person.

