import { Link } from 'react-router-dom';
import { ChevronRight } from 'lucide-react';

interface BreadcrumbItem {
  label: string;
  to?: string;
}

interface BreadcrumbsProps {
  items: BreadcrumbItem[];
}

export default function Breadcrumbs({ items }: BreadcrumbsProps) {
  return (
    <nav aria-label="Breadcrumb" className="mb-4 min-w-0 overflow-hidden">
      <ol className="flex min-w-0 items-center gap-1.5 text-sm text-zinc-500">
        {items.map((item, i) => (
          <li key={i} className={`flex min-w-0 items-center gap-1.5 ${i === items.length - 1 ? 'flex-1' : 'shrink-0'}`}>
            {i > 0 && <ChevronRight size={12} className="text-zinc-700" />}
            {item.to ? (
              <Link
                to={item.to}
                className="hover:text-white transition-colors"
              >
                {item.label}
              </Link>
            ) : (
              <span className="block min-w-0 truncate text-zinc-400" aria-current="page">{item.label}</span>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}
