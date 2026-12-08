"use client";
/**
 * Frontend (web) · ReportsPanel.tsx - the admin's "Reports" tab: every report, whatever its status.
 *
 *  - search (landmark, description, GD number) and filter by status and theft type
 *  - Add a report: an admin enters a theft told to the police or the helpline. It is verified at once;
 *    tick "warn people nearby" to send its alert too. The GD is optional here.
 *  - Edit: fix the theft type, time, landmark, description or stolen items
 *  - Remove as fake: off the public map, its alert taken down, GD freed; the reporter can be banned too
 *  - Delete: the report and everything attached to it, for good (type DELETE to confirm)
 *  - Bulk: tick several reports (or "select all on this page") and remove them as fake or delete them at once.
 *    Reports that can't be changed (e.g. already removed) are skipped and counted in the message.
 * Monthly crime figures per thana stay on their own page (/admin/crime).
 * Data: /api/v1/admin/reports (+ /reports/options for the theft types and police stations).
 */
import dynamic from "next/dynamic";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, LoaderCircle, Plus, Search, X } from "lucide-react";
import { usePrefs } from "@/components/PreferencesProvider";
import { ConfirmDialog, FIELD } from "@/components/admin/ConfirmDialog";
import { SendAlertDialog } from "@/components/admin/SendAlertDialog";
import type { Spot } from "@/components/map/LocationPicker";
import { api, ApiError } from "@/lib/api";
import type { TextKey } from "@/lib/i18n";
import { dhakaTime, STATUS_LOOK, type Named, type ReportOptions, type ReportStatus } from "@/lib/reports";

// Leaflet needs the browser's "window", so the map is loaded only in the browser
const LocationPicker = dynamic(() => import("@/components/map/LocationPicker"), {
  ssr: false,
  loading: () => <div className="grid h-[300px] place-items-center rounded-[1.5rem] bg-bg-soft"><LoaderCircle className="animate-spin text-ink-soft" /></div>,
});

type Row = { id: string; status: ReportStatus; theft_type: string; occurred_at: string; submitted_at: string;
  thana: { name_en?: string; name_bn?: string }; landmark: string; description: string; stolen_items: string; gd_number: string;
  risk: string; source: "admin" | "victim"; reporter: { id: string; name_en: string; status: string } | null;
  removed_as_fake: boolean; reject_reason: string; is_demo: boolean;
  alert: string | null }; // the alert's status ("queued", "sent", "failed"), or null when none was sent
type Page = { page: number; per_page: number; total: number; reports: Row[] };
type Action = { kind: "remove" | "delete"; reports: Row[] };
type BulkAnswer = { done: string[]; skipped: { id: string; reason: string }[]; reporters_banned?: number };

/** "2026-11-20T21:30" in Dhaka time, for <input type="datetime-local"> (Dhaka is always UTC+6). */
function dhakaInput(iso: string) {
  return new Date(new Date(iso).getTime() + 6 * 3600_000).toISOString().slice(0, 16);
}
const withZone = (local: string) => `${local}:00+06:00`;

export function ReportsPanel() {
  const { t, lang } = usePrefs();
  const [options, setOptions] = useState<ReportOptions | null>(null);
  const [status, setStatus] = useState("");
  const [type, setType] = useState("");
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Page | null>(null);
  const [message, setMessage] = useState("");
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [action, setAction] = useState<Action | null>(null);
  const [selected, setSelected] = useState<string[]>([]);

  useEffect(() => { api<ReportOptions>("/reports/options").then(setOptions).catch(() => {}); }, []);
  useEffect(() => {
    const timer = setTimeout(() => { setQuery(text.trim()); setPage(1); }, 300);
    return () => clearTimeout(timer);
  }, [text]);

  const load = useCallback(() => {
    const params = new URLSearchParams({ page: String(page) });
    if (status) params.set("status", status);
    if (type) params.set("theft_type", type);
    if (query) params.set("q", query);
    // a new page of results starts with nothing ticked
    api<Page>(`/admin/reports?${params}`).then((d) => { setData(d); setSelected([]); }).catch((e: ApiError) => setMessage(e.message));
  }, [status, type, query, page]);
  useEffect(() => { load(); }, [load]);

  const name = (n?: Named | { name_en?: string; name_bn?: string }) => (n ? (lang === "bn" && n.name_bn ? n.name_bn : n.name_en ?? "") : "");
  const typeName = (code: string) => name(options?.theft_types.find((x) => x.code === code)) || code;
  const pages = data ? Math.max(1, Math.ceil(data.total / data.per_page)) : 1;
  const finish = (text: string) => { setMessage(text); setEditing(null); setAdding(false); setAction(null); load(); };
  const done = (key: TextKey) => finish(t(key));
  const toggle = (id: string) => setSelected((old) => (old.includes(id) ? old.filter((x) => x !== id) : [...old, id]));
  const allTicked = !!data && data.reports.length > 0 && data.reports.every((r) => selected.includes(r.id));
  const picked = data ? data.reports.filter((r) => selected.includes(r.id)) : [];
  // An approved report without an alert (an admin's approval, or added without one): the Send alert window
  // shows the message first, then "Message sent" with how far it reached (SendAlertDialog)
  const [alertFor, setAlertFor] = useState<string | null>(null);

  return (
    <div className="space-y-4">
      {alertFor && <SendAlertDialog reportId={alertFor} onSent={load}
                                    onClose={(queued) => { setAlertFor(null); if (queued) { setMessage(t("rep_done_alert")); load(); } }} />}
      <div className="soft-shadow rounded-[1.75rem] bg-surface p-5">
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <label className="flex min-w-0 flex-1 basis-60 items-center gap-2 rounded-full border border-line bg-bg px-3 py-1.5 text-sm">
            <Search size={15} className="shrink-0 text-ink-soft" aria-hidden />
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder={t("rep_search")} aria-label={t("rep_search")}
                   className="w-full min-w-0 bg-transparent text-ink placeholder:text-ink-soft focus:outline-none" />
          </label>
          <select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} aria-label={t("rep_all_status")}
                  className="rounded-full border border-line bg-bg px-3 py-1.5 text-sm text-ink">
            <option value="">{t("rep_all_status")}</option>
            {Object.entries(STATUS_LOOK).map(([key, look]) => <option key={key} value={key}>{t(look.label)}</option>)}
          </select>
          <select value={type} onChange={(e) => { setType(e.target.value); setPage(1); }} aria-label={t("rep_all_types")}
                  className="rounded-full border border-line bg-bg px-3 py-1.5 text-sm text-ink">
            <option value="">{t("rep_all_types")}</option>
            {options?.theft_types.map((x) => <option key={x.code} value={x.code}>{name(x)}</option>)}
          </select>
          <button onClick={() => setAdding(!adding)}
                  className="inline-flex items-center gap-1.5 rounded-full bg-primary px-4 py-1.5 text-sm font-semibold text-on-primary">
            {adding ? <X size={15} aria-hidden /> : <Plus size={15} aria-hidden />} {t(adding ? "cancel" : "rep_add")}
          </button>
        </div>

        {message && <p role="status" className="mb-3 rounded-xl bg-bg-soft px-3 py-2 text-sm text-ink">{message}</p>}
        {adding && options && <AddReport options={options} onDone={() => done("rep_done_add")} />}

        {!data ? <LoaderCircle className="animate-spin text-ink-soft" /> : data.reports.length === 0 ? (
          <p className="py-6 text-center text-sm text-ink-soft">{t("rep_none")}</p>
        ) : (
          <>
          <div className="flex flex-wrap items-center gap-3 border-b border-line pb-2.5 text-sm">
            <label className="flex items-center gap-2 text-ink-soft">
              <input type="checkbox" checked={allTicked} onChange={() => setSelected(allTicked ? [] : data.reports.map((r) => r.id))}
                     className="size-4 accent-primary" />
              {t("rep_select_page")}
            </label>
            {picked.length > 0 && (
              <div className="ml-auto flex flex-wrap items-center gap-3 rounded-full bg-bg-soft px-4 py-1.5 text-xs font-medium">
                <span className="text-ink">{t("rep_selected").replace("{n}", String(picked.length))}</span>
                {picked.some((r) => r.status !== "REJECTED" && r.status !== "WITHDRAWN") && (
                  <button onClick={() => setAction({ kind: "remove", reports: picked })} className="text-red-700 hover:underline">{t("rep_remove")}</button>
                )}
                <button onClick={() => setAction({ kind: "delete", reports: picked })} className="text-red-700 hover:underline">{t("rep_delete")}</button>
                <button onClick={() => setSelected([])} className="text-ink-soft hover:underline">{t("rep_clear")}</button>
              </div>
            )}
          </div>
          <ul className="divide-y divide-line">
            {data.reports.map((r) => {
              const look = STATUS_LOOK[r.status];
              const live = r.status !== "REJECTED" && r.status !== "WITHDRAWN";
              return (
                <li key={r.id} className={`py-3.5 ${selected.includes(r.id) ? "bg-primary/5" : ""}`}>
                  <div className="flex flex-wrap items-start gap-x-3 gap-y-1.5">
                    <input type="checkbox" checked={selected.includes(r.id)} onChange={() => toggle(r.id)}
                           aria-label={t("rep_select_one")} className="mt-1 size-4 shrink-0 accent-primary" />
                    <div className="min-w-0 flex-1 basis-64">
                      <p className="font-medium text-ink">
                        {typeName(r.theft_type)} <span className="font-normal text-ink-soft">· {name(r.thana)}</span>
                      </p>
                      <p className="text-xs text-ink-soft">
                        {dhakaTime(r.occurred_at, lang)} · {r.gd_number ? t("rep_gd").replace("{n}", r.gd_number) : t("rep_no_gd")}
                        {" · "}{r.source === "admin" ? t("rep_by_admin") : r.reporter ? t("rep_by").replace("{name}", r.reporter.name_en) : t("rep_anonymous")}
                        {r.reporter?.status === "suspended" && <span className="text-red-700"> ({t("usr_banned")})</span>}
                      </p>
                      {(r.landmark || r.description) && (
                        <p className="mt-1 line-clamp-2 text-sm text-ink">{[r.landmark, r.description].filter(Boolean).join(" — ")}</p>
                      )}
                      {r.reject_reason && <p className="mt-1 text-xs text-red-700">{r.reject_reason}</p>}
                    </div>
                    <span className={`rounded-full px-2.5 py-0.5 text-xs ${look.pill}`}>{t(look.label)}</span>
                    {r.removed_as_fake && <span className="rounded-full bg-red-600 px-2.5 py-0.5 text-xs text-white">{t("rep_removed_fake")}</span>}
                    {r.status === "VERIFIED" && !r.alert && (
                      <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs text-amber-900">{t("rep_alert_not_sent")}</span>
                    )}
                  </div>
                  <div className="mt-2 flex flex-wrap gap-3 pl-7 text-xs font-medium">
                    {(r.status === "PENDING_REVIEW" || r.status === "NEEDS_INFO") && (
                      <Link href={`/review/${r.id}`} className="text-primary hover:underline">{t("nav_review")}</Link>
                    )}
                    {r.status === "VERIFIED" && !r.alert && (
                      <button onClick={() => setAlertFor(r.id)} className="text-red-700 hover:underline">{t("send_alert")}</button>
                    )}
                    <button onClick={() => setEditing(editing === r.id ? null : r.id)} className="text-primary hover:underline">{t("rep_edit")}</button>
                    {live && <button onClick={() => setAction({ kind: "remove", reports: [r] })} className="text-red-700 hover:underline">{t("rep_remove")}</button>}
                    <button onClick={() => setAction({ kind: "delete", reports: [r] })} className="text-red-700 hover:underline">{t("rep_delete")}</button>
                  </div>
                  {editing === r.id && options && <EditReport report={r} options={options} onDone={() => done("rep_done_save")} />}
                </li>
              );
            })}
          </ul>
          </>
        )}

        {data && pages > 1 && (
          <div className="mt-3 flex items-center justify-end gap-2 text-sm text-ink-soft">
            <button disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label={t("adm_prev")} className="rounded-full p-1.5 hover:bg-bg-soft disabled:opacity-30"><ChevronLeft size={16} /></button>
            {page} / {pages}
            <button disabled={page >= pages} onClick={() => setPage(page + 1)} aria-label={t("adm_next")} className="rounded-full p-1.5 hover:bg-bg-soft disabled:opacity-30"><ChevronRight size={16} /></button>
          </div>
        )}
      </div>
      <p className="text-xs text-ink-soft">
        {t("rep_figures_hint")} <Link href="/admin/crime" className="text-primary hover:underline">{t("nav_crime_admin")}</Link>
      </p>
      {action && <ActionDialog action={action} onClose={() => setAction(null)} onDone={finish} />}
    </div>
  );
}

// ---------------------------------------------------------------- the shared fields (type, time, texts)
type Texts = { theft_type: string; occurred_local: string; landmark: string; description: string; stolen_items: string };

function TextFields({ form, set, options, problems }: {
  form: Texts; set: (change: Partial<Texts>) => void; options: ReportOptions; problems: Record<string, string>;
}) {
  const { t, lang } = usePrefs();
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <label className="text-xs text-ink-soft">
        {t("report_what_type")}
        <select value={form.theft_type} onChange={(e) => set({ theft_type: e.target.value })} className={FIELD}>
          {options.theft_types.map((x) => <option key={x.code} value={x.code}>{lang === "bn" ? x.name_bn : x.name_en}</option>)}
        </select>
      </label>
      <label className="text-xs text-ink-soft">
        {t("report_when")} ({t("report_when_hint")})
        <input type="datetime-local" value={form.occurred_local} max={dhakaInput(new Date().toISOString())}
               onChange={(e) => set({ occurred_local: e.target.value })} required className={FIELD} />
        {problems.occurred_at && <span className="mt-0.5 block text-xs text-red-600">{problems.occurred_at}</span>}
      </label>
      <label className="text-xs text-ink-soft sm:col-span-2">
        {t("report_landmark")}
        <input value={form.landmark} maxLength={120} onChange={(e) => set({ landmark: e.target.value })} className={FIELD} />
      </label>
      <label className="text-xs text-ink-soft sm:col-span-2">
        {t("report_story")}
        <textarea rows={2} value={form.description} maxLength={1000} onChange={(e) => set({ description: e.target.value })} className={FIELD} />
      </label>
      <label className="text-xs text-ink-soft sm:col-span-2">
        {t("report_items")}
        <input value={form.stolen_items} maxLength={300} onChange={(e) => set({ stolen_items: e.target.value })} className={FIELD} />
      </label>
    </div>
  );
}

function body(form: Texts) {
  return { theft_type: form.theft_type, occurred_at: withZone(form.occurred_local), landmark: form.landmark,
           description: form.description, stolen_items: form.stolen_items };
}

// ---------------------------------------------------------------- edit
function EditReport({ report, options, onDone }: { report: Row; options: ReportOptions; onDone: () => void }) {
  const { t } = usePrefs();
  const [form, setForm] = useState<Texts>({ theft_type: report.theft_type, occurred_local: dhakaInput(report.occurred_at),
    landmark: report.landmark, description: report.description, stolen_items: report.stolen_items });
  const [problems, setProblems] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setProblems({});
    try {
      await api(`/admin/reports/${report.id}`, { method: "PUT", body: body(form) });
      onDone();
    } catch (err) {
      const error = err as ApiError;
      setProblems(Object.keys(error.fields).length ? error.fields : { _: error.message });
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} className="mt-3 rounded-2xl bg-bg-soft p-4">
      <TextFields form={form} set={(c) => setForm({ ...form, ...c })} options={options} problems={problems} />
      {problems._ && <p className="mt-2 text-xs text-red-600">{problems._}</p>}
      <button disabled={busy} className="mt-3 inline-flex items-center gap-2 rounded-full bg-primary px-5 py-2 text-sm font-semibold text-on-primary disabled:opacity-60">
        {busy && <LoaderCircle size={15} className="animate-spin" aria-hidden />} {t("rep_save")}
      </button>
    </form>
  );
}

// ---------------------------------------------------------------- add
function AddReport({ options, onDone }: { options: ReportOptions; onDone: () => void }) {
  const { t, lang } = usePrefs();
  // useState(() => ...) runs once, when the form opens: it starts at "one hour ago"
  const [form, setForm] = useState<Texts>(() => ({ theft_type: options.theft_types[0]?.code ?? "other",
    occurred_local: dhakaInput(new Date(Date.now() - 3600_000).toISOString()), landmark: "", description: "", stolen_items: "" }));
  const [spot, setSpot] = useState<Spot | null>(null);
  const [withGd, setWithGd] = useState(false);
  const [gd, setGd] = useState(() => ({ type: "GD", number: "", date: dhakaInput(new Date().toISOString()).slice(0, 10), police_station: "" }));
  const [sendAlert, setSendAlert] = useState(false);
  const [problems, setProblems] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (!spot) { setProblems({ location: t("report_where_sub") }); return; }
    setBusy(true); setProblems({});
    try {
      await api("/admin/reports", { method: "POST", body: { ...body(form), lat: spot.lat, lng: spot.lng, send_alert: sendAlert,
        gd: withGd ? gd : null } });
      onDone();
    } catch (err) {
      const error = err as ApiError;
      setProblems(Object.keys(error.fields).length ? error.fields : { _: error.message });
      setBusy(false);
    }
  }

  return (
    <form onSubmit={add} className="mb-4 space-y-4 rounded-2xl border border-line bg-bg-soft p-4">
      <div>
        <h3 className="font-semibold text-ink">{t("rep_add_title")}</h3>
        <p className="text-xs text-ink-soft">{t("rep_add_note")}</p>
      </div>
      <div>
        <p className="mb-1.5 text-xs text-ink-soft">{t("report_where_title")}</p>
        <LocationPicker value={spot} onChange={(s) => setSpot(s)} height={300} />
        {problems.location && <p className="mt-1 text-xs text-red-600">{problems.location}</p>}
      </div>
      <TextFields form={form} set={(c) => setForm({ ...form, ...c })} options={options} problems={problems} />

      <label className="flex items-center gap-2 text-sm text-ink">
        <input type="checkbox" checked={withGd} onChange={(e) => setWithGd(e.target.checked)} /> {t("rep_gd_optional")}
      </label>
      {withGd && (
        <div className="grid gap-3 sm:grid-cols-3">
          <label className="text-xs text-ink-soft">
            {t("report_gd_number")}
            <input value={gd.number} onChange={(e) => setGd({ ...gd, number: e.target.value })} required className={FIELD} />
            {(problems.number || problems.gd_number) && <span className="mt-0.5 block text-xs text-red-600">{problems.number || problems.gd_number}</span>}
          </label>
          <label className="text-xs text-ink-soft">
            {t("report_gd_date")}
            <input type="date" value={gd.date} onChange={(e) => setGd({ ...gd, date: e.target.value })} required className={FIELD} />
          </label>
          <label className="text-xs text-ink-soft">
            {t("rep_station")}
            <select value={gd.police_station} onChange={(e) => setGd({ ...gd, police_station: e.target.value })} required className={FIELD}>
              <option value="" />
              {options.police_stations.map((s) => <option key={s.code} value={s.code}>{lang === "bn" ? s.name_bn : s.name_en}</option>)}
            </select>
            {problems.gd_police_station && <span className="mt-0.5 block text-xs text-red-600">{problems.gd_police_station}</span>}
          </label>
        </div>
      )}
      <label className="flex items-center gap-2 text-sm font-medium text-ink">
        <input type="checkbox" checked={sendAlert} onChange={(e) => setSendAlert(e.target.checked)} /> {t("rep_send_alert")}
      </label>
      {problems._ && <p className="text-xs text-red-600">{problems._}</p>}
      <button disabled={busy} className="inline-flex items-center gap-2 rounded-full bg-primary px-5 py-2.5 text-sm font-semibold text-on-primary disabled:opacity-60">
        {busy && <LoaderCircle size={15} className="animate-spin" aria-hidden />} {t("rep_add")}
      </button>
    </form>
  );
}

// ---------------------------------------------------------------- remove as fake / delete (one or many)
function ActionDialog({ action, onClose, onDone }: { action: Action; onClose: () => void; onDone: (message: string) => void }) {
  const { t } = usePrefs();
  const [reason, setReason] = useState("");
  const [ban, setBan] = useState(false);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const { kind, reports } = action;
  const many = reports.length > 1;
  // the people who could be banned: active accounts behind the chosen reports (each name once)
  const reporters = [...new Map(reports.flatMap((r) => (r.reporter?.status === "active" ? [[r.reporter.id, r.reporter.name_en] as const] : []))).values()];

  async function go() {
    setBusy(true); setProblem("");
    try {
      if (many) {
        const answer = await api<BulkAnswer>("/admin/reports/bulk", { method: "POST",
          body: { ids: reports.map((r) => r.id), action: kind, reason, ban_reporters: ban } });
        onDone(t("rep_bulk_done").replace("{done}", String(answer.done.length)).replace("{skipped}", String(answer.skipped.length)));
      } else if (kind === "remove") {
        await api(`/admin/reports/${reports[0].id}/remove`, { method: "POST", body: { reason, ban_reporter: ban } });
        onDone(t("rep_done_remove"));
      } else {
        await api(`/admin/reports/${reports[0].id}`, { method: "DELETE" });
        onDone(t("rep_done_delete"));
      }
    } catch (err) {
      setProblem((err as ApiError).message);
      setBusy(false);
    }
  }

  const title = many ? t(kind === "remove" ? "rep_bulk_remove_title" : "rep_bulk_delete_title").replace("{n}", String(reports.length))
                     : t(kind === "remove" ? "rep_remove_title" : "rep_delete_title");
  return (
    <ConfirmDialog title={title}
                   confirm={t(kind === "remove" ? "rep_remove" : "rep_delete")}
                   ready={kind === "remove" ? reason.trim().length >= 5 : typed === "DELETE"}
                   busy={busy} problem={problem} onConfirm={go} onClose={onClose}>
      {kind === "remove" ? (
        <>
          <label className="block text-sm font-medium text-ink">
            {t("rep_remove_reason")}
            <textarea rows={3} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} autoFocus className={FIELD} />
          </label>
          {reporters.length > 0 && (
            <label className="mt-3 flex items-start gap-2 text-sm text-ink">
              <input type="checkbox" checked={ban} onChange={(e) => setBan(e.target.checked)} className="mt-1" />
              {t(many ? "rep_bulk_ban" : "rep_remove_ban")} ({reporters.join(", ")})
            </label>
          )}
          <p className="mt-3 text-xs text-ink-soft">{t("rep_remove_note")}</p>
        </>
      ) : (
        <>
          <p className="text-sm text-ink">{t("rep_delete_note")}</p>
          <label className="mt-3 block text-sm font-medium text-ink">
            {t("rep_delete_type")}
            <input value={typed} onChange={(e) => setTyped(e.target.value)} autoFocus className={FIELD} />
          </label>
        </>
      )}
    </ConfirmDialog>
  );
}
