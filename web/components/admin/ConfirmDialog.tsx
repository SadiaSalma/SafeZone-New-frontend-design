"use client";
/**
 * ConfirmDialog.tsx - the "are you sure?" box used by the admin's Users and Reports tabs
 * (ban, remove staff, remove a fake report, delete a report). Same look as the review decisions.
 * Click outside or press Cancel to close; the red button runs onConfirm.
 */
import { type ReactNode } from "react";
import { createPortal } from "react-dom";
import { LoaderCircle, X } from "lucide-react";
import { usePrefs } from "@/components/PreferencesProvider";

export function ConfirmDialog({ title, children, confirm, ready = true, busy, problem, onConfirm, onClose }: {
  title: string; children?: ReactNode; confirm: string; ready?: boolean; busy: boolean; problem: string;
  onConfirm: () => void; onClose: () => void;
}) {
  const { t } = usePrefs();
  return createPortal(
    <div role="dialog" aria-modal="true" aria-labelledby="confirm-title"
         className="fixed inset-0 z-50 grid place-items-center bg-black/50 p-4 backdrop-blur-sm" onClick={onClose}>
      <div className="rise w-full max-w-lg rounded-[1.75rem] bg-surface p-6 shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="mb-4 flex items-start justify-between gap-4">
          <h2 id="confirm-title" className="text-xl font-semibold text-ink">{title}</h2>
          <button onClick={onClose} aria-label={t("close")} className="text-ink-soft hover:text-ink"><X size={20} /></button>
        </div>
        {children}
        {problem && <p role="alert" className="mt-3 rounded-2xl bg-red-50 px-4 py-2.5 text-sm text-red-800">{problem}</p>}
        <div className="mt-6 flex justify-end gap-2">
          <button onClick={onClose} className="rounded-full px-5 py-2.5 text-sm text-ink-soft hover:text-ink">{t("cancel")}</button>
          <button onClick={onConfirm} disabled={!ready || busy}
                  className="inline-flex items-center gap-2 rounded-full bg-red-600 px-6 py-2.5 text-sm font-semibold text-white hover:bg-red-700 disabled:opacity-40">
            {busy && <LoaderCircle size={16} className="animate-spin" aria-hidden />} {confirm}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}

/** The text box style used inside the dialogs and admin forms. */
export const FIELD = "mt-1 w-full rounded-xl border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-primary focus:outline-none";
