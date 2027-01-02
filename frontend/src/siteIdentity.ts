import identities from '../site-identities.json';

export function getSiteIdentity() {
  return import.meta.env.VITE_SITE_IDENTITY === 'politicsgram'
    ? identities.politicsgram
    : identities.wethepeople;
}
