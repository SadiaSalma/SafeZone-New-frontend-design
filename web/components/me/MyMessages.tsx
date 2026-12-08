"use client";
/**
 * Frontend (web) · MyMessages.tsx - "Messages from SafeZone" on My reports (8 Dec 2026).
 *
 * Messages an admin sent to this person (admin/profile.py). Shown newest first; new ones are highlighted
 * and marked as read a moment after they were shown. Nothing is shown when there are no messages.
 *
 * Data: GET /api/v1/me/messages, POST /api/v1/me/messages/read.
 */
import { useEffect, useState } from "react";
import { MessageSquare } from "lucide-react";
import { usePrefs } from "@/components/PreferencesProvider";
import { api } from "@/lib/api";
import { dhakaTime } from "@/lib/reports";

type Message = { id: string; text: string; created_at: string; read_at: string | null };

export function MyMessages() {
  const { t, lang } = usePrefs();
  const [messages, setMessages] = useState<Message[]>([]);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    api<{ messages: Message[]; unread: number }>("/me/messages")
      .then((inbox) => {
        setMessages(inbox.messages);
        if (inbox.unread) timer = setTimeout(() => api("/me/messages/read", { method: "POST", body: {} }).catch(() => {}), 3000);
      })
      .catch(() => {}); // messages are extra: the reports still show if this fails
    return () => clearTimeout(timer);
  }, []);

  if (!messages.length) return null;
  return (
    <section className="rise soft-shadow rounded-[1.75rem] bg-surface p-5">
      <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold tracking-wide text-ink-soft uppercase">
        <MessageSquare size={16} aria-hidden /> {t("msg_title")}
      </h2>
      <ul className="space-y-2">
        {messages.map((m) => (
          <li key={m.id} className={`rounded-2xl px-4 py-3 text-sm ${m.read_at ? "bg-bg-soft" : "bg-primary/10 ring-1 ring-primary/40"}`}>
            <p className="text-ink">{m.text}</p>
            <p className="mt-1 text-xs text-ink-soft">
              {t("msg_from")} · {dhakaTime(m.created_at, lang)}
              {!m.read_at && <span className="ml-2 rounded-full bg-primary px-2 py-0.5 text-[10px] font-semibold text-on-primary">{t("msg_new")}</span>}
            </p>
          </li>
        ))}
      </ul>
    </section>
  );
}
