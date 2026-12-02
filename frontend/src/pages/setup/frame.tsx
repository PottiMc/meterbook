// Shared pieces of the setup assistant: step layout, actions, field-error context, saving the setup.

import { useCallback, useMemo, useState, type ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { DERIVED, keys } from "../../api/hooks";
import type { PropertySetupIn, SetupV2, Validity } from "../../api/types";
import { Icon } from "../../components/Icon";
import { validityState, type Errors } from "../../lib/household";
import { t } from "../../i18n";

/** The question steps between welcome and summary, in order. */
export const STEPS = [
  { id: "property", icon: "building" },
  { id: "heating", icon: "radiator" },
  { id: "household", icon: "users" },
  { id: "meters", icon: "gauge" },
  { id: "bills", icon: "receipt" },
  { id: "ha", icon: "ha" },
  { id: "location", icon: "mapPin" },
] as const;

export type QuestionStep = (typeof STEPS)[number]["id"];
/** Name of a step in the active language. */
export const stepTitle = (id: QuestionStep): string => t(`setup.step.${id}.title`);
/** One-line description of a step (welcome page). */
export const stepSub = (id: QuestionStep): string => t(`setup.step.${id}.sub`);
export type StepId = "start" | QuestionStep | "done";
export const isQuestionStep = (v: unknown): v is QuestionStep => STEPS.some((s) => s.id === v);

export interface StepProps {
  /** null only before the property step has created a property */
  propertyId: number | null;
  next: () => void;
  back: () => void;
}

export function StepHead({ icon, title, lead }: { icon: string; title: ReactNode; lead?: ReactNode }) {
  return (
    <header className="wiz-head">
      <span className="wiz-head-icon" aria-hidden="true">
        <Icon name={icon} size={26} />
      </span>
      <div>
        <h1>{title}</h1>
        {lead && <p className="muted">{lead}</p>}
      </div>
    </header>
  );
}

/** Bottom bar of a step: back · (skip) · primary. The primary button submits the step's form. */
export function StepActions({
  onBack,
  onSkip,
  skipLabel,
  submitLabel,
  pending = false,
  disabled = false,
}: {
  onBack?: () => void;
  onSkip?: () => void;
  skipLabel?: string;
  submitLabel?: ReactNode;
  pending?: boolean;
  disabled?: boolean;
}) {
  return (
    <div className="wiz-actions">
      {onBack ? (
        <button type="button" className="btn btn-ghost" onClick={onBack} disabled={pending}>
          <Icon name="back" size={18} /> {t("setup.back")}
        </button>
      ) : (
        <span />
      )}
      <div className="wiz-actions-main">
        {onSkip && (
          <button type="button" className="btn btn-ghost" onClick={onSkip} disabled={pending}>
            {skipLabel ?? t("setup.skip")}
          </button>
        )}
        <button type="submit" className="btn btn-primary" disabled={pending || disabled}>
          {pending ? t("setup.saving") : (submitLabel ?? t("setup.next"))}
          {!pending && <Icon name="arrowRight" size={18} />}
        </button>
      </div>
    </div>
  );
}

/** Errors the household form fields report (text they cannot read as a number). */
export function useFieldErrors() {
  const [errors, setErrors] = useState<Errors>({});
  const report = useCallback((path: string, msg: string | null) => {
    setErrors((prev) => {
      if ((prev[path] ?? null) === msg) return prev;
      const next = { ...prev };
      if (msg) next[path] = msg;
      else delete next[path];
      return next;
    });
  }, []);
  const ctx = useMemo(() => ({ errors, report }), [errors, report]);
  return { ctx, invalid: Object.keys(errors).length > 0 };
}

/** Index of the entry running today (open end, already started), -1 if none. */
export function runningIndex<T extends Validity>(items: T[], today: string): number {
  return items.findIndex((i) => !i.until && validityState(i, today) !== "future");
}

/**
 * Change the saved household setup of a property: loads the latest setup, applies `change`
 * and saves it only if something changed.
 */
export function useSetupSaver() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ propertyId, change, extra }: { propertyId: number; change: (s: SetupV2) => SetupV2; extra?: Omit<PropertySetupIn, "setup"> }) => {
      const current = await qc.fetchQuery({ queryKey: keys.setup(propertyId), queryFn: () => api.setup(propertyId) });
      const next = change(current.setup);
      if (JSON.stringify(next) === JSON.stringify(current.setup) && !extra) return current;
      return api.updateSetup(propertyId, { setup: next, ...extra });
    },
    onSuccess: (data, { propertyId }) => {
      qc.setQueryData(keys.setup(propertyId), data);
      for (const queryKey of DERIVED) void qc.invalidateQueries({ queryKey });
    },
  });
}
