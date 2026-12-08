"use client";
/**
 * Frontend (web) · CrimeMix.tsx - "Crime types reported at this time" for one area (area page).
 *
 * A ranked list: rank, crime type, percentage and a progress bar (true scale: a full bar = 100%).
 * The numbers come from the crime-type model trained in Google Colab on Dhaka news reports whose articles gave the
 * REAL time of the crime (ml-crime-analysis/colab/crime_mix_notebook.ipynb). Nothing is typed in here: every
 * percentage, the time period and the explanation come from the API, and the box always says where the numbers
 * come from, what they mean (NOT the chance that a crime will happen) and how well the model did in testing.
 *
 * Data: GET /api/v1/public/crime-mix?area=<code>  (Dhaka time now; the period uses today's prayer times)
 */
import { useEffect, useState } from "react";
import { Info, LoaderCircle, MoonStar } from "lucide-react";
import { usePrefs } from "@/components/PreferencesProvider";
import { api } from "@/lib/api";
import { areaName } from "@/lib/areas";
import type { TextKey } from "@/lib/i18n";

type Named = { code: string; name_en: string; name_bn: string };
export type CrimeMixData = {
  area: Omit<Named, "code"> & { code: string | null; type: "thana" | "ward" | "city" };  // city = all of Dhaka
  based_on: Omit<Named, "code"> & { code: string | null };
  time: string;             // "2026-12-04T19:30" (Dhaka)
  weekday: string;          // "friday"
  period: string;
  period_bn: string;
  prayer_times: { fajr: string; sunrise: string; maghrib: string; isha: string };
  categories: { rank: number; category: string; name_en: string; name_bn: string; percent: number }[];
  meaning_en: string;
  meaning_bn: string;
  reports: number;
  years: [number, number];
  reports_here: number;
  few_reports_here: boolean;
  test: { reports: number; top3: number; baseline_top3: number };
};

const BN_DIGITS = "০১২৩৪৫৬৭৮৯";
const digits = (text: string, lang: "en" | "bn") => (lang === "bn" ? text.replace(/\d/g, (d) => BN_DIGITS[+d]) : text);
const clock = (hhmm: string) => {
  const [h, m] = hhmm.split(":").map(Number);
  return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "am" : "pm"}`;
};
const fill = (text: string, values: Record<string, string | number>) =>
  Object.entries(values).reduce((s, [k, v]) => s.replace(`{${k}}`, String(v)), text);

export function CrimeMix({ area }: { area: string }) {
  const { t, lang } = usePrefs();
  // the answer remembers which area it is for, so a different area shows "loading" instead of old numbers
  const [answer, setAnswer] = useState<{ area: string; data: CrimeMixData | null } | null>(null);

  useEffect(() => {
    let current = true;
    api<CrimeMixData>(`/public/crime-mix?area=${encodeURIComponent(area)}`)
      .then((d) => current && setAnswer({ area, data: d }))
      .catch(() => current && setAnswer({ area, data: null }));
    return () => { current = false; };
  }, [area]);

  const data = answer?.area === area ? answer.data : null;
  const failed = answer?.area === area && answer.data === null;

  const n = (text: string) => digits(text, lang);
  const day = data ? t(`day_${data.weekday.slice(0, 1).toUpperCase()}${data.weekday.slice(1, 3)}` as TextKey) : "";

  return (
    <section className="rise soft-shadow rounded-[1.75rem] bg-surface p-5" aria-labelledby="crime-mix-title">
      <h2 id="crime-mix-title" className="text-sm font-semibold tracking-wide text-ink-soft uppercase">{t("mix_title")}</h2>
      {failed ? (
        <p className="mt-3 text-sm text-ink-soft">{t("mix_error")}</p>
      ) : !data ? (
        <div className="grid h-40 place-items-center"><LoaderCircle className="animate-spin text-ink-soft" aria-hidden /></div>
      ) : (
        <>
          <p className="mt-0.5 text-xs text-ink-soft">
            {n(fill(t("mix_now"), { period: lang === "bn" ? data.period_bn : data.period, day, time: clock(data.time.slice(11)) }))}
          </p>
          <p className="mt-1 flex items-center gap-1.5 text-xs text-ink-soft">
            <MoonStar size={13} aria-hidden />
            {n(fill(t("mix_prayer"), { maghrib: clock(data.prayer_times.maghrib), isha: clock(data.prayer_times.isha) }))}
          </p>

          <div className="mt-4 grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
            <ol className="space-y-3">
              {data.categories.map((c) => (
                <li key={c.category} className="grid grid-cols-[1.75rem_minmax(0,1fr)] items-center gap-3">
                  <span className={`grid h-7 w-7 place-items-center rounded-full text-xs font-semibold ${c.rank <= 3 ? "bg-primary text-on-primary" : "bg-bg-soft text-ink-soft"}`}>
                    {n(String(c.rank))}
                  </span>
                  <div>
                    <div className="flex items-baseline justify-between gap-3 text-sm">
                      <span className="truncate text-ink">{lang === "bn" ? c.name_bn : c.name_en}</span>
                      <span className="shrink-0 font-semibold text-ink tabular-nums">{n(c.percent.toFixed(1))}%</span>
                    </div>
                    <div className="mt-1 h-2 overflow-hidden rounded-full bg-bg-soft" role="progressbar" aria-valuemin={0}
                         aria-valuemax={100} aria-valuenow={c.percent} aria-label={lang === "bn" ? c.name_bn : c.name_en}>
                      <div className="h-full rounded-full bg-primary" style={{ width: `${c.percent}%` }} />
                    </div>
                  </div>
                </li>
              ))}
            </ol>

            <aside className="rounded-[1.25rem] bg-bg-soft p-4 text-xs leading-relaxed text-ink-soft">
              <p className="flex items-center gap-1.5 font-semibold text-ink"><Info size={14} aria-hidden /> {t("mix_source_title")}</p>
              <p className="mt-2 font-medium text-ink">{lang === "bn" ? data.meaning_bn : data.meaning_en}</p>
              <p className="mt-2">{n(fill(t("mix_source"), { n: data.reports, from: data.years[0], to: data.years[1] }))}</p>
              <p className="mt-2">{n(fill(t("mix_tested"), {
                n: data.test.reports, top3: Math.round(data.test.top3 * 100), base: Math.round(data.test.baseline_top3 * 100),
              }))}</p>
              {data.area.type === "ward" && (
                <p className="mt-2">{fill(t("mix_ward"), { thana: areaName(data.based_on, lang) })}</p>
              )}
              {data.few_reports_here && <p className="mt-2 text-ink">{n(fill(t("mix_few"), { n: data.reports_here }))}</p>}
            </aside>
          </div>
        </>
      )}
    </section>
  );
}
