import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { ArrowLeft, Ban, Check, Flag, Inbox, Mail, MessageCircle, Search, Send, Settings, UserRound, X } from 'lucide-react';
import { Link, Navigate, useSearchParams } from 'react-router-dom';

import {
  acceptMessageRequest,
  blockMessageUser,
  declineMessageRequest,
  getConversation,
  getMessagePreferences,
  getMessageUser,
  listConversations,
  markConversationRead,
  newClientMessageId,
  openMessagingSocket,
  reportDirectMessage,
  searchMessageUsers,
  sendDirectMessage,
  startConversation,
  updateMessagePreferences,
  type ConversationDetail,
  type ConversationSummary,
  type MessagePolicy,
  type MessageUser,
} from '../api/messages';
import { useAuth } from '../contexts/AuthContext';

function initials(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]?.toUpperCase()).join('') || 'W';
}

function timeLabel(value: string) {
  const date = new Date(value);
  const today = new Date();
  return date.toDateString() === today.toDateString()
    ? new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' }).format(date)
    : new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' }).format(date);
}

export default function MessagesPage() {
  const { user, isAuthenticated, loading: authLoading, authedFetch } = useAuth();
  const [params, setParams] = useSearchParams();
  const view = params.get('view') === 'requests' ? 'requests' : 'inbox';
  const selectedId = Number(params.get('conversation')) || null;
  const requestedUserId = Number(params.get('new')) || null;
  const requestedDisplayName = (params.get('name') || '').trim();
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [requestCount, setRequestCount] = useState(0);
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [composeUser, setComposeUser] = useState<MessageUser | null>(null);
  const [recipientLoading, setRecipientLoading] = useState(false);
  const [message, setMessage] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [search, setSearch] = useState('');
  const [results, setResults] = useState<MessageUser[]>([]);
  const [policy, setPolicy] = useState<MessagePolicy>('requests');
  const [showSettings, setShowSettings] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);

  const changeParams = useCallback((changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    Object.entries(changes).forEach(([key, value]) => value === null ? next.delete(key) : next.set(key, value));
    setParams(next);
  }, [params, setParams]);

  const refreshLists = useCallback(async () => {
    if (!isAuthenticated) return;
    const [current, requests] = await Promise.all([
      listConversations(authedFetch, view),
      listConversations(authedFetch, 'requests'),
    ]);
    setConversations(current.items);
    setRequestCount(requests.items.length);
  }, [authedFetch, isAuthenticated, view]);

  const refreshDetail = useCallback(async () => {
    if (!selectedId || !isAuthenticated) return;
    const next = await getConversation(authedFetch, selectedId);
    setDetail(next);
    setComposeUser(null);
    const last = next.messages.at(-1);
    if (last && next.conversation.unread_count > 0) {
      await markConversationRead(authedFetch, selectedId, last.id);
      void refreshLists();
    }
  }, [authedFetch, isAuthenticated, refreshLists, selectedId]);

  useEffect(() => {
    if (!isAuthenticated) return;
    setLoading(true); setError('');
    Promise.all([refreshLists(), getMessagePreferences(authedFetch).then((value) => setPolicy(value.policy))])
      .catch((reason) => setError(reason instanceof Error ? reason.message : 'Messages could not load.'))
      .finally(() => setLoading(false));
  }, [authedFetch, isAuthenticated, refreshLists]);

  useEffect(() => {
    if (!selectedId) { setDetail(null); return; }
    setLoading(true); setError('');
    refreshDetail()
      .catch((reason) => setError(reason instanceof Error ? reason.message : 'Conversation could not load.'))
      .finally(() => setLoading(false));
  }, [refreshDetail, selectedId]);

  useEffect(() => {
    if (!requestedUserId || !isAuthenticated || selectedId) return;
    setComposeUser(null);
    setRecipientLoading(true);
    setError('');
    getMessageUser(authedFetch, requestedUserId)
      .then((member) => {
        if (member.conversation_id) {
          changeParams({ new: null, name: null, conversation: String(member.conversation_id) });
          return;
        }
        setComposeUser(member);
      })
      .catch((reason) => setError(reason instanceof Error ? reason.message : 'This member cannot be messaged.'))
      .finally(() => setRecipientLoading(false));
  }, [authedFetch, changeParams, isAuthenticated, requestedUserId, selectedId]);

  useEffect(() => {
    if (!isAuthenticated) return;
    let socket: WebSocket | null = null;
    let cancelled = false;
    openMessagingSocket(authedFetch, () => {
      void refreshLists();
      if (selectedId) void refreshDetail();
    }).then((value) => { if (cancelled) value.close(); else socket = value; }).catch(() => {
      // Polling below remains the reliable fallback when WebSockets are unavailable.
    });
    const timer = window.setInterval(() => {
      void refreshLists();
      if (selectedId) void refreshDetail();
    }, 20_000);
    return () => { cancelled = true; socket?.close(); window.clearInterval(timer); };
  }, [authedFetch, isAuthenticated, refreshDetail, refreshLists, selectedId]);

  useEffect(() => {
    if (search.trim().length < 2) { setResults([]); return; }
    let active = true;
    const timer = window.setTimeout(() => {
      searchMessageUsers(authedFetch, search.trim())
        .then((value) => active && setResults(value.items))
        .catch(() => active && setResults([]));
    }, 300);
    return () => { active = false; window.clearTimeout(timer); };
  }, [authedFetch, search]);

  useEffect(() => { endRef.current?.scrollIntoView({ block: 'end' }); }, [detail?.messages.length]);

  const activeConversation = detail?.conversation || conversations.find((item) => item.id === selectedId) || null;
  const pendingRecipient = Boolean(requestedUserId && !selectedId && !composeUser);
  const title = composeUser
    ? composeUser.display_name || `@${composeUser.username}`
    : activeConversation
      ? activeConversation.other_user.display_name || `@${activeConversation.other_user.username}`
      : pendingRecipient
        ? requestedDisplayName || 'Loading member'
        : 'Messages';
  const handle = composeUser
    ? `@${composeUser.username}`
    : activeConversation
      ? `@${activeConversation.other_user.username}`
      : '';

  const submitMessage = async (event: FormEvent) => {
    event.preventDefault();
    const body = message.trim();
    if (!body) return;
    setBusy(true); setError(''); setNotice('');
    try {
      if (composeUser && !selectedId) {
        const created = await startConversation(authedFetch, composeUser.id, body, newClientMessageId());
        setMessage('');
        changeParams({ new: null, name: null, conversation: String(created.id), view: created.request_direction === 'outgoing' ? 'inbox' : view });
      } else if (selectedId) {
        await sendDirectMessage(authedFetch, selectedId, body, newClientMessageId());
        setMessage('');
        await Promise.all([refreshDetail(), refreshLists()]);
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Message could not be sent.');
    } finally { setBusy(false); }
  };

  const accept = async () => {
    if (!selectedId) return;
    setBusy(true); setError('');
    try { await acceptMessageRequest(authedFetch, selectedId); await Promise.all([refreshDetail(), refreshLists()]); }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Request could not be accepted.'); }
    finally { setBusy(false); }
  };

  const decline = async () => {
    if (!selectedId) return;
    setBusy(true); setError('');
    try {
      await declineMessageRequest(authedFetch, selectedId);
      changeParams({ conversation: null });
      await refreshLists();
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Request could not be declined.'); }
    finally { setBusy(false); }
  };

  const report = async (messageId: number) => {
    if (!selectedId) return;
    const reason = window.prompt('Why are you reporting this message? (harassment, spam, threat, privacy, or other)');
    if (!reason?.trim()) return;
    const details = window.prompt('Optional private context for the moderation team:') || undefined;
    try { await reportDirectMessage(authedFetch, selectedId, messageId, reason.trim(), details); setNotice('Report received privately for review.'); }
    catch (problem) { setError(problem instanceof Error ? problem.message : 'Report could not be sent.'); }
  };

  const block = async () => {
    if (!activeConversation || !window.confirm(`Block @${activeConversation.other_user.username}? They will no longer be able to message or interact with you.`)) return;
    try { await blockMessageUser(authedFetch, activeConversation.other_user.id); setNotice('Member blocked.'); await Promise.all([refreshDetail(), refreshLists()]); }
    catch (problem) { setError(problem instanceof Error ? problem.message : 'Member could not be blocked.'); }
  };

  const savePolicy = async (next: MessagePolicy) => {
    const previous = policy; setPolicy(next);
    try { await updateMessagePreferences(authedFetch, next); setNotice('Messaging preference saved.'); }
    catch (problem) { setPolicy(previous); setError(problem instanceof Error ? problem.message : 'Preference could not be saved.'); }
  };

  const listEmpty = useMemo(() => !loading && conversations.length === 0, [conversations.length, loading]);

  if (authLoading) return <main className="grid min-h-screen place-content-center bg-bg text-text-2">Loading messages.</main>;
  if (!isAuthenticated) return <Navigate to={`/login?next=${encodeURIComponent('/messages')}`} replace />;

  return <main className="flex h-[calc(100dvh-44px)] min-h-0 flex-col overflow-hidden bg-bg px-0 py-0 text-text-1 sm:h-[calc(100dvh-52px)] sm:px-4 sm:py-4">
    <div className="mx-auto flex min-h-0 w-full max-w-6xl flex-1 overflow-hidden border-border bg-surface sm:rounded-2xl sm:border sm:shadow-xl">
      <aside className={`${selectedId || composeUser || requestedUserId ? 'hidden md:flex' : 'flex'} w-full flex-col border-r border-border md:w-[360px]`}>
        <header className="border-b border-border p-4">
          <div className="flex items-center justify-between gap-3"><div><h1 className="font-display text-3xl">Messages</h1><p className="mt-1 text-sm text-text-2">Private conversations using your WTP account.</p></div><button type="button" onClick={() => setShowSettings((value) => !value)} className="grid min-h-11 min-w-11 place-content-center rounded-full border border-border" aria-label="Messaging settings"><Settings className="h-5 w-5" /></button></div>
          {showSettings && <div className="mt-4 rounded-xl border border-border bg-bg p-3"><label className="block text-sm font-semibold">Who can start a conversation?<select value={policy} onChange={(event) => void savePolicy(event.target.value as MessagePolicy)} className="mt-2 w-full rounded-xl border border-border bg-surface px-3 py-3 font-normal"><option value="everyone">Everyone - directly to my inbox</option><option value="requests">People I follow - others send a request</option><option value="following">Only people I follow</option><option value="nobody">Nobody</option></select></label><p className="mt-2 text-xs leading-5 text-text-3">A message request contains one message. The sender cannot send another until you accept it.</p></div>}
          <div className="relative mt-4"><Search className="pointer-events-none absolute left-3 top-3.5 h-4 w-4 text-text-3" /><input value={search} onChange={(event) => setSearch(event.target.value)} className="min-h-11 w-full rounded-xl border border-border bg-bg pl-10 pr-3 outline-none focus-visible:ring-4 focus-visible:ring-accent/30" placeholder="Search name or @username" aria-label="Search members by name or username" /></div>
          {results.length > 0 && <div className="mt-2 max-h-52 overflow-y-auto rounded-xl border border-border bg-bg p-1">{results.map((member) => <button key={member.id} type="button" onClick={() => { setComposeUser(member); setSearch(''); setResults([]); changeParams({ new: String(member.id), name: member.display_name, conversation: null }); }} className="flex min-h-12 w-full items-center gap-3 rounded-lg px-3 text-left hover:bg-surface"><span className="grid h-8 w-8 place-content-center rounded-full bg-accent/15 text-xs font-bold text-accent-text">{initials(member.display_name || member.username)}</span><span className="min-w-0"><strong className="block truncate">{member.display_name || `@${member.username}`}</strong><small className="block truncate text-text-2">@{member.username}</small></span></button>)}</div>}
          <nav className="mt-4 grid grid-cols-2 rounded-xl bg-bg p-1" aria-label="Message folders"><button type="button" onClick={() => changeParams({ view: null, conversation: null, new: null })} className={`min-h-10 rounded-lg text-sm font-bold ${view === 'inbox' ? 'bg-surface shadow-sm' : 'text-text-2'}`}><Inbox className="mr-1 inline h-4 w-4" />Inbox</button><button type="button" onClick={() => changeParams({ view: 'requests', conversation: null, new: null })} className={`min-h-10 rounded-lg text-sm font-bold ${view === 'requests' ? 'bg-surface shadow-sm' : 'text-text-2'}`}><Mail className="mr-1 inline h-4 w-4" />Requests {requestCount > 0 && <span className="ml-1 rounded-full bg-accent px-2 py-0.5 text-xs text-white">{requestCount}</span>}</button></nav>
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {loading && <div className="space-y-2 p-3"><div className="h-20 animate-pulse rounded-xl bg-bg" /><div className="h-20 animate-pulse rounded-xl bg-bg" /></div>}
          {listEmpty && <div className="p-8 text-center text-text-2"><MessageCircle className="mx-auto h-10 w-10 text-text-3" /><p className="mt-3 font-semibold text-text-1">{view === 'requests' ? 'No message requests' : 'No conversations yet'}</p><p className="mt-1 text-sm">Use the search box or Message button on a community post.</p></div>}
          {conversations.map((item) => <button key={item.id} type="button" onClick={() => changeParams({ conversation: String(item.id), new: null })} className={`flex w-full gap-3 border-b border-border p-4 text-left hover:bg-bg ${selectedId === item.id ? 'bg-bg' : ''}`}><span className="grid h-11 w-11 shrink-0 place-content-center rounded-full bg-accent/15 text-sm font-bold text-accent-text">{initials(item.other_user.username)}</span><span className="min-w-0 flex-1"><span className="flex items-center justify-between gap-2"><strong className="truncate">@{item.other_user.username}</strong><time className="shrink-0 text-xs text-text-3">{timeLabel(item.last_message_at)}</time></span><span className={`mt-1 block truncate text-sm ${item.unread_count ? 'font-semibold text-text-1' : 'text-text-2'}`}>{item.last_message?.body || (item.request_direction === 'outgoing' ? 'Message request sent' : 'New message request')}</span></span>{item.unread_count > 0 && <span className="mt-7 grid h-5 min-w-5 place-content-center rounded-full bg-accent px-1 text-xs font-bold text-white">{item.unread_count}</span>}</button>)}
        </div>
      </aside>

      <section className={`${selectedId || composeUser || requestedUserId ? 'flex' : 'hidden md:flex'} min-w-0 flex-1 flex-col pb-[calc(4.75rem+env(safe-area-inset-bottom))] md:pb-0`} aria-label={title}>
        {selectedId || composeUser || requestedUserId ? <>
          <header className="flex min-h-20 items-center gap-3 border-b border-border px-3 sm:px-5"><button type="button" onClick={() => changeParams({ conversation: null, new: null, name: null })} className="grid min-h-11 min-w-11 place-content-center rounded-full md:hidden" aria-label="Back to conversations"><ArrowLeft className="h-5 w-5" /></button><span className="grid h-11 w-11 shrink-0 place-content-center rounded-full bg-accent/15 text-sm font-bold text-accent-text">{initials(title)}</span><div className="min-w-0 flex-1"><h2 className="truncate text-lg font-bold">{title}</h2><p className="truncate text-xs text-text-3">{recipientLoading ? 'Loading recipient' : handle ? `${handle} · ${activeConversation?.status === 'pending' ? activeConversation.request_direction === 'incoming' ? 'Message request' : 'Waiting for acceptance' : composeUser ? 'New private message' : 'Private conversation'}` : 'Private conversation'}</p></div>{activeConversation && <button type="button" onClick={() => void block()} className="grid min-h-11 min-w-11 place-content-center rounded-full text-text-2 hover:bg-red-50 hover:text-red-700" aria-label={`Block ${title}`}><Ban className="h-5 w-5" /></button>}</header>
          <div className="min-h-0 flex-1 overflow-y-auto bg-bg/60 px-3 py-5 sm:px-6">
            {recipientLoading && !composeUser && !selectedId && <div className="mx-auto mt-10 max-w-md rounded-2xl border border-border bg-surface p-6 text-center" role="status"><UserRound className="mx-auto h-10 w-10 animate-pulse text-accent-text" /><h3 className="mt-3 text-xl font-bold">{requestedDisplayName ? `Opening a message to ${requestedDisplayName}` : 'Opening this member'}</h3><p className="mt-2 text-sm leading-6 text-text-2">Checking their messaging preferences.</p></div>}
            {composeUser && !selectedId && <div className="mx-auto mt-10 max-w-md rounded-2xl border border-border bg-surface p-6 text-center"><UserRound className="mx-auto h-10 w-10 text-accent-text" /><h3 className="mt-3 text-xl font-bold">Start a conversation with {composeUser.display_name || `@${composeUser.username}`}</h3><p className="mt-1 text-sm font-semibold text-text-3">@{composeUser.username}</p><p className="mt-3 text-sm leading-6 text-text-2">{composeUser.message_delivery === 'direct' ? 'Your message will go directly to their inbox.' : composeUser.message_delivery === 'request' ? 'Your first message will arrive as a request. You cannot send another until they accept.' : 'This member is not accepting new messages from you.'}</p></div>}
            {detail?.messages.map((item) => { const mine = item.sender_id === user?.id; return <div key={item.id} className={`mb-3 flex ${mine ? 'justify-end' : 'justify-start'}`}><div className={`group max-w-[85%] sm:max-w-[70%] ${mine ? 'text-right' : ''}`}><div className={`rounded-2xl px-4 py-3 text-left leading-6 ${mine ? 'rounded-br-md bg-accent text-white' : 'rounded-bl-md border border-border bg-surface text-text-1'}`}>{item.body}</div><div className={`mt-1 flex items-center gap-2 px-1 text-[11px] text-text-3 ${mine ? 'justify-end' : ''}`}><time>{timeLabel(item.created_at)}</time>{!mine && <button type="button" onClick={() => void report(item.id)} className="opacity-0 transition-opacity group-hover:opacity-100 focus:opacity-100" aria-label="Report message"><Flag className="h-3 w-3" /></button>}</div></div></div>; })}
            <div ref={endRef} />
          </div>
          {activeConversation?.request_direction === 'incoming' && activeConversation.status === 'pending' && <div data-testid="message-request-actions" className="shrink-0 border-t border-border bg-surface p-4"><p className="text-sm text-text-2">Accept this request to reply. You can also decline it without notifying the sender.</p><div className="mt-3 flex gap-2"><button type="button" disabled={busy} onClick={() => void accept()} className="inline-flex min-h-11 items-center gap-2 rounded-full bg-accent px-5 font-bold text-white"><Check className="h-4 w-4" />Accept</button><button type="button" disabled={busy} onClick={() => void decline()} className="inline-flex min-h-11 items-center gap-2 rounded-full border border-border px-5 font-bold"><X className="h-4 w-4" />Decline</button></div></div>}
          {activeConversation?.blocked && <div className="border-t border-border bg-red-50 p-4 text-sm font-semibold text-red-800">Messaging is unavailable because one of you blocked the other.</div>}
          {((composeUser?.can_message ?? false) || activeConversation?.can_send) && !activeConversation?.blocked && <form onSubmit={submitMessage} aria-label="Message composer" className="flex shrink-0 items-end gap-2 border-t border-border bg-surface p-3 sm:p-4"><label className="sr-only" htmlFor="message-composer">Message</label><textarea id="message-composer" value={message} onChange={(event) => setMessage(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); event.currentTarget.form?.requestSubmit(); } }} maxLength={4000} rows={1} placeholder="Write a message" className="max-h-36 min-h-12 min-w-0 flex-1 resize-y rounded-2xl border border-border bg-bg px-4 py-3 outline-none focus-visible:ring-4 focus-visible:ring-accent/30" /><button type="submit" disabled={busy || !message.trim()} className="grid min-h-12 min-w-12 place-content-center rounded-full bg-accent text-white disabled:opacity-40" aria-label="Send message"><Send className="h-5 w-5" /></button></form>}
          {activeConversation?.request_direction === 'outgoing' && !activeConversation.can_send && <div className="border-t border-border bg-surface p-4 text-center text-sm text-text-2">Your request was sent. You can continue when {title} accepts it.</div>}
        </> : <div className="m-auto max-w-sm p-8 text-center"><Mail className="mx-auto h-12 w-12 text-text-3" /><h2 className="mt-4 text-2xl font-bold">Your conversations</h2><p className="mt-2 leading-6 text-text-2">Select a conversation or find a member to send a private message.</p></div>}
        {(error || notice) && <div className={`fixed bottom-5 left-1/2 z-50 max-w-md -translate-x-1/2 rounded-xl px-4 py-3 text-sm shadow-xl ${error ? 'bg-red-700 text-white' : 'bg-zinc-900 text-white'}`} role={error ? 'alert' : 'status'}>{error || notice}<button type="button" onClick={() => { setError(''); setNotice(''); }} className="ml-3 underline">Dismiss</button></div>}
      </section>
    </div>
    <p className="mx-auto mt-3 hidden w-full max-w-6xl shrink-0 px-4 text-center text-xs text-text-3 sm:block sm:text-left">Messages are private, but reported messages are shared with moderators for safety. <Link className="underline" to="/terms">Community rules apply.</Link></p>
  </main>;
}



