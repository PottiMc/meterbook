import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ApiError } from "../api/client";
import { Icon } from "./Icon";
import type { Change } from "../lib/compare";
import { fmtNumber, fmtPercent } from "../lib/format";
import { t } from "../i18n";

/** Shimmering placeholder shapes; screen readers hear `label`. */
export function Skeleton({ label, children }: { label?: string; children?: ReactNode }) {
  return (
    <div className="skeleton" role="status" aria-busy="true">
      <span className="sr-only">{label ?? t("common.loading")}</span>
      {children ?? (
        <>
          <span className="sk sk-title" />
          <span className="sk sk-line" style={{ width: "92%" }} />
          <span className="sk sk-line" style={{ width: "78%" }} />
          <span className="sk sk-line" style={{ width: "54%" }} />
        </>
      )}
    </div>
  );
}

/**
 * Loading state. With a `label` (an action in progress: "checking file …") a spinner and the text;
 * without one a skeleton of a few lines instead of a bare "Loading …".
 */
export function Loading({ label }: { label?: string }) {
  if (!label) return <Skeleton />;
  return (
    <div className="loading" role="status">
      <span className="spinner" aria-hidden="true" />
      {label}
    </div>
  );
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : String(error);
  return (
    <div className="alert alert-error" role="alert">
      <Icon name="warning" size={18} />
      <span>{message}</span>
    </div>
  );
}

export function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: string }) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
}

/** A button that asks for a second click before running `onConfirm`. */
export function ConfirmButton({
  onConfirm,
  children,
  confirmLabel,
  className = "btn btn-danger-ghost",
  disabled,
  title,
}: {
  onConfirm: () => void;
  children: ReactNode;
  confirmLabel?: string;
  className?: string;
  disabled?: boolean;
  title?: string;
}) {
  const [armed, setArmed] = useState(false);
  if (armed) {
    return (
      <span className="confirm">
        <button type="button" className="btn btn-danger btn-sm" onClick={() => { setArmed(false); onConfirm(); }}>
          {confirmLabel ?? t("common.confirm_delete")}
        </button>
        {/* the clicked button is gone: keep the keyboard focus here (on the safe choice) */}
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => setArmed(false)} autoFocus>
          {t("common.cancel")}
        </button>
      </span>
    );
  }
  return (
    <button type="button" className={className} disabled={disabled} title={title} aria-label={title} onClick={() => setArmed(true)}>
      {children}
    </button>
  );
}

/** Small friendly illustration: a soft blob, a card with the icon and three kind-coloured dots. */
export function EmptyArt({ icon, tone = "primary", variant = "card" }: { icon: string; tone?: string; variant?: "card" | "home" | "meters" }) {
  return (
    <svg className={`empty-art tone-${tone}`} viewBox="0 0 148 116" aria-hidden="true">
      <path className="ea-blob" d="M22 64c-6-25 13-48 40-52 22-3 34 8 52 9 18 1 32 14 30 35-2 24-21 38-45 43-29 6-46 3-62-6C25 86 25 77 22 64Z" />
      {variant === "home" ? (
        <g>
          <path className="ea-card" strokeWidth="1.5" d="M44 58 74 34l30 24v30a4 4 0 0 1-4 4H48a4 4 0 0 1-4-4Z" />
          <rect className="ea-line" x="66" y="70" width="16" height="22" rx="3" fill="none" strokeWidth="1.5" />
          <circle className="ea-dot-a" cx="56" cy="66" r="4" />
          <circle className="ea-dot-b" cx="92" cy="66" r="4" />
        </g>
      ) : (
        <g>
          <rect className="ea-card" x="38" y="28" width="72" height="62" rx="12" strokeWidth="1.5" />
          <line className="ea-line" x1="50" y1="76" x2="98" y2="76" strokeWidth="5" strokeLinecap="round" />
          {variant === "meters" ? (
            <>
              <circle className="ea-dot-a" cx="56" cy="51" r="7" />
              <circle className="ea-dot-b" cx="74" cy="51" r="7" />
              <circle className="ea-dot-c" cx="92" cy="51" r="7" />
            </>
          ) : (
            <foreignObject x="58" y="34" width="32" height="32">
              <span className="empty-art-icon">
                <Icon name={icon} size={28} />
              </span>
            </foreignObject>
          )}
        </g>
      )}
      <path className="ea-spark" d="M118 22v8M114 26h8M30 92v6M27 95h6" strokeWidth="1.8" strokeLinecap="round" fill="none" />
    </svg>
  );
}

export function EmptyState({
  icon,
  title,
  children,
  tone = "primary",
  art,
}: {
  icon: string;
  title: string;
  children?: ReactNode;
  tone?: string;
  /** illustration variant (default: the icon on a card) */
  art?: "card" | "home" | "meters";
}) {
  return (
    <div className="empty">
      <EmptyArt icon={icon} tone={tone} variant={art ?? "card"} />
      <h2>{title}</h2>
      {children}
    </div>
  );
}

/** True for a 404 from the API (meter, contract … that does not exist). */
export const isNotFound = (error: unknown): boolean => error instanceof ApiError && error.status === 404;

/** Friendly "not found" state with the (translated) server message and a way back. */
export function NotFound({ error, title, to = "/", linkLabel }: { error?: unknown; title?: string; to?: string; linkLabel?: string }) {
  const message = error instanceof Error ? error.message : null;
  return (
    <EmptyState icon="search" tone="neutral" title={title ?? t("common.not_found.title")}>
      <p>{message && message !== title ? message : t("common.not_found.text")}</p>
      <div className="empty-actions">
        <Link to={to} className="btn btn-primary">
          <Icon name="back" size={18} /> {linkLabel ?? t("common.not_found.to_overview")}
        </Link>
      </div>
    </EmptyState>
  );
}

/** Section heading with an icon; optional action on the right. */
export function SectionHeader({
  icon,
  title,
  sub,
  action,
  as: Tag = "h2",
}: {
  icon: string;
  title: ReactNode;
  sub?: ReactNode;
  action?: ReactNode;
  as?: "h2" | "h3";
}) {
  return (
    <header className="section-head">
      <span className="section-head-icon">
        <Icon name={icon} size={18} />
      </span>
      <div className="section-head-text">
        <Tag>{title}</Tag>
        {sub && <p className="muted small">{sub}</p>}
      </div>
      {action && <div className="section-head-action">{action}</div>}
    </header>
  );
}

/**
 * Change vs. the previous year/period as a pill (rules in lib/compare.ts). Rising consumption is
 * bad (red), falling good (green); `inverse` flips it (feed-in). "About the same" and small-base
 * changes (absolute amount) stay neutral.
 */
export function TrendChip({
  change,
  pct,
  unit = "",
  inverse = false,
  title: titleProp,
  label,
  suffix,
  sameText: sameTextProp,
}: {
  /** result of compareChange(); takes precedence over `pct` */
  change?: Change | null;
  /** plain percentage (when no reference is known) */
  pct?: number | null;
  /** unit of an absolute difference */
  unit?: string;
  inverse?: boolean;
  title?: string;
  /** text before the number, e.g. "weather-adjusted" */
  label?: string;
  /** text after the number, e.g. "consumption vs. last year" */
  suffix?: string;
  /** text for "about the same", e.g. "≈ as previous period" */
  sameText?: string;
}) {
  const title = titleProp ?? t("common.trend.title");
  const sameText = sameTextProp ?? t("common.trend.same");
  const c: Change | null = change !== undefined ? change : pct === null || pct === undefined ? null : Math.abs(pct) < 0.5 ? { kind: "same" } : { kind: "pct", pct, diff: pct };
  if (!c) return null;
  if (c.kind === "same") {
    return (
      <span className="trend-chip tone-neutral" title={title}>
        {label && <span className="trend-chip-label">{label}&nbsp;</span>}
        {sameText}
      </span>
    );
  }
  const up = c.diff > 0;
  const tone = c.kind === "abs" ? "neutral" : up === inverse ? "good" : "bad";
  const abs = c.kind === "pct" ? Math.abs(c.pct) : Math.abs(c.diff);
  return (
    <span className={`trend-chip tone-${tone}`} title={title}>
      {label && <span className="trend-chip-label">{label}&nbsp;</span>}
      {up ? "+" : "−"}
      {c.kind === "pct" ? fmtPercent(abs, abs >= 10 ? 0 : 1) : `${fmtNumber(abs, abs >= 100 ? 0 : abs >= 10 ? 1 : 2)}${unit ? ` ${unit}` : ""}`}
      {suffix && <span className="trend-chip-label">&nbsp;{suffix}</span>}
    </span>
  );
}

/** Accessible on/off switch (a styled checkbox). */
export function Switch({
  checked,
  onChange,
  label,
  hint,
  disabled,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: ReactNode;
  hint?: ReactNode;
  disabled?: boolean;
}) {
  return (
    <label className={`switch-row ${disabled ? "is-disabled" : ""}`}>
      <span className="switch-text">
        <span>{label}</span>
        {hint && <small className="hint">{hint}</small>}
      </span>
      <input
        type="checkbox"
        role="switch"
        className="switch"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
      />
    </label>
  );
}

/** Icon tabs as a segmented control (in-page, not routed). */
export function IconTabs<T extends string>({
  value,
  onChange,
  items,
  label,
}: {
  value: T;
  onChange: (v: T) => void;
  items: { value: T; label: string; icon: string }[];
  label: string;
}) {
  return (
    <div className="segmented icon-tabs" role="tablist" aria-label={label}>
      {items.map((it) => (
        <button
          key={it.value}
          type="button"
          role="tab"
          aria-selected={it.value === value}
          className={it.value === value ? "active" : ""}
          onClick={() => onChange(it.value)}
        >
          <Icon name={it.icon} size={18} />
          {it.label}
        </button>
      ))}
    </div>
  );
}
