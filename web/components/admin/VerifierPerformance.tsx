"use client";
/**
 * Frontend (web) · VerifierPerformance.tsx - the admin's "Verifier performance" tab.
 *
 *  - choose the period: last 7, 30 or 90 days
 *  - team tiles: decisions, average time to decide, how many approvals were later removed as fake
 *  - one row per verifier (and any admin who reviewed): approved / asked for info / rejected, total,
 *    average time from "report arrived" to the decision, "approved but later removed as fake", last decision.
 * Idle verifiers are listed too (0 decisions), so nobody is hidden.
 * Data: GET /api/v1/admin/verifier-performance?days=30
 */
import { useEffect, useState } from "react";
import { CircleCheck, LoaderCircle, ShieldAlert, Timer } from "lucide-react";
import { minutesText } from "@/components/admin/AdminOverview";
import { usePrefs } from "@/components/PreferencesProvider";
import { api, ApiError } from "@/lib/api";
import { dhakaTime } from "@/lib/reports";

type Numbers = { approved: number; asked_info: number; rejected: number; total: number; average_minutes: number | null; removed_later: number };
type Person = Numbers & { id: string; name_en: string; name_bn: string; role: "verifier" | "admin"; status: string; last_decision_at: string | null };
type Answer = { days: number; team: Numbers; people: Person[] };
const PERIODS = [7, 30, 90] as const;

export function VerifierPerformance() {
  const { t, lang } = usePrefs();
  const [days, setDays] = useState<(typeof PERIODS)[number]>(30);
  const [data, setData] = useState<Answer | null>(null);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    let current = true;
    api<Answer>(`/admin/verifier-performance?days=${days}`)
      .then((a) => current && setData(a))
      .catch((e: ApiError) => current && setProblem(e.message));
    return () => { current = false; };
  }, [days]);

  const removedText = (n: Numbers) => (n.approved ? `${n.removed_later} (${Math.round((100 * n.removed_later) / n.approved)}%)` : "—");

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap gap-1">
        {PERIODS.map((p) => (
          <button key={p} onClick={() => setDays(p)} aria-pressed={days === p}
                  className={`rounded-full px-3.5 py-1.5 text-sm ${days === p ? "bg-primary text-on-primary" : "bg-surface text-ink soft-shadow hover:bg-bg-soft"}`}>
            {t("perf_days").replace("{n}", String(p))}
          </button>
        ))}
      </div>

      {problem && <p role="alert" className="rounded-2xl bg-red-50 p-4 text-sm text-red-800">{problem}</p>}
      {!data ? <div className="grid h-40 place-items-center"><LoaderCircle className="animate-spin text-ink-soft" /></div> : (
        <>
          <ul className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            {[
              { icon: CircleCheck, label: t("perf_decisions"), value: String(data.team.total),
                note: `${data.team.approved} ${t("perf_approved").toLowerCase()} · ${data.team.asked_info} ${t("perf_asked").toLowerCase()} · ${data.team.rejected} ${t("perf_rejected").toLowerCase()}` },
              { icon: Timer, label: t("perf_avg"), value: minutesText(data.team.average_minutes, t), note: t("perf_avg_note") },
              { icon: ShieldAlert, label: t("perf_removed"), value: removedText(data.team), warn: data.team.removed_later > 0 },
            ].map(({ icon: Icon, label, value, note, warn }) => (
              <li key={label} className="soft-shadow rounded-[1.5rem] bg-surface p-4">
                <p className="flex items-center gap-1.5 text-xs text-ink-soft">
                  <Icon size={14} aria-hidden className={warn ? "text-amber-600" : ""} /> {label}
                </p>
                <p className="mt-1 text-2xl font-semibold text-ink">{value}</p>
                {note && <p className="text-[11px] text-ink-soft">{note}</p>}
              </li>
            ))}
          </ul>

          <div className="soft-shadow rounded-[1.75rem] bg-surface p-5">
            {data.people.length === 0 ? <p className="py-6 text-center text-sm text-ink-soft">{t("perf_none")}</p> : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[640px] text-sm">
                  <thead>
                    <tr className="border-b border-line text-left text-xs text-ink-soft">
                      <th className="py-2 pr-3 font-medium">{t("perf_person")}</th>
                      <th className="px-2 py-2 text-right font-medium">{t("perf_approved")}</th>
                      <th className="px-2 py-2 text-right font-medium">{t("perf_asked")}</th>
                      <th className="px-2 py-2 text-right font-medium">{t("perf_rejected")}</th>
                      <th className="px-2 py-2 text-right font-medium">{t("perf_total")}</th>
                      <th className="px-2 py-2 text-right font-medium">{t("perf_avg")}</th>
                      <th className="px-2 py-2 text-right font-medium">{t("perf_removed_short")}</th>
                      <th className="py-2 pl-2 text-right font-medium">{t("perf_last")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {data.people.map((p) => (
                      <tr key={p.id} className={p.total === 0 ? "text-ink-soft" : "text-ink"}>
                        <td className="py-2.5 pr-3">
                          <span className="font-medium">{lang === "bn" && p.name_bn ? p.name_bn : p.name_en}</span>
                          {p.role === "admin" && <span className="ml-2 rounded-full bg-primary/15 px-2 py-0.5 text-[10px] text-primary-strong">{t("adm_role_admin")}</span>}
                          {p.status !== "active" && <span className="ml-2 rounded-full bg-red-100 px-2 py-0.5 text-[10px] text-red-900">{t(p.status === "suspended" ? "usr_banned" : "perf_removed_staff")}</span>}
                        </td>
                        <td className="px-2 py-2.5 text-right tabular-nums">{p.approved}</td>
                        <td className="px-2 py-2.5 text-right tabular-nums">{p.asked_info}</td>
                        <td className="px-2 py-2.5 text-right tabular-nums">{p.rejected}</td>
                        <td className="px-2 py-2.5 text-right font-semibold tabular-nums">{p.total}</td>
                        <td className="px-2 py-2.5 text-right tabular-nums">{minutesText(p.average_minutes, t)}</td>
                        <td className={`px-2 py-2.5 text-right tabular-nums ${p.removed_later ? "font-semibold text-red-700" : ""}`}>{removedText(p)}</td>
                        <td className="py-2.5 pl-2 text-right text-xs whitespace-nowrap">{p.last_decision_at ? dhakaTime(p.last_decision_at, lang) : t("perf_never")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <p className="mt-4 text-xs text-ink-soft">{t("perf_note")}</p>
          </div>
        </>
      )}
    </div>
  );
}
