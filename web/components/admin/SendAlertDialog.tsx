"use client";
/**
 * SendAlertDialog.tsx - the admin's "Send alert" window (review page after approving, and Admin -> Reports).
 *
 *  1. Write:   shows the alert MESSAGE that will go out (English + Bangla), ready to read or edit.
 *              GET /api/v1/admin/reports/{id}/send-alert  -> {text_en, text_bn, problems, can_send}
 *  2. Send:    POST /api/v1/admin/reports/{id}/send-alert (the backend checks the text for private details again)
 *  3. Sent:    the alert job sends it within seconds; we ask GET /api/v1/admin/reports/{id}/alert every 1.5 s
 *              and then show "Message sent" with how far it reached: phones + towers (simulated network),
 *              browser notifications and SMS.
 */
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { BellRing, CircleCheck, LoaderCircle, TriangleAlert, X } from "lucide-react";
import { usePrefs } from "@/components/PreferencesProvider";
import { api, ApiError } from "@/lib/api";
import { FIELD } from "@/components/admin/ConfirmDialog";

type Problem = { message: string };
type Draft = { text_en: string; text_bn: string; problems: { en: Problem[]; bn: Problem[] }; can_send: boolean };
type Result = {
  status: "queued" | "sending" | "sent" | "failed"; text_en: string; text_bn: string; towers: number; phones: number;
  push_sent: number; sms_sent: number; sms_failed: number; seconds_to_send: number | null; last_error: string;
};
type Stage = "write" | "sending" | "sent" | "failed" | "slow";
const MAX = 400; // the backend's limit for one alert text (fits one phone screen)

export function SendAlertDialog({ reportId, onClose, onSent }: {
  reportId: string;
  onClose: (sent: boolean) => void; // sent = the alert was queued (even if the window closes before it is out)
  onSent?: () => void;
}) {
  const { t, lang } = usePrefs();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [en, setEn] = useState("");
  const [bn, setBn] = useState("");
  const [stage, setStage] = useState<Stage>("write");
  const [result, setResult] = useState<Result | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [fields, setFields] = useState<Record<string, string>>({});
  const queued = useRef(false);

  useEffect(() => {
    api<Draft>(`/admin/reports/${reportId}/send-alert`)
      .then((d) => { setDraft(d); setEn(d.text_en); setBn(d.text_bn); })
      .catch((e: ApiError) => setProblem(e.message));
  }, [reportId]);

  // After sending: ask how far it reached until the alert job is done (about 30 s at most)
  useEffect(() => {
    if (stage !== "sending") return;
    let tries = 0;
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    const look = () => api<Result>(`/admin/reports/${reportId}/alert`).then((r) => {
      if (stop) return;
      setResult(r);
      if (r.status === "sent") setStage("sent");
      else if (r.status === "failed") setStage("failed");
      else if (++tries >= 20) setStage("slow");
      else timer = setTimeout(look, 1500);
    }).catch(() => { if (!stop) setStage("slow"); });
    timer = setTimeout(look, 800);
    return () => { stop = true; clearTimeout(timer); };
  }, [stage, reportId]);

  async function send() {
    setBusy(true);
    setProblem("");
    setFields({});
    try {
      const edited = draft && (en !== draft.text_en || bn !== draft.text_bn);
      await api(`/admin/reports/${reportId}/send-alert`, { method: "POST", body: edited ? { text_en: en, text_bn: bn } : {} });
      queued.current = true;
      onSent?.();
      setStage("sending");
    } catch (e) {
      const error = e as ApiError;
      setProblem(error.message);
      setFields(error.fields ?? {});
    } finally {
      setBusy(false);
    }
  }

  const close = () => onClose(queued.current);
  const warn = (list?: Problem[]) => list?.map((p) => p.message).join(" ");
  const sentText = result ? (lang === "bn" ? result.text_bn : result.text_en) : "";

  return createPortal(
    <div role="dialog" aria-modal="true" aria-labelledby="send-alert-title"
         className="fixed inset-0 z-50 grid place-items-center bg-black/50 p-4 backdrop-blur-sm" onClick={stage === "write" ? close : undefined}>
      <div className="rise max-h-[90svh] w-full max-w-lg overflow-y-auto rounded-[1.75rem] bg-surface p-6 shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="mb-4 flex items-start justify-between gap-4">
          <h2 id="send-alert-title" className="flex items-center gap-2 text-xl font-semibold text-ink">
            <BellRing size={20} className="text-red-600" aria-hidden /> {stage === "sent" ? t("sa_sent_title") : t("sa_title")}
          </h2>
          <button onClick={close} aria-label={t("close")} className="text-ink-soft hover:text-ink"><X size={20} /></button>
        </div>

        {stage === "write" && (
          !draft ? (
            problem ? <p role="alert" className="rounded-2xl bg-red-50 px-4 py-2.5 text-sm text-red-800">{problem}</p>
              : <div className="grid h-32 place-items-center"><LoaderCircle className="animate-spin text-ink-soft" /></div>
          ) : (
            <>
              <p className="text-sm text-ink-soft">{t("sa_sub")}</p>
              <label className="mt-4 block text-sm font-medium text-ink">
                {t("sa_en")}
                <textarea value={en} onChange={(e) => setEn(e.target.value)} maxLength={MAX} rows={4} className={FIELD} />
              </label>
              <p className="mt-0.5 flex justify-between gap-2 text-xs">
                <span className="text-red-700">{fields.text_en || (en === draft.text_en ? warn(draft.problems.en) : "")}</span>
                <span className="shrink-0 text-ink-soft">{en.length}/{MAX}</span>
              </p>
              <label className="mt-3 block text-sm font-medium text-ink">
                {t("sa_bn")}
                <textarea value={bn} onChange={(e) => setBn(e.target.value)} maxLength={MAX} rows={4} className={FIELD} />
              </label>
              <p className="mt-0.5 flex justify-between gap-2 text-xs">
                <span className="text-red-700">{fields.text_bn || (bn === draft.text_bn ? warn(draft.problems.bn) : "")}</span>
                <span className="shrink-0 text-ink-soft">{bn.length}/{MAX}</span>
              </p>
              {!draft.can_send && <p className="mt-3 rounded-2xl bg-amber-50 px-4 py-2.5 text-sm text-amber-900">{t("sa_cannot")}</p>}
              {problem && <p role="alert" className="mt-3 rounded-2xl bg-red-50 px-4 py-2.5 text-sm text-red-800">{problem}</p>}
              <div className="mt-6 flex justify-end gap-2">
                <button onClick={close} className="rounded-full px-5 py-2.5 text-sm text-ink-soft hover:text-ink">{t("send_alert_later")}</button>
                <button onClick={send} disabled={busy || !draft.can_send || !en.trim() || !bn.trim()}
                        className="inline-flex items-center gap-2 rounded-full bg-red-600 px-6 py-2.5 text-sm font-semibold text-white shadow hover:bg-red-700 disabled:opacity-40">
                  {busy ? <LoaderCircle size={16} className="animate-spin" aria-hidden /> : <BellRing size={16} aria-hidden />} {t("sa_send")}
                </button>
              </div>
            </>
          )
        )}

        {stage === "sending" && (
          <div className="grid place-items-center gap-3 py-8 text-center">
            <LoaderCircle size={36} className="animate-spin text-red-600" aria-hidden />
            <p role="status" className="text-sm text-ink">{t("sa_sending")}</p>
          </div>
        )}

        {stage === "sent" && result && (
          <div role="status">
            <div className="flex items-start gap-3 rounded-2xl bg-emerald-50 p-4 text-emerald-900">
              <CircleCheck size={26} className="mt-0.5 shrink-0" aria-hidden />
              <div className="text-sm">
                <p className="font-semibold">{t("sa_sent_body").replace("{phones}", String(result.phones)).replace("{towers}", String(result.towers))}</p>
                <ul className="mt-1.5 list-disc space-y-0.5 pl-4">
                  <li>{t("sa_push").replace("{n}", String(result.push_sent))}</li>
                  <li>{t("sa_sms").replace("{n}", String(result.sms_sent))}
                    {result.sms_failed > 0 && ` · ${t("sa_sms_failed").replace("{n}", String(result.sms_failed))}`}</li>
                  {result.seconds_to_send != null && <li>{t("sa_seconds").replace("{s}", String(result.seconds_to_send))}</li>}
                </ul>
              </div>
            </div>
            <p className="mt-4 text-xs font-medium tracking-wide text-ink-soft uppercase">{t("sa_message_sent")}</p>
            <p className="mt-1 rounded-2xl bg-bg-soft px-4 py-3 text-sm text-ink">{sentText}</p>
          </div>
        )}

        {(stage === "failed" || stage === "slow") && (
          <p role="alert" className={`flex items-start gap-2 rounded-2xl px-4 py-3 text-sm ${stage === "failed" ? "bg-red-50 text-red-800" : "bg-amber-50 text-amber-900"}`}>
            <TriangleAlert size={18} className="mt-0.5 shrink-0" aria-hidden />
            {stage === "failed" ? t("sa_failed").replace("{why}", result?.last_error || "?") : t("sa_slow")}
          </p>
        )}

        {stage !== "write" && stage !== "sending" && (
          <div className="mt-6 flex justify-end">
            <button onClick={close} className="rounded-full bg-primary px-6 py-2.5 text-sm font-semibold text-on-primary">{t("sa_done")}</button>
          </div>
        )}
      </div>
    </div>,
    document.body,
  );
}
