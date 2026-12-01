import { ChevronDown } from 'lucide-react';
import { useNavigate } from 'react-router-dom';

export type FeedTopic = { slug: string; title: string };

type Props = { currentTopic: FeedTopic; topics: FeedTopic[] };

export default function FeedTopicPicker({ currentTopic, topics }: Props) {
  const navigate = useNavigate();
  const choices = topics.filter((topic) => topic.slug !== currentTopic.slug);
  const displayValue = `current:${currentTopic.slug}`;

  return <label className="relative inline-flex max-w-full items-center">
    <span className="sr-only">Choose feed topic</span>
    <select
      aria-label={`Choose feed topic from ${currentTopic.title}`}
      value={displayValue}
      onChange={(event) => {
        const slug = event.target.value;
        if (slug === displayValue) return;
        navigate(slug ? `/videos?issue=${encodeURIComponent(slug)}` : '/videos');
      }}
      className="min-h-9 max-w-[260px] appearance-none rounded-md border border-transparent bg-transparent py-1 pl-0 pr-7 text-[11px] font-bold uppercase tracking-[0.08em] text-[#F5B800] outline-none hover:text-[#FFCA28] focus:border-[#475569] focus:bg-[#080E1A] focus:pl-2 focus-visible:ring-2 focus-visible:ring-[#38BDF8]"
    >
      <option value={displayValue} disabled>{currentTopic.title}</option>
      <option value={currentTopic.slug}>Watch only {currentTopic.title}</option>
      <option value="">All topics</option>
      {choices.length > 0 && <option value={`separator:${currentTopic.slug}`} disabled>Other topics</option>}
      {choices.map((topic) => <option key={topic.slug} value={topic.slug}>{topic.title}</option>)}
    </select>
    <ChevronDown className="pointer-events-none absolute right-1 h-3.5 w-3.5 text-[#F5B800]" aria-hidden="true" />
  </label>;
}
