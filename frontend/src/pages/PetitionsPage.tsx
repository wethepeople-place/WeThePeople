import CommunityPetitions from '../components/CommunityPetitions';

export default function PetitionsPage() {
  return <main className="modern-theme-page min-h-screen bg-[#070B14] px-4 pb-32 pt-7 text-[#F8FAFC] sm:px-8 sm:pt-10">
    <div className="mx-auto max-w-[1120px]">
      <CommunityPetitions standalone />

      <p className="mt-10 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-sm leading-6 text-[var(--color-text-2)]">Signatures here record community support. They are not official ballot, recall, referendum, or candidate filing signatures.</p>
    </div>
  </main>;
}

