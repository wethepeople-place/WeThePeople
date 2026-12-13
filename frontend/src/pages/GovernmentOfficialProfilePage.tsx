import React, { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, ExternalLink, Mail, MapPin, Phone, Users } from 'lucide-react';
import { getApiBaseUrl } from '../api/client';

interface GovernmentOfficialProfile {
  id: string;
  display_name: string;
  title: string;
  party?: string | null;
  government_level?: string | null;
  district?: {
    type?: string | null;
    label?: string | null;
    city?: string | null;
    state?: string | null;
  };
  contacts?: {
    phone?: string | null;
    email?: string | null;
    contact_url?: string | null;
    office_url?: string | null;
  };
  photo_url?: string | null;
  source?: {
    name?: string | null;
    url?: string | null;
    last_updated?: string | null;
  };
  database_record?: {
    provider?: string | null;
    fetched_at?: string | null;
    expires_at?: string | null;
  };
}

function initials(name: string) {
  return name.split(/\s+/).filter(Boolean).map((part) => part[0]).slice(0, 2).join('').toUpperCase();
}

export default function GovernmentOfficialProfilePage() {
  const { officialId = '' } = useParams();
  const [profile, setProfile] = useState<GovernmentOfficialProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setNotFound(false);

    fetch(`${getApiBaseUrl()}/lookup/official/${encodeURIComponent(officialId)}`, {
      cache: 'no-store',
      signal: controller.signal,
    })
      .then(async (response) => {
        if (response.status === 404) {
          setNotFound(true);
          return null;
        }
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((data) => {
        if (data) setProfile(data);
      })
      .catch((error) => {
        if (error?.name !== 'AbortError') setNotFound(true);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });

    return () => controller.abort();
  }, [officialId]);

  if (loading) {
    return <main className="mx-auto min-h-[60vh] max-w-4xl px-4 py-10 text-slate-300">Loading profile…</main>;
  }

  if (notFound || !profile) {
    return <main className="mx-auto min-h-[60vh] max-w-4xl px-4 py-10">
      <div className="rounded-2xl border border-slate-700 bg-slate-900 p-6">
        <h1 className="text-2xl font-black text-white">Profile not available</h1>
        <p className="mt-2 text-slate-300">Run the address lookup again to refresh this government official’s database record.</p>
        <Link to="/politics/find-rep" className="mt-5 inline-flex min-h-11 items-center gap-2 rounded-lg bg-amber-400 px-4 font-black text-slate-950">
          <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Find my representatives
        </Link>
      </div>
    </main>;
  }

  const phone = profile.contacts?.phone || '';
  const email = profile.contacts?.email || '';
  const officeUrl = profile.contacts?.contact_url || profile.contacts?.office_url || '';
  const district = [profile.district?.label, profile.district?.city, profile.district?.state].filter(Boolean).join(' · ');

  return <main className="mx-auto min-h-[70vh] max-w-4xl px-4 py-8 sm:py-12">
    <Link to="/politics/find-rep" className="mb-5 inline-flex items-center gap-2 text-sm font-bold text-slate-300 hover:text-white">
      <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to Find Rep
    </Link>

    <article className="overflow-hidden rounded-2xl border border-slate-700 bg-slate-900">
      <div className="border-b border-slate-700 bg-slate-950/60 p-5 sm:p-7">
        <p className="text-xs font-black uppercase tracking-[0.16em] text-amber-300">WeThePeople profile</p>
        <div className="mt-4 flex items-center gap-4">
          <div className="relative grid h-24 w-24 shrink-0 place-items-center overflow-hidden rounded-2xl border border-slate-600 bg-slate-800 text-2xl font-black text-slate-200">
            {initials(profile.display_name)}
            {profile.photo_url && <img src={profile.photo_url} alt="" className="absolute inset-0 h-full w-full object-cover object-top" onError={(event) => { event.currentTarget.style.display = 'none'; }} />}
          </div>
          <div className="min-w-0">
            <h1 className="text-2xl font-black text-white sm:text-3xl">{profile.display_name}</h1>
            <p className="mt-1 text-lg font-extrabold text-amber-300">{profile.title}</p>
            <p className="mt-2 text-sm text-slate-300">{[profile.party, district].filter(Boolean).join(' · ') || 'Government official'}</p>
          </div>
        </div>
      </div>

      <div className="grid gap-6 p-5 sm:p-7 md:grid-cols-[1fr_auto]">
        <section>
          <h2 className="flex items-center gap-2 text-lg font-black text-white"><Users className="h-5 w-5 text-amber-300" aria-hidden="true" /> Public office</h2>
          <dl className="mt-4 grid gap-4 text-sm sm:grid-cols-2">
            <div className="rounded-xl border border-slate-700 bg-slate-950/40 p-4">
              <dt className="font-bold uppercase tracking-wide text-slate-500">Office</dt>
              <dd className="mt-1 font-bold text-slate-100">{profile.title}</dd>
            </div>
            <div className="rounded-xl border border-slate-700 bg-slate-950/40 p-4">
              <dt className="font-bold uppercase tracking-wide text-slate-500">Jurisdiction</dt>
              <dd className="mt-1 font-bold text-slate-100">{district || profile.government_level || 'Not listed'}</dd>
            </div>
          </dl>
          <p className="mt-5 flex items-start gap-2 text-xs leading-5 text-slate-400">
            <MapPin className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            This internal profile is stored from the government directory result. Contact details may change; use the official office link when available.
          </p>
        </section>

        <aside className="flex min-w-52 flex-col gap-2">
          {phone && <a href={`tel:${phone.replace(/[^+\d]/g, '')}`} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-emerald-500 px-4 font-black text-slate-950"><Phone className="h-4 w-4" aria-hidden="true" /> Call office</a>}
          {email && <a href={`mailto:${email}`} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-slate-600 bg-slate-800 px-4 font-bold text-white"><Mail className="h-4 w-4" aria-hidden="true" /> Email</a>}
          {officeUrl && <a href={officeUrl} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-slate-600 bg-slate-800 px-4 font-bold text-white"><ExternalLink className="h-4 w-4" aria-hidden="true" /> Official website</a>}
        </aside>
      </div>
    </article>
  </main>;
}
