"use client";
/**
 * Frontend (web) · UsersPanel.tsx - the admin's "Users" tab: every account (victims, verifiers, admins).
 *
 *  - search by name or phone, filter: everyone / victims / verifiers / admins / banned
 *  - Ban (a reason is required; optionally their waiting reports are removed too) and Unban - any account
 *  - for staff: Make admin / Make verifier, and Remove (for good: can never log in again, phone number freed)
 *  - "Add staff" on the right: a new verifier or admin (staff can't sign up on the website)
 * You can't ban, change or remove yourself (the backend refuses too).
 * Data: /api/v1/admin/users, /admin/users/{id}/ban|unban, /admin/staff (+ DELETE /admin/staff/{id}).
 */
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, LoaderCircle, Search, UserPlus } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { usePrefs } from "@/components/PreferencesProvider";
import { ConfirmDialog, FIELD } from "@/components/admin/ConfirmDialog";
import { api, ApiError } from "@/lib/api";
import type { TextKey } from "@/lib/i18n";
import { dhakaTime } from "@/lib/reports";

type Role = "victim" | "verifier" | "admin";
type Person = { id: string; name_en: string; name_bn: string; phone: string; role: Role; status: string; created_at: string;
  nid_added: boolean; reports: number; ban_reason: string };
type Page = { page: number; per_page: number; total: number; users: Person[] };
type Filter = "" | Role | "banned";
type Action = { kind: "ban" | "remove"; person: Person };

const FILTERS: { key: Filter; label: TextKey }[] = [
  { key: "", label: "usr_all" }, { key: "victim", label: "usr_victims" }, { key: "verifier", label: "usr_verifiers" },
  { key: "admin", label: "usr_admins" }, { key: "banned", label: "usr_banned" },
];
const ROLE_LABEL: Record<Role, TextKey> = { victim: "usr_role_victim", verifier: "adm_role_verifier", admin: "adm_role_admin" };

export function UsersPanel() {
  const { t, lang } = usePrefs();
  const { user } = useAuth();
  const [filter, setFilter] = useState<Filter>("");
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Page | null>(null);
  const [message, setMessage] = useState("");
  const [action, setAction] = useState<Action | null>(null);

  // Search 300 ms after the last key press, so we don't ask the server on every letter
  useEffect(() => {
    const timer = setTimeout(() => { setQuery(text.trim()); setPage(1); }, 300);
    return () => clearTimeout(timer);
  }, [text]);

  const load = useCallback(() => {
    const params = new URLSearchParams({ page: String(page) });
    if (filter === "banned") params.set("status", "suspended");
    else if (filter) params.set("role", filter);
    if (query) params.set("q", query);
    api<Page>(`/admin/users?${params}`).then(setData).catch((e: ApiError) => setMessage(e.message));
  }, [filter, query, page]);
  useEffect(() => { load(); }, [load]);

  async function quick(person: Person, path: string, body: object | undefined, done: TextKey, method: "POST" | "PUT" = "POST") {
    setMessage("");
    try {
      await api(path, { method, body });
      setMessage(t(done).replace("{name}", person.name_en));
      load();
    } catch (err) {
      setMessage((err as ApiError).message);
    }
  }

  const pages = data ? Math.max(1, Math.ceil(data.total / data.per_page)) : 1;

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
      <div className="soft-shadow rounded-[1.75rem] bg-surface p-5">
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <label className="flex min-w-0 flex-1 items-center gap-2 rounded-full border border-line bg-bg px-3 py-1.5 text-sm">
            <Search size={15} className="shrink-0 text-ink-soft" aria-hidden />
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder={t("usr_search")} aria-label={t("usr_search")}
                   className="w-full min-w-0 bg-transparent text-ink placeholder:text-ink-soft focus:outline-none" />
          </label>
          <div className="flex flex-wrap gap-1">
            {FILTERS.map((f) => (
              <button key={f.key} onClick={() => { setFilter(f.key); setPage(1); }} aria-pressed={filter === f.key}
                      className={`rounded-full px-3 py-1.5 text-xs ${filter === f.key ? "bg-primary text-on-primary" : "bg-bg-soft text-ink hover:bg-line"}`}>
                {t(f.label)}
              </button>
            ))}
          </div>
        </div>

        {!data ? <LoaderCircle className="animate-spin text-ink-soft" /> : data.users.length === 0 ? (
          <p className="py-6 text-center text-sm text-ink-soft">{t("usr_none")}</p>
        ) : (
          <ul className="divide-y divide-line">
            {data.users.map((p) => {
              const me = p.id === user?.id;
              const staff = p.role !== "victim";
              return (
                <li key={p.id} className="flex flex-wrap items-center gap-x-3 gap-y-1.5 py-3">
                  <div className="min-w-0 flex-1 basis-56">
                    <p className="truncate font-medium text-ink">
                      <Link href={`/admin/users/${p.id}`} className="hover:text-primary hover:underline">
                        {lang === "bn" && p.name_bn ? p.name_bn : p.name_en}
                      </Link> {me && <span className="text-xs text-ink-soft">({t("adm_you")})</span>}
                    </p>
                    <p className="truncate text-xs text-ink-soft">
                      {p.phone} · {dhakaTime(p.created_at, lang, false)}
                      {p.role === "victim" && <> · {t("usr_reports").replace("{n}", String(p.reports))}</>}
                    </p>
                    {p.ban_reason && <p className="mt-0.5 text-xs text-red-700">{t("usr_banned_reason").replace("{reason}", p.ban_reason)}</p>}
                  </div>
                  <span className={`rounded-full px-2.5 py-0.5 text-xs ${p.role === "admin" ? "bg-primary/15 text-primary-strong" : "bg-bg-soft text-ink"}`}>
                    {t(ROLE_LABEL[p.role])}
                  </span>
                  <span className={`rounded-full px-2.5 py-0.5 text-xs ${p.status === "active" ? "bg-emerald-100 text-emerald-900"
                    : p.status === "suspended" ? "bg-red-100 text-red-900" : "bg-amber-100 text-amber-900"}`}>
                    {t(p.status === "active" ? "adm_active" : p.status === "suspended" ? "usr_banned" : "usr_pending")}
                  </span>
                  <Link href={`/admin/users/${p.id}`} className="text-xs font-medium text-primary hover:underline">{t("prof_view")}</Link>
                  {!me && (
                    <span className="flex flex-wrap gap-3 text-xs font-medium">
                      {p.status === "suspended" ? (
                        <button onClick={() => quick(p, `/admin/users/${p.id}/unban`, undefined, "usr_done_unban")} className="text-primary hover:underline">{t("usr_unban")}</button>
                      ) : (
                        <button onClick={() => setAction({ kind: "ban", person: p })} className="text-red-700 hover:underline">{t("usr_ban")}</button>
                      )}
                      {staff && (
                        <button onClick={() => quick(p, `/admin/staff/${p.id}`, { role: p.role === "admin" ? "verifier" : "admin" }, "adm_saved", "PUT")}
                                className="text-primary hover:underline">{t(p.role === "admin" ? "usr_make_verifier" : "usr_make_admin")}</button>
                      )}
                      {staff && <button onClick={() => setAction({ kind: "remove", person: p })} className="text-red-700 hover:underline">{t("usr_remove")}</button>}
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        )}

        {message && <p role="status" className="mt-3 rounded-xl bg-bg-soft px-3 py-2 text-sm text-ink">{message}</p>}
        {data && pages > 1 && (
          <div className="mt-3 flex items-center justify-end gap-2 text-sm text-ink-soft">
            <button disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label={t("adm_prev")} className="rounded-full p-1.5 hover:bg-bg-soft disabled:opacity-30"><ChevronLeft size={16} /></button>
            {page} / {pages}
            <button disabled={page >= pages} onClick={() => setPage(page + 1)} aria-label={t("adm_next")} className="rounded-full p-1.5 hover:bg-bg-soft disabled:opacity-30"><ChevronRight size={16} /></button>
          </div>
        )}
      </div>

      <AddStaff onAdded={(name) => { setMessage(t("adm_staff_added").replace("{name}", name)); load(); }} />
      {action && <ActionDialog action={action} onClose={() => setAction(null)}
                               onDone={(text) => { setAction(null); setMessage(text); load(); }} />}
    </div>
  );
}

function ActionDialog({ action, onClose, onDone }: { action: Action; onClose: () => void; onDone: (message: string) => void }) {
  const { t } = usePrefs();
  const [reason, setReason] = useState("");
  const [removeWaiting, setRemoveWaiting] = useState(true);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const { kind, person } = action;

  async function go() {
    setBusy(true); setProblem("");
    try {
      if (kind === "ban") {
        await api(`/admin/users/${person.id}/ban`, { method: "POST", body: { reason, remove_waiting_reports: removeWaiting } });
      } else {
        await api(`/admin/staff/${person.id}`, { method: "DELETE" });
      }
      onDone(t(kind === "ban" ? "usr_done_ban" : "usr_done_remove").replace("{name}", person.name_en));
    } catch (err) {
      setProblem((err as ApiError).message);
      setBusy(false);
    }
  }

  return (
    <ConfirmDialog title={t(kind === "ban" ? "usr_ban_title" : "usr_remove_title").replace("{name}", person.name_en)}
                   confirm={t(kind === "ban" ? "usr_ban" : "usr_remove")} ready={kind === "remove" || reason.trim().length >= 5}
                   busy={busy} problem={problem} onConfirm={go} onClose={onClose}>
      {kind === "ban" ? (
        <>
          <label className="block text-sm font-medium text-ink">
            {t("usr_ban_reason")}
            <textarea rows={3} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} autoFocus className={FIELD} />
          </label>
          {person.role === "victim" && (
            <label className="mt-3 flex items-start gap-2 text-sm text-ink">
              <input type="checkbox" checked={removeWaiting} onChange={(e) => setRemoveWaiting(e.target.checked)} className="mt-1" />
              {t("usr_ban_remove_waiting")}
            </label>
          )}
          <p className="mt-3 text-xs text-ink-soft">{t("usr_ban_note")}</p>
        </>
      ) : (
        <p className="text-sm text-ink">{t("usr_remove_note")}</p>
      )}
    </ConfirmDialog>
  );
}

const EMPTY = { name_en: "", phone: "", password: "", role: "verifier" as "verifier" | "admin" };

function AddStaff({ onAdded }: { onAdded: (name: string) => void }) {
  const { t } = usePrefs();
  const [form, setForm] = useState(EMPTY);
  const [problems, setProblems] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setProblems({});
    try {
      const made = await api<Person>("/admin/staff", { method: "POST", body: form });
      setForm(EMPTY);
      onAdded(made.name_en);
    } catch (err) {
      const error = err as ApiError;
      setProblems(Object.keys(error.fields).length ? error.fields : { _: error.message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={add} className="soft-shadow flex h-fit flex-col gap-2.5 rounded-[1.75rem] bg-surface p-5">
      <h2 className="flex items-center gap-2 text-sm font-semibold tracking-wide text-ink-soft uppercase">
        <UserPlus size={16} aria-hidden /> {t("adm_add_staff")}
      </h2>
      {(["name_en", "phone", "password"] as const).map((field) => (
        <label key={field} className="text-xs text-ink-soft">
          {t(`adm_field_${field}`)}
          <input value={form[field]} onChange={(e) => setForm({ ...form, [field]: e.target.value })} required
                 type={field === "password" ? "password" : field === "phone" ? "tel" : "text"} autoComplete="off" className={FIELD} />
          {problems[field] && <span className="mt-0.5 block text-xs text-red-600">{problems[field]}</span>}
        </label>
      ))}
      <label className="text-xs text-ink-soft">
        {t("adm_field_role")}
        <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as "verifier" | "admin" })} className={FIELD}>
          <option value="verifier">{t("adm_role_verifier")}</option>
          <option value="admin">{t("adm_role_admin")}</option>
        </select>
      </label>
      {problems._ && <p className="text-xs text-red-600">{problems._}</p>}
      <button disabled={busy} className="mt-1 rounded-full bg-primary px-4 py-2.5 text-sm font-semibold text-on-primary disabled:opacity-60">
        {busy ? <LoaderCircle size={16} className="mx-auto animate-spin" /> : t("adm_add_staff")}
      </button>
      <p className="text-[11px] text-ink-soft">{t("adm_staff_note")}</p>
    </form>
  );
}
