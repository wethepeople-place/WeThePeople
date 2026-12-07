import React, { useState, useEffect, useRef, useCallback } from "react";
import { useNavigate, useLocation } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  askGuide,
  getGuideRemaining,
  type GuideAction,
  type GuideBillCard,
  type GuideLink,
  type GuideSource,
} from "../api/guide";
import BillSummaryPoints from "./BillSummaryPoints";
import FollowButton from "./FollowButton";
// globalSearch / SearchResults import was unused — removing.

// Free-form questions are intentionally sent to the backend. Civic Guide can
// then use source-backed data tools instead of guessing from client keywords.

// ── Message types ──

interface Message {
  id: string;
  role: "user" | "assistant";
  text: string;
  action?: GuideAction | null;
  links?: GuideLink[];
  suggestions?: string[];
  sources?: GuideSource[];
  billCards?: GuideBillCard[];
  loading?: boolean;
}

const suggestedQuestions = (path: string) => {
  const promisePage = path.split("/").filter(Boolean);
  if (promisePage[0] === "promises") {
    if (promisePage.length >= 3) return ["What is the evidence for this promise?", "What is the recorded outcome?"];
    if (promisePage.length === 2) return ["Summarize this candidate’s promises", "Which promises has this candidate kept?", "Which promises have evidence from bills or votes?"];
    return ["Find Michael Lawler’s promises", "How does the Promises tracker judge outcomes?"];
  }
  return path.startsWith('/act') || path.startsWith('/elections')
  ? ["Help me plan my vote", "Find my representatives", "How do I verify a political claim?", "What data sources do you use?"]
  : path.startsWith('/politics')
    ? ["Find my representatives", "Show me congressional trades", "Open the legislation tracker", "How do I verify a political claim?"]
    : ["Help me plan my vote", "Who represents me?", "Show me where political money flows", "What data sources do you use?"];
};

const QUICK_ACTIONS = [
  { label: 'Help me', description: 'Guide me through this page', prompt: 'Help me use this page. What should I do first?' },
  { label: 'Explain this', description: 'Put this page in plain language', prompt: 'Explain what I am looking at on this page in simple terms.' },
  { label: 'What can I do?', description: 'Show me useful next steps', prompt: 'What can I do next from this page?' },
];

function formatGuideDate(value?: string | null) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value.slice(0, 10);
  return date.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function guideStatusLabel(value?: string | null) {
  if (!value) return "Status unavailable";
  return value
    .replaceAll("_", " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function relatedLinksForMessage(message: Message) {
  const billPaths = new Set(
    (message.billCards || []).map((card) => card.detail_path),
  );
  return (message.links || []).filter((link) => !billPaths.has(link.path));
}

function GuideBillCards({
  cards,
  fullScreen,
  onNavigate,
}: {
  cards: GuideBillCard[];
  fullScreen: boolean;
  onNavigate: (path: string, label: string) => void;
}) {
  return (
    <div className={`mt-3 grid gap-3 ${fullScreen ? "lg:grid-cols-2 2xl:grid-cols-3" : "grid-cols-1"}`}>
      {cards.map((card) => {
        const sponsorDetails = [
          card.sponsor?.party,
          card.sponsor?.state,
        ].filter(Boolean).join(" · ");

        return (
          <article
            key={card.bill_id}
            className="rounded-2xl border border-white/10 bg-[#171a20] p-4 shadow-lg shadow-black/10"
          >
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <p className="font-mono text-xs font-black uppercase tracking-[0.1em] text-amber-300">
                  {card.bill_number}
                </p>
                {card.policy_area && (
                  <p className="mt-1 text-[10px] font-bold uppercase tracking-[0.12em] text-slate-500">
                    {card.policy_area}
                  </p>
                )}
              </div>
              <span className="rounded-full border border-white/10 bg-white/[0.04] px-2 py-1 text-[10px] font-semibold text-slate-400">
                {guideStatusLabel(card.status)}
              </span>
            </div>

            <h3 className="mt-2 text-sm font-bold leading-5 text-slate-100">
              {card.title}
            </h3>

            <BillSummaryPoints
              summary={card.summary}
              title={card.title}
              subjects={card.subjects}
              maxPoints={3}
              maxCharacters={140}
              label="Quick summary"
              empty={(
                <p className="mt-3 text-xs text-slate-500">
                  A plain-language summary is not available yet.
                </p>
              )}
              containerStyle={{
                margin: "12px 0",
                borderLeftColor: "#facc15",
                background: "rgba(250, 204, 21, 0.06)",
              }}
              labelStyle={{ color: "#fde047" }}
              itemStyle={{ color: "#cbd5e1", fontSize: 12 }}
            />

            <dl className="grid gap-2 border-t border-white/[0.07] pt-3 text-xs">
              <div>
                <dt className="font-bold uppercase tracking-[0.08em] text-slate-600">
                  Introduced by
                </dt>
                <dd className="mt-0.5 text-slate-300">
                  {card.sponsor ? (
                    <>
                      {card.sponsor.display_name}
                      {sponsorDetails ? ` (${sponsorDetails})` : ""}
                      {card.cosponsor_count > 0
                        ? ` · ${card.cosponsor_count} cosponsor${card.cosponsor_count === 1 ? "" : "s"}`
                        : ""}
                    </>
                  ) : "Sponsor information is not available yet."}
                </dd>
              </div>
              {(card.introduced_date || card.latest_action_date) && (
                <div>
                  <dt className="font-bold uppercase tracking-[0.08em] text-slate-600">
                    Current progress
                  </dt>
                  <dd className="mt-0.5 text-slate-300">
                    {card.latest_action_date
                      ? `${formatGuideDate(card.latest_action_date)} — ${card.latest_action || guideStatusLabel(card.status)}`
                      : `Introduced ${formatGuideDate(card.introduced_date)}`}
                  </dd>
                </div>
              )}
            </dl>

            <div className="mt-3 border-t border-white/[0.07] pt-3">
              <p className="text-[10px] font-bold uppercase tracking-[0.12em] text-slate-600">
                What you can do
              </p>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => onNavigate(card.detail_path, "View full bill")}
                  className="rounded-full border border-sky-400/25 bg-sky-400/[0.08] px-3 py-1.5 text-[11px] font-bold text-sky-200 transition hover:border-sky-300/50 hover:bg-sky-400/[0.14]"
                >
                  View full bill
                </button>
                <button
                  type="button"
                  onClick={() => onNavigate(card.contact_path, "Contact your representatives")}
                  className="rounded-full border border-amber-300/30 bg-amber-300/[0.08] px-3 py-1.5 text-[11px] font-bold text-amber-200 transition hover:border-amber-200/55 hover:bg-amber-300/[0.14]"
                >
                  Contact your reps
                </button>
                <FollowButton
                  entityType="bill"
                  entityId={card.bill_id}
                  entityName={`${card.bill_number} — ${card.title}`}
                  compact
                />
              </div>
              <a
                href={card.source_url}
                target="_blank"
                rel="noopener noreferrer"
                className="mt-2 inline-flex text-[11px] font-medium text-slate-500 transition hover:text-slate-300"
              >
                Official Congress.gov source ↗
              </a>
            </div>
          </article>
        );
      })}
    </div>
  );
}


// ── Chat bubble event bus (so GlobalSearch can open it) ──
// The bus itself lives in ./chatAgentBus so GlobalSearch can import the
// `openChatAgent` trigger without pulling the entire ChatAgent module
// (~30 KB minified) into the initial bundle. We re-export here so any
// existing call sites that imported from this file keep working.
export { openChatAgent } from "./chatAgentBus";
import { subscribeToChatOpen } from "./chatAgentBus";

// ── Component ──

export default function CivicGuide() {
  const [open, setOpen] = useState(false);
  const [fullScreen, setFullScreen] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [remaining, setRemaining] = useState<number | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const timersRef = useRef<ReturnType<typeof setTimeout>[]>([]);
  const navigate = useNavigate();
  const location = useLocation();
  const suggestions = suggestedQuestions(location.pathname);

  // Cleanup all pending timers on unmount
  useEffect(() => {
    return () => {
      timersRef.current.forEach(clearTimeout);
      timersRef.current = [];
    };
  }, []);

  // Listen for external open events.
  useEffect(() => subscribeToChatOpen(() => setOpen(true)), []);

  // Escape restores the compact panel first, then closes it on a second press.
  useEffect(() => {
    if (!open) return;

    function handleEscape(e: KeyboardEvent) {
      if (e.key !== "Escape") return;
      if (fullScreen) {
        setFullScreen(false);
      } else {
        setOpen(false);
      }
    }

    window.addEventListener("keydown", handleEscape);
    return () => window.removeEventListener("keydown", handleEscape);
  }, [open, fullScreen]);

  // A full-screen guide behaves like a modal and should not let the page
  // continue scrolling underneath it.
  useEffect(() => {
    if (!open || !fullScreen) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previousOverflow;
    };
  }, [open, fullScreen]);

  // Auto-focus input when opened
  useEffect(() => {
    if (open) {
      const t = setTimeout(() => inputRef.current?.focus(), 100);
      timersRef.current.push(t);
    }
  }, [open]);

  // A failed response can still consume a question on the server.
  useEffect(() => {
    if (!open || sending) return;
    let cancelled = false;
    getGuideRemaining()
      .then(({ remaining }) => { if (!cancelled) setRemaining(remaining); })
      .catch(() => { if (!cancelled) setRemaining(null); });
    return () => { cancelled = true; };
  }, [open, sending]);

  // Auto-scroll to bottom
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const addMessage = useCallback((msg: Omit<Message, "id">) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    setMessages((prev) => [...prev, { ...msg, id }]);
    return id;
  }, []);

  const updateMessage = useCallback((id: string, updates: Partial<Message>) => {
    setMessages((prev) =>
      prev.map((m) => (m.id === id ? { ...m, ...updates } : m))
    );
  }, []);

  const closeGuide = useCallback(() => {
    setFullScreen(false);
    setOpen(false);
  }, []);

  const handleAction = useCallback((action: GuideAction) => {
    if (action.type !== "navigate" || !action.path) return;

    // Navigation always requires a user click on the visible action button.
    if (/^https?:\/\//i.test(action.path)) {
      window.open(action.path, "_blank", "noopener,noreferrer");
    } else {
      navigate(action.path);
    }
    closeGuide();
  }, [navigate, closeGuide]);

  const sendMessage = useCallback(async (text: string) => {
    if (!text.trim() || sending) return;
    const question = text.trim();
    const conversationHistory = messages
      .filter((message) => !message.loading && message.text.trim())
      .slice(-8)
      .map((message) => ({
        role: message.role,
        content: message.text.slice(0, 2000),
      }));

    setInput("");
    setSending(true);

    // Add the visible user message; the current question is sent separately
    // from the prior conversation history.
    addMessage({ role: "user", text: question });

    // Backend: OpenRouter reasoning + allow-listed WeThePeople data tools
    const loadingId = addMessage({ role: "assistant", text: "", loading: true });

    try {
      const response = await askGuide(
        question,
        { page: location.pathname + location.search },
        conversationHistory,
      );

      updateMessage(loadingId, {
        text: response.answer,
        action: response.action,
        links: response.links,
        suggestions: response.suggestions,
        sources: response.sources,
        billCards: response.billCards,
        loading: false,
      });

    } catch (err: unknown) {
      updateMessage(loadingId, {
        text: err instanceof Error ? err.message : "Sorry, I couldn't process that question. Please try again.",
        loading: false,
      });
    } finally {
      setSending(false);
    }
  }, [sending, messages, addMessage, updateMessage, location.pathname, location.search]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage(input);
    }
  };

  return (
    <>
      {/* Floating chat bubble */}
      <AnimatePresence>
        {!open && (
          <motion.button
            initial={{ scale: 0, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            exit={{ scale: 0, opacity: 0 }}
            transition={{ type: "spring", stiffness: 260, damping: 20 }}
            onClick={() => setOpen(true)}
            className="fixed bottom-24 right-4 z-[60] flex h-12 w-12 items-center justify-center rounded-full border border-white/15 bg-[#15171c]/95 text-white shadow-2xl shadow-black/35 backdrop-blur-xl transition-[border-color,background-color,transform] duration-200 hover:scale-[1.02] hover:border-white/25 hover:bg-[#1c1f26] md:bottom-24 md:right-6 md:h-14 md:w-auto md:gap-2 md:rounded-2xl md:px-4"
            aria-label="Open Civic Guide"
          >
            <span className="grid h-8 w-8 place-items-center rounded-xl bg-gradient-to-br from-[#5a616c] to-[#30343a] shadow-lg shadow-black/20"><svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z" />
              <path d="M8 12h.01" />
              <path d="M12 12h.01" />
              <path d="M16 12h.01" />
            </svg></span><span className="hidden text-sm font-semibold md:inline">Confused?</span>
          </motion.button>
        )}
      </AnimatePresence>

      {/* Chat panel */}
      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0, scale: 0.9, y: 20 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.9, y: 20 }}
            transition={{ type: "spring", stiffness: 300, damping: 25 }}
            className={`fixed z-[90] flex flex-col overflow-hidden border border-white/10 bg-[#101216]/95 shadow-2xl shadow-black/50 backdrop-blur-2xl ${fullScreen
              ? "inset-0 h-[100dvh] w-screen max-h-none max-w-none rounded-none"
              : "bottom-24 right-4 h-[600px] w-[430px] max-h-[calc(100vh-128px)] max-w-[calc(100vw-32px)] rounded-[28px] md:right-6 md:max-w-[calc(100vw-48px)]"
            }`}
            role={fullScreen ? "dialog" : undefined}
            aria-modal={fullScreen ? "true" : undefined}
            aria-label={fullScreen ? "Civic Guide" : undefined}
          >
            {/* Header */}
            <div className="flex shrink-0 items-center justify-between border-b border-white/[0.08] bg-white/[0.025] px-5 py-4">
              <div className="flex items-center gap-3">
                <span className="grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br from-[#5a616c] to-[#30343a] text-sm font-black text-slate-100 shadow-lg shadow-black/20">W</span>
                <div><span className="block text-sm font-semibold text-white">Civic Guide</span><span className="block text-[11px] text-slate-500">Here to help you take action</span></div>
              </div>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => setFullScreen((value) => !value)}
                  className="rounded-xl p-2 text-white/50 transition-colors hover:bg-white/[0.07] hover:text-white cursor-pointer"
                  aria-label={fullScreen ? "Exit full screen" : "Expand Civic Guide to full screen"}
                  aria-pressed={fullScreen}
                  title={fullScreen ? "Exit full screen" : "Expand to full screen"}
                >
                  {fullScreen ? (
                    <svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                      <path d="M8 3v5H3" /><path d="M16 3v5h5" /><path d="M8 21v-5H3" /><path d="M16 21v-5h5" />
                    </svg>
                  ) : (
                    <svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                      <path d="M8 3H3v5" /><path d="M16 3h5v5" /><path d="M8 21H3v-5" /><path d="M16 21h5v-5" />
                    </svg>
                  )}
                </button>
                <button
                  type="button"
                  onClick={closeGuide}
                  className="rounded-xl p-2 text-white/40 transition-colors hover:bg-white/[0.07] hover:text-white cursor-pointer"
                  aria-label="Close chat"
                >
                  <svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M18 6 6 18" />
                    <path d="m6 6 12 12" />
                  </svg>
                </button>
              </div>
            </div>

            {/* Messages */}
            <div className="flex-1 space-y-3 overflow-y-auto px-4 py-4">
              {messages.length === 0 && (
                <div className="space-y-5 px-1 pt-3">
                  <div><p className="text-xs font-semibold text-slate-400">Not sure where to start? That’s okay.</p><h2 className="mt-1 text-xl font-semibold tracking-tight text-slate-100">You don’t need to know what to ask.</h2><p className="mt-2 text-sm leading-6 text-slate-500">Tap one simple choice and I’ll guide you from this page.</p></div>
                  <div className="grid gap-2 sm:grid-cols-3">
                    {QUICK_ACTIONS.map((action) => <button key={action.label} onClick={() => sendMessage(action.prompt)} className="min-h-24 rounded-2xl border border-white/[0.07] bg-white/[0.035] p-3 text-left transition hover:border-white/15 hover:bg-white/[0.06] cursor-pointer"><span className="block text-sm font-semibold text-slate-200">{action.label}</span><span className="mt-1 block text-[11px] leading-4 text-slate-600">{action.description}</span></button>)}
                  </div>
                  <div><p className="mb-2 text-[10px] font-bold uppercase tracking-[0.18em] text-slate-600">Or jump right in</p><div className="grid gap-2">
                    {suggestions.map((q) => (
                      <button
                        key={q}
                        onClick={() => sendMessage(q)}
                        className="group flex min-h-12 items-center justify-between rounded-2xl border border-white/[0.08] bg-white/[0.035] px-4 text-left text-sm text-slate-300 transition hover:border-white/15 hover:bg-white/[0.065] hover:text-white cursor-pointer"
                      >
                        {q}<span className="text-slate-600 transition group-hover:translate-x-0.5 group-hover:text-slate-300">→</span>
                      </button>
                    ))}
                  </div></div>
                </div>
              )}

              {messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
                >
                  <div
                    className={`${msg.billCards?.length ? (fullScreen ? "max-w-[96%]" : "max-w-[95%]") : "max-w-[85%]"} rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed ${
                      msg.role === "user"
                        ? "bg-gradient-to-br from-[#3f454f] to-[#292d33] text-slate-100 rounded-br-md shadow-lg shadow-black/10"
                        : "border border-white/[0.07] bg-white/[0.055] text-slate-200 rounded-bl-md"
                    }`}
                  >
                    {msg.loading ? (
                      <div className="flex items-center gap-1.5 py-1">
                        <div className="w-1.5 h-1.5 rounded-full bg-white/40 animate-bounce" style={{ animationDelay: "0ms" }} />
                        <div className="w-1.5 h-1.5 rounded-full bg-white/40 animate-bounce" style={{ animationDelay: "150ms" }} />
                        <div className="w-1.5 h-1.5 rounded-full bg-white/40 animate-bounce" style={{ animationDelay: "300ms" }} />
                      </div>
                    ) : (
                      <>
                        <p className="whitespace-pre-wrap">{msg.text}</p>
                        {msg.billCards && msg.billCards.length > 0 && (
                          <GuideBillCards
                            cards={msg.billCards}
                            fullScreen={fullScreen}
                            onNavigate={(path, label) => handleAction({
                              type: "navigate",
                              path,
                              label,
                            })}
                          />
                        )}
                        {msg.action && msg.action.type === "navigate" && msg.action.path && (
                          <button
                            onClick={() => handleAction(msg.action!)}
                            className="mt-2 flex items-center gap-1.5 text-xs font-semibold text-slate-400 transition-colors hover:text-slate-200 cursor-pointer"
                          >
                            <svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                              <path d="M5 12h14" />
                              <path d="m12 5 7 7-7 7" />
                            </svg>
                            {msg.action.label || "Open page"}
                          </button>
                        )}
                        {relatedLinksForMessage(msg).length > 0 && (
                          <div className="mt-3 border-t border-white/[0.07] pt-2">
                            <span className="text-[10px] font-bold uppercase tracking-[0.16em] text-slate-600">Related on WeThePeople</span>
                            <div className="mt-1.5 flex flex-wrap gap-1.5">
                              {relatedLinksForMessage(msg).map((link) => (
                                <button
                                  key={link.path}
                                  onClick={() => handleAction({ type: "navigate", path: link.path, label: link.label })}
                                  className="rounded-full border border-sky-400/20 bg-sky-400/[0.07] px-2.5 py-1.5 text-[11px] font-medium text-sky-200 transition hover:border-sky-300/40 hover:bg-sky-400/[0.12]"
                                >
                                  {link.label}
                                </button>
                              ))}
                            </div>
                          </div>
                        )}
                        {msg.sources && msg.sources.length > 0 && (
                          <div className="mt-3 border-t border-white/[0.07] pt-2">
                            <span className="text-[10px] font-bold uppercase tracking-[0.16em] text-slate-600">Sources</span>
                            <div className="mt-1.5 flex flex-wrap gap-1.5">
                              {msg.sources.map((source) => (
                                <a
                                  key={source.url}
                                  href={source.url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="rounded-full border border-white/[0.09] bg-white/[0.04] px-2 py-1 text-[11px] text-slate-400 transition hover:border-white/20 hover:text-slate-200"
                                >
                                  {source.label}
                                </a>
                              ))}
                            </div>
                          </div>
                        )}
                        {msg.suggestions && msg.suggestions.length > 0 && (
                          <div className="mt-3 grid gap-1.5">
                            {msg.suggestions.map((suggestion) => (
                              <button
                                key={suggestion}
                                onClick={() => sendMessage(suggestion)}
                                disabled={sending}
                                className="rounded-xl border border-white/[0.08] bg-white/[0.035] px-3 py-2 text-left text-xs text-slate-400 transition hover:border-white/15 hover:bg-white/[0.06] hover:text-slate-200 disabled:opacity-50"
                              >
                                {suggestion}
                              </button>
                            ))}
                          </div>
                        )}
                      </>
                    )}
                  </div>
                </div>
              ))}
              <div ref={messagesEndRef} />
            </div>

            {/* Input area */}
            <div className="shrink-0 border-t border-white/[0.08] bg-white/[0.02] px-3 py-3">
              <div className="flex items-center gap-2">
                <input
                  ref={inputRef}
                  type="text"
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={handleKeyDown}
                  placeholder="Ask about voting, people, or money…"
                  disabled={sending}
                  className="flex-1 rounded-2xl border border-white/[0.09] bg-white/[0.055] px-4 py-3 text-sm text-white
                             placeholder:text-white/30 outline-none focus:border-white/20 focus:ring-4 focus:ring-white/[0.04]
                             disabled:opacity-50 transition-all"
                />
                <button
                  onClick={() => sendMessage(input)}
                  disabled={!input.trim() || sending}
                  className="rounded-2xl bg-gradient-to-br from-[#555d68] to-[#343940] p-3 hover:brightness-110 disabled:bg-none disabled:bg-white/[0.06] disabled:text-white/20
                             text-white transition-colors cursor-pointer disabled:cursor-not-allowed shrink-0"
                  aria-label="Send message"
                >
                  <svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="m5 12 7-7 7 7" />
                    <path d="M12 19V5" />
                  </svg>
                </button>
              </div>
              {remaining !== null && (
                <p className="mt-1.5 text-[11px] text-white/25 text-center">
                  {remaining} AI question{remaining !== 1 ? "s" : ""} remaining today
                </p>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}
