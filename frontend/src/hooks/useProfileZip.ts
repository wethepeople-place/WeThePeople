import { useEffect, useState } from 'react';

const PROFILE_ZIP_KEY = 'wtp_profile_zip';
const PROFILE_ZIP_EVENT = 'wtp:profile-zip-changed';

export function normalizeProfileZip(value: unknown): string {
  if (typeof value !== 'string') return '';
  const digits = value.replace(/\D/g, '').slice(0, 5);
  return digits.length === 5 ? digits : '';
}

export function readProfileZip(): string {
  if (typeof window === 'undefined') return '';
  return normalizeProfileZip(window.localStorage.getItem(PROFILE_ZIP_KEY));
}

export function setStoredProfileZip(value: unknown): void {
  if (typeof window === 'undefined') return;
  const zip = normalizeProfileZip(value);
  if (zip) window.localStorage.setItem(PROFILE_ZIP_KEY, zip);
  else window.localStorage.removeItem(PROFILE_ZIP_KEY);
  window.dispatchEvent(new CustomEvent(PROFILE_ZIP_EVENT, { detail: zip }));
}

/** Return the authenticated user's saved ZIP wherever a ZIP input appears. */
export function useProfileZip(): string {
  const [zip, setZip] = useState(readProfileZip);

  useEffect(() => {
    const sync = (event?: Event) => {
      const detail = event instanceof CustomEvent ? normalizeProfileZip(event.detail) : '';
      setZip(detail || readProfileZip());
    };
    window.addEventListener(PROFILE_ZIP_EVENT, sync);
    window.addEventListener('storage', sync);
    return () => {
      window.removeEventListener(PROFILE_ZIP_EVENT, sync);
      window.removeEventListener('storage', sync);
    };
  }, []);

  return zip;
}
