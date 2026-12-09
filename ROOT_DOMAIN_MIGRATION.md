# Root-domain migration runbook

Canonical public origin: `https://wethepeople.place`

Legacy origin: `https://app.wethepeople.place`

## Frozen production baseline

- Commit: `ac0dcf2f0265129b79d834ad8343caf3549900e8`
- Backup branch: `backup/pre-root-domain-migration-2026-12-09`
- Encrypted database backup workflow: run `48219977191`
- Database artifact: `wtp-render-migration-48219977191`
- Root landing archive: `migration-backups/root-homepage-pre-migration-2026-12-09.zip`

## Intended URL map

| Old URL | Canonical destination |
| --- | --- |
| `https://wethepeople.place/` (landing) | `https://wethepeople.place/about` |
| `https://app.wethepeople.place/` | `https://wethepeople.place/` |
| `https://app.wethepeople.place/<path>?<query>` | `https://wethepeople.place/<path>?<query>` |
| `https://wethepeople.place/videos` | `https://wethepeople.place/` |
| `https://wethepeople.place/videos/<id>` | `https://wethepeople.place/watch/<id>` |

## Pre-cutover checks

1. CI, frontend tests, backend tests, and security audit pass on the migration PR.
2. Root feed, About page, authentication, password reset, post creation, saved items, representative lookup, and share URLs pass in preview or local production build.
3. Production API allows both the root and legacy origins during the transition.
4. Production public-origin variables point to the root domain at cutover:
   - `WTP_PUBLIC_APP_URL=https://wethepeople.place`
   - `WTP_PUBLIC_ORIGIN=https://wethepeople.place`
   - `WTP_PUBLIC_WEB_ORIGIN=https://wethepeople.place`
5. GitHub Pages custom-domain ownership is ready to move from the landing site to the application site.

## Cutover order

1. Merge the migration PR and confirm the Pages build succeeds.
2. Move the current landing site's GitHub Pages custom domain away from `wethepeople.place`.
3. Set the application Pages custom domain to `wethepeople.place` and require HTTPS.
4. Confirm the root feed and `/about` work over HTTPS.
5. Replace the `app` CNAME with a permanent 301 redirect to `https://wethepeople.place/`. The trailing slash is required so Namecheap preserves the path and query string.
6. Verify representative deep links, login, signup, password reset, posts, saved items, images, and social previews.
7. Submit `https://wethepeople.place/sitemap.xml` to the Search Console domain property.
8. Activate GA4 only on the canonical root origin.

## Rollback

1. Restore `app.wethepeople.place` CNAME to `wethepeople-place.github.io`.
2. Restore the previous GitHub Pages custom-domain assignment.
3. Reset deployment to `backup/pre-root-domain-migration-2026-12-09` if application code rollback is required.
4. Restore the encrypted database artifact only if a separate data incident occurred; the domain migration itself does not modify production data.

Do not delete the backup branch or encrypted artifact during the migration validation window.

