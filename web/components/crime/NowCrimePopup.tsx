"use client";
/**
 * Frontend (web) · NowCrimePopup.tsx - a bold "RIGHT NOW" pop-up, in two kinds:
 *
 *   1. which CRIME TYPE is most likely here now      <NowCrimePopup />  (all Dhaka)  or  <NowCrimePopup area="mirpur" />
 *   2. WHERE a chosen crime type is most likely now  <NowCrimePopup category="snatching" />
 *      (used when a crime type is chosen on the Crime statistics page and no area is clicked)
 *
 * Springs up in the bottom-left corner (the chat and theme buttons are on the right): the #1 answer big and bold,
 * its percentage, the next two, and a short honest note (shares of crimes REPORTED in the news, not the chance that
 * a crime will happen). Closing it leaves a small "Now: …" pill that opens it again. Refreshes every 5 minutes.
 * Data: GET /api/v1/public/crime-mix?area=  and  /api/v1/public/crime-mix/where?category=
 *       (the crime-type model trained in Colab on news reports with REAL crime times)
 */
import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRight, Siren, X } from "lucide-react";
import { usePrefs } from "@/components/PreferencesProvider";
import type { CrimeMixData } from "@/components/crime/CrimeMix";
import { api } from "@/lib/api";
import { areaName } from "@/lib/areas";

export type WhereData = {
  category: { key: string; name_en: string; name_bn: string };
  available: boolean;
  time: string;
  weekday: string;
  period?: string;
  period_bn?: string;
  meaning_en: string;
  meaning_bn: string;
  areas: { rank: number; code: string; name_en: string; name_bn: string; percent: number; share_there: number;
           reports: number; level: "very_high" | "high" | "medium" | "low" }[];
};

const REFRESH_MS = 5 * 60 * 1000;
const BN_DIGITS = "০১২৩৪৫৬৭৮৯";
export const clock12 = (hhmm: string) => {
  const [h, m] = hhmm.split(":").map(Number);
  return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "am" : "pm"}`;
};

/** Load a URL now and every 5 minutes; the answer remembers its URL, so a new URL never shows old numbers. */
function useLive<T>(url: string | null): T | null {
  const [answer, setAnswer] = useState<{ url: string; data: T } | null>(null);
  useEffect(() => {
    if (!url) return;
    let current = true;
    const load = () => api<T>(url).then((d) => current && setAnswer({ url, data: d })).catch(() => {});
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => { current = false; clearInterval(timer); };
  }, [url]);
  return answer && answer.url === url ? answer.data : null;
}

export function NowCrimePopup({ area, category, seeAll }: { area?: string | null; category?: string; seeAll?: string }) {
  const { t, lang } = usePrefs();
  const [closed, setClosed] = useState(false);
  const whereMode = Boolean(category) && !area;
  const where = useLive<WhereData>(whereMode ? `/public/crime-mix/where?category=${encodeURIComponent(category!)}` : null);
  const mix = useLive<CrimeMixData>(`/public/crime-mix${area ? `?area=${encodeURIComponent(area)}` : ""}`);

  const n = (text: string) => (lang === "bn" ? text.replace(/\d/g, (d) => BN_DIGITS[+d]) : text);
  const pick = (x: { name_en: string; name_bn: string }) => (lang === "bn" ? x.name_bn || x.name_en : x.name_en);

  // What the card shows: the same bold layout for both kinds
  let view: { period: string; time: string; heading: string; items: { label: string; percent: number; href?: string }[];
              note: string; few?: boolean; link?: string } | null = null;
  if (whereMode && where?.available && where.areas.length) {
    const type = pick(where.category);
    view = {
      period: (lang === "bn" ? where.period_bn : where.period) ?? "", time: where.time,
      heading: t("where_title").replace("{type}", type),
      items: where.areas.map((a) => ({ label: areaName(a, lang), percent: a.percent, href: `/areas/${a.code}` })),
      note: t("now_where_note").replace("{type}", type),
      link: `/areas/${where.areas[0].code}`,
    };
  } else if (mix && mix.categories.length && (!whereMode || where)) {
    view = {
      period: lang === "bn" ? mix.period_bn : mix.period, time: mix.time,
      heading: t("now_most_likely").replace("{place}", areaName(mix.area, lang)),
      items: mix.categories.map((c) => ({ label: pick(c), percent: c.percent })),
      note: t("now_note"), few: mix.few_reports_here, link: seeAll,
    };
  }
  if (!view) return null;
  const [top, ...rest] = view.items;

  if (closed) {
    return (
      <button onClick={() => setClosed(false)}
              className="now-pop fixed bottom-28 left-3 z-40 inline-flex max-w-[calc(100vw-6rem)] items-center gap-2 rounded-full bg-red-700 px-4 py-2.5 text-sm font-bold text-white shadow-xl hover:bg-red-800 md:bottom-6 md:left-6">
        <Siren size={16} aria-hidden /> <span className="truncate">{t("now_reopen").replace("{crime}", top.label)}</span>
      </button>
    );
  }

  return (
    <aside role="status" aria-live="polite" aria-label={t("now_badge")}
           className="now-pop fixed bottom-28 left-3 z-40 w-[min(22rem,calc(100vw-5.5rem))] md:bottom-6 md:left-6">
      <div className="relative overflow-hidden rounded-[1.5rem] bg-gradient-to-br from-red-600 via-red-700 to-red-950 p-4 text-white shadow-2xl ring-1 ring-white/15 md:p-5">
        {/* soft glow in the corner */}
        <div className="pointer-events-none absolute -top-10 -right-10 size-32 rounded-full bg-white/10 blur-2xl" aria-hidden />
        <button onClick={() => setClosed(true)} aria-label={t("now_close")}
                className="absolute top-3 right-3 grid size-8 place-items-center rounded-full bg-white/15 hover:bg-white/25">
          <X size={16} aria-hidden />
        </button>

        <p className="flex items-center gap-2 pr-8 text-[11px] font-bold tracking-[0.14em] uppercase">
          <span className="relative flex size-2.5 shrink-0" aria-hidden>
            <span className="absolute inline-flex size-full animate-ping rounded-full bg-white opacity-75" />
            <span className="relative inline-flex size-2.5 rounded-full bg-white" />
          </span>
          {t("now_badge")} · {view.period} · {n(clock12(view.time.slice(11)))}
        </p>
        <p className="mt-3 pr-6 text-sm text-white/85">{view.heading}</p>
        <div className="mt-1 flex items-end justify-between gap-3">
          <p className="text-2xl leading-tight font-extrabold md:text-[1.7rem]">{top.label}</p>
          <p className="shrink-0 text-4xl leading-none font-black tabular-nums">{n(top.percent.toFixed(0))}%</p>
        </div>
        <div className="mt-3 h-2 overflow-hidden rounded-full bg-white/20" aria-hidden>
          <div className="h-full rounded-full bg-white" style={{ width: `${top.percent}%` }} />
        </div>
        <p className="mt-3 text-sm font-semibold">
          {t("now_then")}{" "}
          <span className="font-normal text-white/85">
            {rest.slice(0, 2).map((x) => `${x.label} ${n(x.percent.toFixed(0))}%`).join(" · ")}
          </span>
        </p>
        {view.few && <p className="mt-2 text-xs text-white/80">{t("now_few")}</p>}
        <p className="mt-3 border-t border-white/15 pt-3 text-[11px] leading-snug text-white/70">{view.note}</p>
        {view.link && (
          <Link href={view.link} className="mt-3 inline-flex items-center gap-1 text-sm font-bold underline-offset-4 hover:underline">
            {whereMode ? t("where_open").replace("{place}", top.label) : t("now_see_all")} <ArrowRight size={15} aria-hidden />
          </Link>
        )}
      </div>
    </aside>
  );
}
