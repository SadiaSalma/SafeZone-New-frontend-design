"use client";
/**
 * Frontend (web) · NewsList.tsx - "From the news": Dhaka thefts reported by newspapers.
 *
 * NOT verified by SafeZone, so it always looks different from SafeZone's own alerts (dashed border,
 * a "Not verified" note) and every story links to the newspaper's own page (opens in a new tab).
 * Only the headline, date, place and theft type are shown; the story itself stays on the newspaper's site.
 *
 *   <NewsList />               all of Dhaka (alerts page)
 *   <NewsList area={code} />   one thana (area page); shows nothing when that thana has no stories
 * Data: GET /api/v1/public/news?area=&days= (read from the newspapers' RSS feeds once an hour).
 */
import { useEffect, useState } from "react";
import { ExternalLink, MapPin, Newspaper } from "lucide-react";
import { usePrefs } from "@/components/PreferencesProvider";
import { api } from "@/lib/api";
import { areaName } from "@/lib/areas";
import { dhakaTime } from "@/lib/reports";

export type NewsItem = { id: string; source_name: string; url: string; title: string; published_at: string; theft_type: string;
  theft_name_en: string; theft_name_bn: string; area: { code: string | null; name_en: string; name_bn: string }; found_in: string; hidden: boolean };

export function NewsList({ area, days = 30 }: { area?: string; days?: 7 | 30 | 90 }) {
  const { t, lang } = usePrefs();
  const [items, setItems] = useState<NewsItem[] | null>(null);

  useEffect(() => {
    let current = true;
    const query = new URLSearchParams({ days: String(days), ...(area ? { area } : {}) });
    api<{ items: NewsItem[] }>(`/public/news?${query}`).then((d) => current && setItems(d.items)).catch(() => current && setItems([]));
    return () => { current = false; };
  }, [area, days]);

  if (!items || (area && items.length === 0)) return null;
  return (
    <section className="rise rounded-[1.75rem] border-2 border-dashed border-line bg-surface/70 p-5">
      <h2 className="flex items-center gap-2 font-semibold text-ink"><Newspaper size={18} aria-hidden /> {t("news_title")}</h2>
      <p className="mt-1 text-xs text-ink-soft">{t("news_note")}</p>
      {items.length === 0 ? (
        <p className="mt-4 text-sm text-ink-soft">{t("news_none")}</p>
      ) : (
        <ul className="mt-3 divide-y divide-line">
          {items.map((n) => (
            <li key={n.id} className="py-3">
              <a href={n.url} target="_blank" rel="noopener noreferrer" className="group block">
                <p className="text-sm font-medium text-ink group-hover:underline">
                  {n.title} <ExternalLink size={12} className="inline align-baseline text-ink-soft" aria-hidden />
                </p>
                <p className="mt-1 flex flex-wrap items-center gap-x-3 text-xs text-ink-soft">
                  <span className="rounded-full bg-bg-soft px-2 py-0.5 text-ink">{lang === "bn" ? n.theft_name_bn : n.theft_name_en}</span>
                  {!area && n.area.code && <span className="inline-flex items-center gap-1"><MapPin size={12} aria-hidden />{areaName(n.area, lang)}</span>}
                  <span>{dhakaTime(n.published_at, lang)}</span>
                  <span>{n.source_name}</span>
                </p>
              </a>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
