"use client";
/**
 * Frontend (web) · NewsPanel.tsx - the admin's "News" tab ("From the news").
 *
 *  - which newspaper feeds are read (once an hour, by the server) and the last run's numbers
 *  - "Check the feeds now" reads them at once
 *  - every saved story: headline (link), thana, theft type, where the place was found (headline,
 *    summary or story text), and Hide / Show for a story that was matched wrongly
 * Data: GET /api/v1/admin/news, POST /api/v1/admin/news/refresh, PUT /api/v1/admin/news/{id}
 */
import { useCallback, useEffect, useState } from "react";
import { ExternalLink, LoaderCircle, RefreshCw } from "lucide-react";
import { usePrefs } from "@/components/PreferencesProvider";
import type { NewsItem } from "@/components/news/NewsList";
import { api, ApiError } from "@/lib/api";
import { areaName } from "@/lib/areas";
import type { TextKey } from "@/lib/i18n";
import { dhakaTime } from "@/lib/reports";

type Run = { read: number; new: number; known: number; skipped: number; errors: string[]; at: string };
type Answer = { total: number; items: NewsItem[]; feeds: { name: string; url: string }[]; last_run: Run | null };
const FOUND: Record<string, TextKey> = { headline: "news_found_headline", summary: "news_found_summary", story: "news_found_story" };

export function NewsPanel() {
  const { t, lang } = usePrefs();
  const [data, setData] = useState<Answer | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  const load = useCallback(() => {
    api<Answer>("/admin/news").then(setData).catch((e: ApiError) => setMessage(e.message));
  }, []);
  useEffect(() => { load(); }, [load]);

  async function refresh() {
    setBusy(true); setMessage("");
    try {
      const run = await api<Run>("/admin/news/refresh", { method: "POST" });
      setMessage(t("news_run").replace("{read}", String(run.read)).replace("{new}", String(run.new)).replace("{skipped}", String(run.skipped))
        + (run.errors.length ? ` ${run.errors.join("; ")}` : ""));
      load();
    } catch (err) {
      setMessage((err as ApiError).message);
    } finally {
      setBusy(false);
    }
  }

  async function toggle(item: NewsItem) {
    try {
      await api(`/admin/news/${item.id}`, { method: "PUT", body: { hidden: !item.hidden } });
      load();
    } catch (err) {
      setMessage((err as ApiError).message);
    }
  }

  if (!data) return <div className="grid h-40 place-items-center"><LoaderCircle className="animate-spin text-ink-soft" /></div>;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
      <div className="soft-shadow rounded-[1.75rem] bg-surface p-5">
        <h2 className="mb-1 text-sm font-semibold tracking-wide text-ink-soft uppercase">{t("news_title")} · {data.total}</h2>
        <p className="mb-3 text-xs text-ink-soft">{t("news_admin_note")}</p>
        {message && <p role="status" className="mb-3 rounded-xl bg-bg-soft px-3 py-2 text-sm text-ink">{message}</p>}
        {data.items.length === 0 ? <p className="py-6 text-center text-sm text-ink-soft">{t("news_none")}</p> : (
          <ul className="divide-y divide-line">
            {data.items.map((n) => (
              <li key={n.id} className={`flex flex-wrap items-start gap-3 py-3 ${n.hidden ? "opacity-50" : ""}`}>
                <div className="min-w-0 flex-1 basis-72">
                  <a href={n.url} target="_blank" rel="noopener noreferrer" className="text-sm font-medium text-ink hover:underline">
                    {n.title} <ExternalLink size={12} className="inline text-ink-soft" aria-hidden />
                  </a>
                  <p className="mt-1 text-xs text-ink-soft">
                    {areaName(n.area, lang)} · {lang === "bn" ? n.theft_name_bn : n.theft_name_en} · {dhakaTime(n.published_at, lang)} · {n.source_name}
                    {FOUND[n.found_in] && <> · {t(FOUND[n.found_in])}</>}
                  </p>
                </div>
                <button onClick={() => toggle(n)} className={`text-xs font-medium hover:underline ${n.hidden ? "text-primary" : "text-red-700"}`}>
                  {t(n.hidden ? "news_show" : "news_hide")}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="soft-shadow flex h-fit flex-col gap-3 rounded-[1.75rem] bg-surface p-5 text-sm">
        <button onClick={refresh} disabled={busy}
                className="inline-flex items-center justify-center gap-2 rounded-full bg-primary px-4 py-2.5 font-semibold text-on-primary disabled:opacity-60">
          {busy ? <LoaderCircle size={16} className="animate-spin" /> : <RefreshCw size={16} aria-hidden />} {t("news_refresh")}
        </button>
        {data.last_run && (
          <p className="text-xs text-ink-soft">
            {t("news_last").replace("{at}", dhakaTime(data.last_run.at, lang))}{" "}
            {t("news_run").replace("{read}", String(data.last_run.read)).replace("{new}", String(data.last_run.new)).replace("{skipped}", String(data.last_run.skipped))}
          </p>
        )}
        <div>
          <p className="text-xs font-semibold text-ink-soft uppercase">{t("news_feeds")}</p>
          <ul className="mt-1 space-y-1">
            {data.feeds.map((f) => <li key={f.url} className="text-xs text-ink">{f.name}</li>)}
          </ul>
        </div>
        <p className="text-[11px] text-ink-soft">{t("news_rules")}</p>
      </div>
    </div>
  );
}
