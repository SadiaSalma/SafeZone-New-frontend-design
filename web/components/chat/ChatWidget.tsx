"use client";
/**
 * Frontend (web) · ChatWidget.tsx - the AI help chat: a round button in the corner (above the colour-theme button)
 * that opens a small chat panel. Answers come from Google Gemini through OUR backend (POST /api/v1/chat),
 * so the Google key never reaches the browser.
 *
 * Privacy: the chat lives only in this component's memory (closing the tab forgets it; nothing is saved
 * on the server). The backend removes phone / NID / GD numbers before anything is sent to Google.
 * Safety: a "Call 999" link is always visible at the top of the panel.
 */
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { Bot, MessageCircle, Phone, RotateCcw, SendHorizontal, X } from "lucide-react";
import { usePrefs } from "@/components/PreferencesProvider";
import { api, ApiError } from "@/lib/api";
import type { TextKey } from "@/lib/i18n";

type Message = { role: "user" | "model"; text: string; removed?: boolean; error?: boolean };

const SUGGESTIONS: TextKey[] = ["chat_s1", "chat_s2", "chat_s3", "chat_s4"];
// Our backend's error codes -> the text shown in the visitor's language
const ERRORS: Record<string, TextKey> = {
  chat_busy: "chat_err_busy",
  too_many_requests: "chat_err_limit",
  chat_failed: "chat_err_failed",
  chat_no_answer: "chat_err_no_answer",
  chat_not_configured: "chat_off",
  network: "chat_err_network",
  backend_unreachable: "chat_err_network",
};

export function ChatWidget() {
  const { t, lang } = usePrefs();
  const [open, setOpen] = useState(false);
  const [enabled, setEnabled] = useState<boolean | null>(null); // null = not asked yet
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // Ask the backend once, when the panel is first opened, whether the chat is switched on
  useEffect(() => {
    if (!open || enabled !== null) return;
    let current = true;
    api<{ enabled: boolean }>("/chat/status")
      .then((d) => current && setEnabled(d.enabled))
      .catch(() => current && setEnabled(false));
    return () => { current = false; };
  }, [open, enabled]);

  // Keep the newest message in view, and put the cursor in the box when the panel opens
  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, busy]);
  useEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open]);

  async function send(text: string) {
    const question = text.trim();
    if (!question || busy) return;
    // Only real questions and answers go back to the backend as "history" (not error notes), last 10 at most
    const history = messages.filter((m) => !m.error).slice(-10).map(({ role, text }) => ({ role, text }));
    setMessages((m) => [...m, { role: "user", text: question }]);
    setDraft("");
    setBusy(true);
    try {
      const answer = await api<{ reply: string; removed: string[] }>("/chat", {
        method: "POST",
        body: { message: question, history, lang },
      });
      setMessages((m) => {
        const copy = [...m];
        if (answer.removed.length) copy[copy.length - 1] = { ...copy[copy.length - 1], removed: true };
        return [...copy, { role: "model", text: answer.reply }];
      });
    } catch (e) {
      const code = e instanceof ApiError ? e.code : "network";
      if (code === "chat_not_configured") setEnabled(false);
      setMessages((m) => [...m, { role: "model", text: t(ERRORS[code] ?? "chat_err_failed"), error: true }]);
    } finally {
      setBusy(false);
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    send(draft);
  }

  // Enter sends, Shift+Enter makes a new line
  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      send(draft);
    }
  }

  return (
    <div className="fixed right-4 bottom-44 z-50 md:bottom-22">
      {open && (
        <section
          aria-label={t("chat_title")}
          className="soft-shadow rise absolute right-0 bottom-16 flex h-[min(34rem,calc(100dvh-20rem))] w-[min(23rem,calc(100vw-2rem))] flex-col overflow-hidden rounded-2xl border border-line bg-surface md:h-[min(34rem,calc(100dvh-14.5rem))]"
        >
          {/* Title bar */}
          <header className="flex items-center gap-2 bg-primary px-4 py-3 text-on-primary">
            <Bot size={20} aria-hidden />
            <h2 className="flex-1 font-semibold">{t("chat_title")}</h2>
            <span className="rounded-full bg-on-primary/20 px-2 py-0.5 text-[10px] font-semibold tracking-wide">{t("chat_ai")}</span>
            {messages.length > 0 && (
              <button type="button" onClick={() => setMessages([])} title={t("chat_new")} aria-label={t("chat_new")}
                      className="grid size-8 place-items-center rounded-full hover:bg-on-primary/15">
                <RotateCcw size={16} />
              </button>
            )}
            <button type="button" onClick={() => setOpen(false)} aria-label={t("close")}
                    className="grid size-8 place-items-center rounded-full hover:bg-on-primary/15">
              <X size={18} />
            </button>
          </header>

          {/* Emergency line, always visible */}
          <a href="tel:999" className="flex items-center justify-center gap-2 bg-red-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-red-700">
            <Phone size={14} aria-hidden /> {t("chat_emergency")}
          </a>

          {/* Messages */}
          <div ref={listRef} className="flex-1 space-y-3 overflow-y-auto px-4 py-3" aria-live="polite">
            <Bubble role="model">{t("chat_intro")}</Bubble>
            {enabled === false && messages.length === 0 && <Bubble role="model" error>{t("chat_off")}</Bubble>}

            {messages.length === 0 && enabled !== false && (
              <ul className="flex flex-wrap gap-2 pt-1">
                {SUGGESTIONS.map((key) => (
                  <li key={key}>
                    <button type="button" onClick={() => send(t(key))} disabled={busy || enabled === null}
                            className="rounded-full border border-line bg-bg px-3 py-1.5 text-left text-xs text-ink transition-colors hover:border-primary disabled:opacity-50">
                      {t(key)}
                    </button>
                  </li>
                ))}
              </ul>
            )}

            {messages.map((m, i) => (
              <div key={i}>
                <Bubble role={m.role} error={m.error}>{m.role === "model" && !m.error ? <Formatted text={m.text} /> : m.text}</Bubble>
                {m.removed && <p className="mt-1 text-right text-[11px] text-ink-soft">{t("chat_removed")}</p>}
              </div>
            ))}
            {busy && <Bubble role="model"><span className="animate-pulse">{t("chat_thinking")}</span></Bubble>}
          </div>

          {/* Notes + the box to type in */}
          <form onSubmit={onSubmit} className="border-t border-line bg-bg-soft px-3 pt-2 pb-3">
            <p className="mb-2 text-[11px] leading-snug text-ink-soft">{t("chat_private")} {t("chat_note")}</p>
            <div className="flex items-end gap-2">
              <textarea
                ref={inputRef}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={onKeyDown}
                rows={1}
                maxLength={1000}
                placeholder={t("chat_placeholder")}
                aria-label={t("chat_placeholder")}
                disabled={enabled === false}
                className="max-h-28 min-h-10 flex-1 resize-none rounded-xl border border-line bg-surface px-3 py-2 text-sm text-ink outline-none focus:border-primary disabled:opacity-60"
              />
              <button type="submit" disabled={busy || !draft.trim() || enabled === false} aria-label={t("chat_send")}
                      className="grid size-10 shrink-0 place-items-center rounded-xl bg-primary text-on-primary transition-opacity disabled:opacity-40">
                <SendHorizontal size={18} />
              </button>
            </div>
          </form>
        </section>
      )}

      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-label={open ? t("close") : t("chat_open")}
        title={open ? undefined : t("chat_open")}
        aria-expanded={open}
        className="soft-shadow ml-auto grid size-12 place-items-center rounded-full bg-primary text-on-primary transition-transform hover:scale-105"
      >
        {open ? <X size={20} /> : <MessageCircle size={22} />}
      </button>
    </div>
  );
}

function Bubble({ role, error, children }: { role: "user" | "model"; error?: boolean; children: ReactNode }) {
  const mine = role === "user";
  return (
    <div className={`flex ${mine ? "justify-end" : "justify-start"}`}>
      <div
        className={`max-w-[85%] rounded-2xl px-3 py-2 text-sm leading-relaxed break-words whitespace-pre-line ${
          mine ? "rounded-br-md bg-primary text-on-primary"
            : error ? "rounded-bl-md border border-red-300 bg-red-50 text-red-900"
            : "rounded-bl-md bg-bg text-ink"
        }`}
      >
        {children}
      </div>
    </div>
  );
}

/**
 * Gemini writes a little Markdown: "**bold**", "[text](https://...)" links and lists with "* " or "- ".
 * Show those nicely, nothing else. Only https:// links become clickable (they open in a new tab).
 */
const INLINE = /\*\*(.+?)\*\*|\[([^\]]+)\]\((https:\/\/[^)\s]+)\)|(https:\/\/[^\s)]+)/g;

function inline(body: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  for (const m of body.matchAll(INLINE)) {
    out.push(body.slice(last, m.index));
    const href = m[3] ?? m[4];
    out.push(m[1] !== undefined ? <strong key={m.index}>{m[1]}</strong> : (
      <a key={m.index} href={href} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">
        {m[2] ?? href}
      </a>
    ));
    last = m.index + m[0].length;
  }
  out.push(body.slice(last));
  return out;
}

function Formatted({ text }: { text: string }) {
  return text.split("\n").map((line, i) => {
    if (!line.trim()) return <span key={i} className="block h-2" />; // an empty line = a small gap
    const item = /^\s*([*-]|\d+\.)\s+/.exec(line);
    const body = item ? line.slice(item[0].length) : line;
    const parts = inline(body);
    return (
      <span key={i} className={item ? "block pl-4 -indent-3" : "block"}>
        {item && (/\d/.test(item[1]) ? `${item[1]} ` : "• ")}
        {parts}
      </span>
    );
  });
}
