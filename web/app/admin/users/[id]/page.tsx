"use client";
/**
 * Frontend (web) · /admin/users/[id] - one person's profile, for admins only (8 Dec 2026).
 *
 * What the admin sees:
 *   - who: name, phone number, role, status, when they joined, when the phone was confirmed, last login
 *   - NID: only the LAST 4 DIGITS and when it was added (SafeZone never keeps the full NID, only a scrambled copy)
 *   - every report they made (newest first): theft, time, place, status, the GD details and the GD copy photos
 *     (click a photo to see it big)
 *   - a message box: the message goes to the person's SafeZone inbox (shown on "My reports") and as a
 *     browser notification; "Also send by SMS" texts it to their confirmed number
 *   - the messages sent before, and whether the person has read them
 *
 * Data: GET /api/v1/admin/users/{id}/profile, POST /api/v1/admin/users/{id}/messages (admin/profile.py).
 * Photo: a dark Dhaka street at night - Sabbir Ahamed (@ureca), Unsplash (credited in the footer).
 */
import Image from "next/image";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { ArrowLeft, CalendarClock, FileText, IdCard, LoaderCircle, Lock, MapPin, MessageSquare, Phone, Send, ShieldCheck, X } from "lucide-react";
import street from "@/public/images/crime-dark-street-walk.jpg";
import { useAuth } from "@/components/AuthProvider";
import { usePrefs } from "@/components/PreferencesProvider";
import { api, ApiError } from "@/lib/api";
import { areaName } from "@/lib/areas";
import type { TextKey } from "@/lib/i18n";
import { STATUS_LOOK, dhakaTime, type ReportStatus } from "@/lib/reports";

type Area = { name_en: string; name_bn: string } | null;
type ProfileReport = {
  id: string; status: ReportStatus; theft_en: string; theft_bn: string; occurred_at: string; submitted_at: string;
  thana: Area; ward: Area; landmark: string; description: string; stolen_items: string;
  gd: { type: string; number: string; date: string | null; police_station: string };
  gd_copies: { id: string; url: string }[]; item_photos: number; reason: string; alert_sent: boolean;
};
type Message = { id: string; text: string; created_at: string; read_at: string | null; sms: string; from: string };
type Profile = {
  user: {
    id: string; name_en: string; name_bn: string; phone: string; role: "victim" | "verifier" | "admin"; status: string;
    created_at: string; phone_verified_at: string | null; last_login_at: string | null; ban_reason: string;
    nid: { added: boolean; last4: string; added_at: string | null }; sms_areas: number; notifications_on: boolean;
  };
  report_counts: Record<string, number>;
  reports: ProfileReport[];
  messages: Message[];
};

const ROLE_LABEL: Record<Profile["user"]["role"], TextKey> = { victim: "usr_role_victim", verifier: "adm_role_verifier", admin: "adm_role_admin" };
const SMS_LABEL: Record<string, TextKey> = {
  sent: "prof_sms_sent", failed: "prof_sms_failed", no_number: "prof_sms_no_number", not_set_up: "prof_sms_not_set_up",
};

// The page reads [id] from the address (useParams), so Next.js 16 wants it inside <Suspense>
export default function UserProfilePage() {
  return (
    <Suspense fallback={<Spinner />}>
      <Profile />
    </Suspense>
  );
}

function Profile() {
  const { t, lang } = usePrefs();
  const { user, loading } = useAuth();
  const { id } = useParams<{ id: string }>();
  const [data, setData] = useState<Profile | null>(null);
  const [problem, setProblem] = useState("");
  const isAdmin = user?.role === "admin";

  const load = useCallback(() => {
    api<Profile>(`/admin/users/${id}/profile`).then(setData).catch((e: ApiError) => setProblem(e.message));
  }, [id]);
  useEffect(() => { if (isAdmin) load(); }, [isAdmin, load]);

  const person = data?.user;
  return (
    <>
      <section data-photo-hero className="relative -mt-16 h-[30svh] min-h-[250px] overflow-hidden bg-black">
        <Image src={street} alt="A person walking down a dark Dhaka street at night" fill preload placeholder="blur"
               sizes="100vw" className="drift object-cover" />
        <div className="absolute inset-0 bg-gradient-to-b from-black/60 via-black/35 to-bg" />
        <div className="rise relative mx-auto flex h-full max-w-5xl flex-col justify-end px-4 pb-8 text-white">
          <p className="mb-2 inline-flex w-fit items-center gap-1.5 rounded-full bg-white/15 px-3 py-1 text-xs backdrop-blur-md">
            <Lock size={13} aria-hidden /> {t("prof_admin_only")}
          </p>
          <h1 className="text-3xl font-semibold md:text-4xl">
            {person ? (lang === "bn" && person.name_bn ? person.name_bn : person.name_en) : t("prof_title")}
          </h1>
        </div>
      </section>

      <section className="mx-auto mt-6 max-w-5xl px-4 pb-16">
        <Link href="/admin?tab=users" className="mb-4 inline-flex items-center gap-1.5 text-sm text-ink-soft hover:text-ink">
          <ArrowLeft size={15} aria-hidden /> {t("prof_back")}
        </Link>
        {loading ? <Spinner /> : !isAdmin ? (
          <div className="soft-shadow rounded-[1.75rem] bg-surface p-8 text-center text-ink">{t("adm_admins_only")}</div>
        ) : !data || !person ? (problem ? <p role="alert" className="rounded-2xl bg-red-50 p-4 text-sm text-red-800">{problem}</p> : <Spinner />) : (
          <div className="grid gap-5 lg:grid-cols-[1fr_1.4fr]">
            <div className="space-y-5">
              <Card title={t("prof_details")}>
                <div className="mb-3 flex flex-wrap gap-2">
                  <span className="rounded-full bg-bg-soft px-2.5 py-0.5 text-xs text-ink">{t(ROLE_LABEL[person.role])}</span>
                  <span className={`rounded-full px-2.5 py-0.5 text-xs ${person.status === "active" ? "bg-emerald-100 text-emerald-900"
                    : person.status === "suspended" ? "bg-red-100 text-red-900" : "bg-amber-100 text-amber-900"}`}>
                    {t(person.status === "active" ? "adm_active" : person.status === "suspended" ? "usr_banned" : "usr_pending")}
                  </span>
                </div>
                <dl className="space-y-2.5 text-sm">
                  <Row icon={<Phone size={15} />} label={t("prof_phone")}>
                    <a href={`tel:${person.phone}`} className="text-primary hover:underline">{person.phone}</a>
                    <span className="ml-1.5 text-xs text-ink-soft">
                      {person.phone_verified_at ? t("prof_confirmed").replace("{date}", dhakaTime(person.phone_verified_at, lang, false)) : t("prof_not_confirmed")}
                    </span>
                  </Row>
                  <Row icon={<CalendarClock size={15} />} label={t("prof_joined")}>{dhakaTime(person.created_at, lang)}</Row>
                  <Row icon={<CalendarClock size={15} />} label={t("prof_last_login")}>
                    {person.last_login_at ? dhakaTime(person.last_login_at, lang) : t("prof_never")}
                  </Row>
                  <Row icon={<MessageSquare size={15} />} label={t("prof_alerts")}>
                    {[person.notifications_on ? t("prof_notifications_on") : "", person.sms_areas ? t("prof_sms_areas").replace("{n}", String(person.sms_areas)) : ""]
                      .filter(Boolean).join(" · ") || t("prof_none")}
                  </Row>
                  {person.ban_reason && <p className="rounded-2xl bg-red-50 px-3 py-2 text-xs text-red-800">{t("usr_banned_reason").replace("{reason}", person.ban_reason)}</p>}
                </dl>
              </Card>

              <Card title={t("prof_nid")}>
                {person.nid.added ? (
                  <>
                    <p className="flex items-center gap-2 text-lg font-semibold tracking-widest text-ink">
                      <IdCard size={20} className="text-primary" aria-hidden /> •••• •••• {person.nid.last4}
                    </p>
                    {person.nid.added_at && <p className="mt-1 text-xs text-ink-soft">{t("prof_nid_added").replace("{date}", dhakaTime(person.nid.added_at, lang))}</p>}
                  </>
                ) : <p className="text-sm text-ink-soft">{t("prof_nid_none")}</p>}
                <p className="mt-3 flex gap-1.5 text-xs text-ink-soft"><ShieldCheck size={14} className="shrink-0" aria-hidden /> {t("prof_nid_note")}</p>
              </Card>

              <MessageBox userId={person.id} name={person.name_en} confirmed={!!person.phone_verified_at} messages={data.messages} onSent={load} />
            </div>

            <Card title={`${t("prof_reports")} (${data.reports.length})`}>
              {data.reports.length > 0 && (
                <div className="mb-4 flex flex-wrap gap-2">
                  {Object.entries(data.report_counts).map(([status, n]) => (
                    <span key={status} className={`rounded-full px-2.5 py-0.5 text-xs ${STATUS_LOOK[status as ReportStatus]?.pill ?? "bg-bg-soft"}`}>
                      {t(STATUS_LOOK[status as ReportStatus]?.label ?? "prof_none")}: {n}
                    </span>
                  ))}
                </div>
              )}
              {data.reports.length === 0 ? <p className="text-sm text-ink-soft">{t("prof_no_reports")}</p> : (
                <ul className="space-y-3">{data.reports.map((r) => <ReportItem key={r.id} report={r} />)}</ul>
              )}
            </Card>
          </div>
        )}
      </section>
    </>
  );
}

function ReportItem({ report: r }: { report: ProfileReport }) {
  const { t, lang } = usePrefs();
  const [big, setBig] = useState<string | null>(null);
  const look = STATUS_LOOK[r.status];
  const place = [r.landmark, r.ward ? areaName(r.ward, lang) : "", r.thana ? areaName(r.thana, lang) : ""].filter(Boolean).join(", ");
  return (
    <li className="rounded-2xl border border-line p-4">
      <div className="flex flex-wrap items-center gap-2">
        <p className="font-medium text-ink">{lang === "bn" ? r.theft_bn : r.theft_en}</p>
        <span className={`rounded-full px-2.5 py-0.5 text-xs ${look.pill}`}>{t(look.label)}</span>
        {r.alert_sent && r.status !== "ALERTED" && <span className="rounded-full bg-red-100 px-2.5 py-0.5 text-xs text-red-900">{t("prof_alert_sent")}</span>}
        <Link href={`/review/${r.id}`} className="ml-auto text-xs font-medium text-primary hover:underline">{t("prof_open_report")}</Link>
      </div>
      <p className="mt-1.5 flex items-start gap-1.5 text-xs text-ink-soft"><MapPin size={13} className="mt-0.5 shrink-0" aria-hidden /> {place || "—"}</p>
      <p className="mt-0.5 flex items-start gap-1.5 text-xs text-ink-soft"><CalendarClock size={13} className="mt-0.5 shrink-0" aria-hidden />
        {t("prof_happened").replace("{date}", dhakaTime(r.occurred_at, lang))} · {t("prof_reported").replace("{date}", dhakaTime(r.submitted_at, lang))}
      </p>
      {r.stolen_items && <p className="mt-1 text-xs text-ink">{t("prof_stolen")}: {r.stolen_items}</p>}
      {r.description && <p className="mt-1 line-clamp-3 text-xs text-ink-soft">“{r.description}”</p>}
      <div className="mt-3 rounded-xl bg-bg-soft px-3 py-2 text-xs text-ink">
        <p className="flex items-center gap-1.5 font-medium"><FileText size={13} aria-hidden /> {r.gd.type} {r.gd.number || "—"}</p>
        <p className="mt-0.5 text-ink-soft">
          {[r.gd.police_station, r.gd.date ? dhakaTime(r.gd.date, lang, false) : ""].filter(Boolean).join(" · ") || t("prof_no_gd")}
        </p>
      </div>
      {r.gd_copies.length > 0 ? (
        <div className="mt-3 flex flex-wrap gap-2">
          {r.gd_copies.map((p) => (
            <button key={p.id} onClick={() => setBig(p.url)} title={t("photo_gd_short")}
                    className="relative size-24 overflow-hidden rounded-xl bg-bg-soft ring-1 ring-line">
              {/* eslint-disable-next-line @next/next/no-img-element -- private photo served by our backend */}
              <img src={p.url} alt={t("photo_gd_short")} className="size-full object-cover transition hover:scale-105" />
              <span className="absolute inset-x-0 bottom-0 bg-black/60 py-0.5 text-center text-[10px] text-white">{t("photo_gd_short")}</span>
            </button>
          ))}
        </div>
      ) : <p className="mt-2 text-xs text-ink-soft">{t("prof_no_gd_copy")}</p>}
      {r.reason && <p className="mt-2 text-xs text-red-700">{r.reason}</p>}
      {big && (
        <div role="dialog" aria-modal="true" onClick={() => setBig(null)}
             className="fixed inset-0 z-50 grid place-items-center bg-black/80 p-4">
          <button onClick={() => setBig(null)} aria-label={t("prof_close")} className="absolute top-4 right-4 rounded-full bg-white/15 p-2 text-white">
            <X size={20} />
          </button>
          {/* eslint-disable-next-line @next/next/no-img-element -- private photo served by our backend */}
          <img src={big} alt={t("photo_gd_short")} className="max-h-[88vh] max-w-full rounded-2xl shadow-2xl" />
        </div>
      )}
    </li>
  );
}

function MessageBox({ userId, name, confirmed, messages, onSent }: {
  userId: string; name: string; confirmed: boolean; messages: Message[]; onSent: () => void;
}) {
  const { t, lang } = usePrefs();
  const [text, setText] = useState("");
  const [sms, setSms] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState("");

  async function send() {
    setBusy(true);
    setProblem("");
    setNote("");
    try {
      const sent = await api<Message>(`/admin/users/${userId}/messages`, { method: "POST", body: { text, sms } });
      setText("");
      setNote(t("prof_msg_done").replace("{name}", name) + (sent.sms !== "off" ? ` ${t(SMS_LABEL[sent.sms] ?? "prof_sms_failed")}` : ""));
      onSent();
    } catch (e) {
      setProblem((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title={t("prof_message")}>
      <label htmlFor="msg" className="sr-only">{t("prof_message")}</label>
      <textarea id="msg" rows={3} maxLength={500} value={text} onChange={(e) => setText(e.target.value)} placeholder={t("prof_msg_hint")}
                className="w-full rounded-2xl border border-line bg-bg px-4 py-3 text-sm text-ink focus:border-primary focus:outline-none" />
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
        <label className={`inline-flex items-center gap-2 text-xs ${confirmed ? "text-ink" : "text-ink-soft"}`}>
          <input type="checkbox" checked={sms && confirmed} disabled={!confirmed} onChange={(e) => setSms(e.target.checked)} />
          {confirmed ? t("prof_msg_sms") : t("prof_msg_sms_off")}
        </label>
        <span className="text-xs text-ink-soft">{text.length}/500</span>
      </div>
      {problem && <p role="alert" className="mt-2 rounded-2xl bg-red-50 px-3 py-2 text-xs text-red-800">{problem}</p>}
      {note && <p role="status" className="mt-2 rounded-2xl bg-emerald-50 px-3 py-2 text-xs text-emerald-900">{note}</p>}
      <button onClick={send} disabled={busy || !text.trim()}
              className="mt-3 inline-flex w-full items-center justify-center gap-2 rounded-full bg-primary px-5 py-2.5 text-sm font-semibold text-on-primary shadow transition hover:opacity-90 disabled:opacity-40">
        {busy ? <LoaderCircle size={16} className="animate-spin" aria-hidden /> : <Send size={16} aria-hidden />} {t("prof_msg_send")}
      </button>
      <p className="mt-2 text-xs text-ink-soft">{t("prof_msg_where")}</p>

      {messages.length > 0 && (
        <ul className="mt-4 space-y-2 border-t border-line pt-4">
          {messages.map((m) => (
            <li key={m.id} className="rounded-2xl bg-bg-soft px-3 py-2 text-xs">
              <p className="text-ink">{m.text}</p>
              <p className="mt-1 text-ink-soft">
                {m.from} · {dhakaTime(m.created_at, lang)} · {m.read_at ? t("prof_msg_read") : t("prof_msg_unread")}
                {m.sms !== "off" && <> · {t(SMS_LABEL[m.sms] ?? "prof_sms_failed")}</>}
              </p>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function Card({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rise soft-shadow rounded-[1.5rem] bg-surface p-5">
      <h2 className="mb-3 text-sm font-semibold tracking-wide text-ink-soft uppercase">{title}</h2>
      {children}
    </section>
  );
}

function Row({ icon, label, children }: { icon: React.ReactNode; label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-start gap-2">
      <span className="mt-0.5 text-ink-soft" aria-hidden>{icon}</span>
      <div><dt className="text-xs text-ink-soft">{label}</dt><dd className="text-ink">{children}</dd></div>
    </div>
  );
}

function Spinner() {
  return <div className="grid h-40 place-items-center"><LoaderCircle className="animate-spin text-ink-soft" /></div>;
}
