import { useState, useRef, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { User, ChevronDown, LogOut, Star, Settings, ShieldCheck, Bookmark, Mail, ListVideo } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { getMessageSummary } from '../api/messages';

interface UserMenuProps {
  messageCount?: number;
  compact?: boolean;
}

const ROLE_COLORS: Record<string, string> = {
  free: 'text-zinc-400 bg-zinc-800',
  pro: 'text-blue-400 bg-blue-500/20',
  enterprise: 'text-amber-400 bg-amber-500/20',
  admin: 'text-red-400 bg-red-500/20',
};

export default function UserMenu({ messageCount: externalMessageCount, compact = false }: UserMenuProps) {
  const { user, isAuthenticated, logout, authedFetch } = useAuth();
  const [open, setOpen] = useState(false);
  const [internalMessageCount, setInternalMessageCount] = useState(0);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, []);

  useEffect(() => {
    if (externalMessageCount !== undefined) return;
    if (!isAuthenticated) { setInternalMessageCount(0); return; }
    let active = true;
    const load = () => getMessageSummary(authedFetch).then((summary) => {
      if (active) setInternalMessageCount(summary.total_count);
    }).catch(() => { /* The menu stays usable if messaging is temporarily unavailable. */ });
    void load();
    const timer = window.setInterval(load, 30_000);
    return () => { active = false; window.clearInterval(timer); };
  }, [authedFetch, externalMessageCount, isAuthenticated]);

  const messageCount = externalMessageCount ?? internalMessageCount;

  if (!isAuthenticated) {
    return (
      <Link
        to="/login"
        className="flex items-center gap-1.5 rounded-xl bg-zinc-900/85 backdrop-blur-md border border-white/15 px-3 py-2 text-sm text-zinc-300 hover:text-white hover:bg-zinc-900/95 hover:border-white/25 transition-colors shadow-lg shadow-black/30"
      >
        <User size={14} />
        Log in
      </Link>
    );
  }

  const roleClass = ROLE_COLORS[user?.role || 'free'] || ROLE_COLORS.free;
  const myFeedLabel = user?.username ? `@${user.username}` : user?.display_name || user?.email?.split('@')[0] || 'member';
  const myFeedPath = user?.id ? `/?author=${user.id}&name=${encodeURIComponent(myFeedLabel)}` : '/';

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setOpen(!open)}
        aria-label={compact ? 'Open account menu' : undefined}
        title={compact ? 'Account menu' : undefined}
        className={compact
          ? 'theme-nav-control flex h-9 w-9 items-center justify-center rounded-lg border text-[var(--color-text-2)] transition hover:text-[var(--color-text-1)]'
          : 'flex items-center gap-2 rounded-xl bg-zinc-900/85 backdrop-blur-md border border-white/15 px-3 py-2 text-sm text-zinc-300 hover:text-white hover:bg-zinc-900/95 hover:border-white/25 transition-colors shadow-lg shadow-black/30'}
      >
        <User size={14} />
        {compact ? <span className="sr-only">{user?.display_name || user?.email?.split('@')[0]} ({user?.role})</span> : <>
          <span className="max-w-[120px] truncate">{user?.display_name || user?.email?.split('@')[0]}</span>
          <span className={`text-[10px] px-1.5 py-0.5 rounded-full font-medium ${roleClass}`}>
            {user?.role}
          </span>
          <ChevronDown size={12} className={`transition-transform ${open ? 'rotate-180' : ''}`} />
        </>}
      </button>

      {open && (
        <div className={`absolute right-0 top-full mt-2 ${compact ? 'w-60' : 'w-48'} max-h-[min(70vh,520px)] overflow-y-auto rounded-xl border border-white/15 bg-zinc-900/95 backdrop-blur-md shadow-xl shadow-black/40 z-[80]`}>
          <Link to="/account" onClick={() => setOpen(false)} className="flex items-center gap-2 px-4 py-3 text-sm text-zinc-300 hover:bg-zinc-800 hover:text-white transition-colors">
            <Settings size={14} />
            Account
          </Link>
          <Link to={myFeedPath} onClick={() => setOpen(false)} className="flex items-center gap-2 px-4 py-3 text-sm text-zinc-300 hover:bg-zinc-800 hover:text-white transition-colors">
            <ListVideo size={14} />
            My feed
          </Link>
          <Link to="/messages" onClick={() => setOpen(false)} className="flex items-center gap-2 px-4 py-3 text-sm text-zinc-300 hover:bg-zinc-800 hover:text-white transition-colors">
            <Mail size={14} />
            <span className="flex-1">Messages</span>
            {messageCount > 0 && <span className="grid h-5 min-w-5 place-content-center rounded-full bg-amber-400 px-1 text-[11px] font-bold text-zinc-950">{messageCount > 99 ? '99+' : messageCount}</span>}
          </Link>
          <Link to="/account?tab=follows" onClick={() => setOpen(false)} className="flex items-center gap-2 px-4 py-3 text-sm text-zinc-300 hover:bg-zinc-800 hover:text-white transition-colors">
            <Star size={14} />
            Watchlist
          </Link>
          {user?.role === 'admin' && <Link to="/act/moderation" onClick={() => setOpen(false)} className="flex items-center gap-2 px-4 py-3 text-sm text-amber-300 hover:bg-zinc-800 hover:text-amber-200 transition-colors">
            <ShieldCheck size={14} />
            ACT moderation
          </Link>}
          {user?.role === 'admin' && <Link to="/forecasts/moderation" onClick={() => setOpen(false)} className="flex items-center gap-2 px-4 py-3 text-sm text-amber-300 hover:bg-zinc-800 hover:text-amber-200 transition-colors">
            <ShieldCheck size={14} />
            Forecast review
          </Link>}
          {user?.role === 'admin' && <Link to="/admin/system-posts" onClick={() => setOpen(false)} className="flex items-center gap-2 px-4 py-3 text-sm text-amber-300 hover:bg-zinc-800 hover:text-amber-200 transition-colors">
            <ShieldCheck size={14} />
            System event ledger
          </Link>}
          {user?.role === 'admin' && <Link to="/admin/community-posts" onClick={() => setOpen(false)} className="flex items-center gap-2 px-4 py-3 text-sm text-amber-300 hover:bg-zinc-800 hover:text-amber-200 transition-colors">
            <ShieldCheck size={14} />
            Community posts
          </Link>}
          {user?.role === 'admin' && <Link to="/admin/agenda-proposals" onClick={() => setOpen(false)} className="flex items-center gap-2 px-4 py-3 text-sm text-amber-300 hover:bg-zinc-800 hover:text-amber-200 transition-colors">
            <ShieldCheck size={14} />
            Agenda proposal review
          </Link>}
          <Link to="/saved" onClick={() => setOpen(false)} className="flex items-center gap-2 px-4 py-3 text-sm text-zinc-300 hover:bg-zinc-800 hover:text-white transition-colors">
            <Bookmark size={14} />
            Saved videos
          </Link>
          <div className="border-t border-zinc-800" />
          <button onClick={() => { logout(); setOpen(false); }} className="flex items-center gap-2 w-full px-4 py-3 text-sm text-zinc-400 hover:bg-zinc-800 hover:text-red-400 transition-colors">
            <LogOut size={14} />
            Log out
          </button>
        </div>
      )}
    </div>
  );
}
