"use client";
/**
 * Frontend (web) · /notifications - "Get alerts": choose your areas, then how alerts reach you.
 *
 *  1. Choose up to 10 areas (thanas; a ward followed from its Area page shows here too).
 *  2. Choose Notification (this browser, no account needed), SMS (your verified number, needs a log-in) or both.
 *  Save: Notification -> lib/push.ts follow()/stopAll() (POST /api/v1/push/subscribe | /unsubscribe)
 *        SMS          -> PUT /api/v1/push/sms {areas, lang} (an empty list stops SMS alerts)
 * ?area=<code> picks that area to start with (the link on an Area page).
 */
import Image from "next/image";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { BellRing, Check, LoaderCircle, MessageSquareText, Search, X } from "lucide-react";
import busyNightStreet from "@/public/images/alerts-busy-night-street.jpg";
import { useAuth } from "@/components/AuthProvider";
import { usePrefs } from "@/components/PreferencesProvider";
import { api, ApiError } from "@/lib/api";
import { areaName, type Area } from "@/lib/areas";
import { currentFollow, follow, pushSupport, stopAll, type Support } from "@/lib/push";

type SmsInfo = { areas: Area[]; lang: "en" | "bn"; phone_masked: string; phone_verified: boolean; max_areas: number };
const MAX_AREAS = 10;

export default function NotificationsPage() {
  const { t, lang } = usePrefs();
  const { user, loading } = useAuth();
  const [thanas, setThanas] = useState<Area[]>([]);
  const [chosen, setChosen] = useState<Area[]>([]);
  const [search, setSearch] = useState("");
  const [support, setSupport] = useState<Support | null>(null);
  const [push, setPush] = useState(false);
  const [sms, setSms] = useState(false);
  const [smsInfo, setSmsInfo] = useState<SmsInfo | null>(null);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  // What this browser and this account already get, merged into one list of areas
  useEffect(() => {
    if (loading) return;
    let current = true;
    const s = pushSupport();
    Promise.all([
      api<{ areas: Area[] }>("/areas?type=thana").then((a) => a.areas).catch(() => [] as Area[]),
      s === "ok" ? currentFollow().catch(() => ({ endpoint: null, areas: [] as Area[] })) : Promise.resolve({ endpoint: null, areas: [] as Area[] }),
      user ? api<SmsInfo>("/push/sms").catch(() => null) : Promise.resolve(null),
    ]).then(([all, browser, mine]) => {
      if (!current) return;
      const merged = new Map<string, Area>();
      [...browser.areas, ...(mine?.areas ?? [])].forEach((a) => merged.set(a.code, a));
      const wanted = new URLSearchParams(window.location.search).get("area");
      const start = wanted ? all.find((a) => a.code === wanted) : undefined;
      if (start && merged.size < MAX_AREAS) merged.set(start.code, start);
      setThanas(all);
      setSupport(s);
      setChosen([...merged.values()]);
      setPush(browser.areas.length > 0 || (!mine?.areas.length && s === "ok"));
      setSms((mine?.areas.length ?? 0) > 0);
      setSmsInfo(mine);
      setReady(true);
    });
    return () => { current = false; };
  }, [loading, user]);

  const list = useMemo(() => {
    const words = search.trim().toLowerCase();
    return thanas.filter((a) => !words || a.name_en.toLowerCase().includes(words) || a.name_bn.includes(search.trim()));
  }, [thanas, search]);

  const isChosen = (code: string) => chosen.some((a) => a.code === code);
  const toggleArea = (area: Area) => {
    setMessage(null);
    setChosen((old) => (old.some((a) => a.code === area.code) ? old.filter((a) => a.code !== area.code)
      : old.length >= MAX_AREAS ? old : [...old, area]));
  };
  const smsAllowed = !!user && !!smsInfo?.phone_verified;

  async function save() {
    setMessage(null);
    if ((push || sms) && chosen.length === 0) return setMessage({ ok: false, text: t("na_need_area") });
    if (chosen.length > 0 && !push && !sms) return setMessage({ ok: false, text: t("na_need_way") });
    setBusy(true);
    const codes = push || sms ? chosen.map((a) => a.code) : [];
    try {
      if (support === "ok") {
        if (push && codes.length) await follow(codes, lang);
        else await stopAll();
      }
      if (user && smsInfo) await api("/push/sms", { method: "PUT", body: { areas: sms ? codes : [], lang } });
      const how = [push && t("na_push"), sms && t("na_sms")].filter(Boolean).join(" + ");
      setMessage({ ok: true, text: codes.length ? t("na_saved").replace("{n}", String(codes.length)).replace("{how}", how) : t("na_stopped") });
    } catch (e) {
      const why = (e as Error).message;
      if (why === "denied") { setSupport("denied"); setMessage({ ok: false, text: t("follow_denied") }); }
      else if (why === "off") setMessage({ ok: false, text: t("follow_off") });
      else setMessage({ ok: false, text: e instanceof ApiError ? e.message : t("na_failed") });
    } finally {
      setBusy(false);
    }
  }

  const pushProblem = support && support !== "ok"
    ? t(({ unsupported: "follow_unsupported", ios_home_screen: "follow_ios", denied: "follow_denied", off: "follow_off" } as const)[support])
    : "";

  return (
    <>
      <section data-photo-hero className="relative -mt-16 h-[34svh] min-h-[280px] overflow-hidden bg-black">
        <Image src={busyNightStreet} alt="A busy Dhaka street at night with people, rickshaws and shop lights" fill preload
               placeholder="blur" sizes="100vw" className="drift object-cover" />
        <div className="absolute inset-0 bg-gradient-to-b from-black/70 via-black/45 to-bg" />
        <div className="rise relative mx-auto flex h-full max-w-3xl flex-col justify-end px-4 pb-10 text-white [text-shadow:0_2px_14px_rgb(0_0_0/0.65)]">
          <p className="mb-3 inline-flex w-fit items-center gap-1.5 rounded-full bg-white/15 px-3 py-1 text-xs backdrop-blur-md">
            <BellRing size={13} aria-hidden /> {t("na_badge")}
          </p>
          <h1 className="text-4xl font-semibold md:text-5xl">{t("na_title")}</h1>
          <p className="mt-2 max-w-xl text-white/80">{t("na_sub")}</p>
        </div>
      </section>

      <section className="mx-auto mt-6 max-w-3xl space-y-4 px-4 pb-10">
        {!ready ? (
          <div className="grid h-40 place-items-center"><LoaderCircle className="animate-spin text-ink-soft" /></div>
        ) : (
          <>
            {/* 1. Areas */}
            <div className="soft-shadow rounded-[1.75rem] bg-surface p-5">
              <h2 className="font-semibold text-ink">{t("na_step_areas")}</h2>
              <p className="mt-0.5 text-xs text-ink-soft">{t("na_areas_hint").replace("{n}", String(MAX_AREAS))}</p>

              <div className="mt-3 flex min-h-9 flex-wrap gap-2">
                {chosen.length === 0 && <p className="text-sm text-ink-soft">{t("na_chosen_none")}</p>}
                {chosen.map((a) => (
                  <button key={a.code} onClick={() => toggleArea(a)} aria-label={t("na_remove").replace("{area}", areaName(a, lang))}
                          className="inline-flex items-center gap-1.5 rounded-full bg-primary px-3 py-1.5 text-xs font-medium text-on-primary">
                    {areaName(a, lang)} <X size={13} aria-hidden />
                  </button>
                ))}
              </div>

              <label className="mt-3 flex items-center gap-2 rounded-full border border-line bg-bg px-3 py-2 text-sm">
                <Search size={15} className="shrink-0 text-ink-soft" aria-hidden />
                <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t("na_search")} aria-label={t("na_search")}
                       className="w-full min-w-0 bg-transparent text-ink placeholder:text-ink-soft focus:outline-none" />
              </label>
              <ul className="mt-3 grid max-h-64 grid-cols-2 gap-1.5 overflow-y-auto pr-1 sm:grid-cols-3">
                {list.map((a) => {
                  const on = isChosen(a.code);
                  const full = !on && chosen.length >= MAX_AREAS;
                  return (
                    <li key={a.code}>
                      <button onClick={() => toggleArea(a)} disabled={full} aria-pressed={on}
                              className={`flex w-full items-center gap-2 rounded-xl border px-3 py-2 text-left text-sm transition disabled:opacity-40 ${
                                on ? "border-primary bg-primary/10 text-ink" : "border-line text-ink hover:border-primary"}`}>
                        <span className={`grid size-4 shrink-0 place-items-center rounded border ${on ? "border-primary bg-primary text-on-primary" : "border-line"}`}>
                          {on && <Check size={11} aria-hidden />}
                        </span>
                        <span className="truncate">{areaName(a, lang)}</span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>

            {/* 2. How */}
            <div className="soft-shadow rounded-[1.75rem] bg-surface p-5">
              <h2 className="font-semibold text-ink">{t("na_step_how")}</h2>
              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                <Choice on={push} disabled={support !== "ok"} onClick={() => { setPush(!push); setMessage(null); }}
                        icon={<BellRing size={20} aria-hidden />} title={t("na_push")} text={t("na_push_sub")} problem={pushProblem} />
                <Choice on={sms && smsAllowed} disabled={!smsAllowed} onClick={() => { setSms(!sms); setMessage(null); }}
                        icon={<MessageSquareText size={20} aria-hidden />} title={t("na_sms")}
                        text={smsAllowed ? t("na_sms_sub").replace("{phone}", smsInfo?.phone_masked ?? "") : ""}
                        problem={!user ? "" : !smsAllowed ? t("na_sms_unverified") : ""}
                        extra={!user ? <Link href="/login" className="text-primary underline">{t("na_sms_login")}</Link> : null} />
              </div>
            </div>

            {message && (
              <p role={message.ok ? "status" : "alert"}
                 className={`rounded-2xl px-4 py-3 text-sm ${message.ok ? "bg-emerald-50 text-emerald-900" : "bg-red-50 text-red-800"}`}>
                {message.text}
              </p>
            )}
            <button onClick={save} disabled={busy}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-full bg-primary px-5 py-3 text-sm font-semibold text-on-primary shadow-lg transition hover:scale-[1.01] disabled:opacity-60">
              {busy && <LoaderCircle size={17} className="animate-spin" aria-hidden />} {t("na_save")}
            </button>
          </>
        )}
      </section>
    </>
  );
}

/** One way to get alerts: a big tick-box card. */
function Choice({ on, disabled, onClick, icon, title, text, problem, extra }: {
  on: boolean; disabled: boolean; onClick: () => void; icon: React.ReactNode; title: string; text: string;
  problem: string; extra?: React.ReactNode;
}) {
  return (
    <div className={`rounded-2xl border p-4 transition ${on ? "border-primary bg-primary/10" : "border-line"}`}>
      <button onClick={onClick} disabled={disabled} aria-pressed={on}
              className="flex w-full items-start gap-3 text-left disabled:cursor-not-allowed disabled:opacity-50">
        <span className={`grid size-10 shrink-0 place-items-center rounded-xl ${on ? "bg-primary text-on-primary" : "bg-bg-soft text-ink"}`}>{icon}</span>
        <span className="min-w-0 flex-1">
          <span className="flex items-center justify-between gap-2 font-semibold text-ink">
            {title}
            <span className={`grid size-5 place-items-center rounded-md border ${on ? "border-primary bg-primary text-on-primary" : "border-line"}`}>
              {on && <Check size={13} aria-hidden />}
            </span>
          </span>
          {text && <span className="mt-0.5 block text-xs text-ink-soft">{text}</span>}
        </span>
      </button>
      {problem && <p className="mt-2 text-xs text-amber-800">{problem}</p>}
      {extra && <p className="mt-2 text-xs">{extra}</p>}
    </div>
  );
}
