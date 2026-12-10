import { createContext, useContext, useEffect, useId, useState, type ReactNode } from "react";
import type { Validity } from "../../api/types";
import { Icon } from "../../components/Icon";
import { t } from "../../i18n";
import { fmtInput, fmtNumber, parseDecimal } from "../../lib/format";
import { fromTempDisplay, tempUnit, toTempDisplay } from "../../lib/temperature";
import type { Choice, Errors } from "../../lib/household";

/* ---------- form context: errors by path, fields report text they cannot parse ---------- */

interface FormCtx {
  errors: Errors;
  report: (path: string, message: string | null) => void;
}
export const FormContext = createContext<FormCtx>({ errors: {}, report: () => {} });

function useFieldError(path: string | undefined, local: string | null): string | undefined {
  const { errors, report } = useContext(FormContext);
  useEffect(() => {
    if (!path) return;
    report(path, local);
    return () => report(path, null);
  }, [path, local, report]);
  return local ?? (path ? errors[path] : undefined);
}

/* ---------- option cards (radio group) ---------- */

export function OptionCards({
  legend,
  choices,
  value,
  onChange,
  variant = "grid",
  hideLegend = false,
  path,
  cols,
  renderIcon,
}: {
  legend: ReactNode;
  choices: Choice[];
  value: string | null | undefined;
  onChange: (v: string) => void;
  /** grid: icon cards · list: one per row with hint · pills: compact text chips */
  variant?: "grid" | "list" | "pills";
  hideLegend?: boolean;
  path?: string;
  /** desktop columns of the grid variant */
  cols?: 2 | 3 | 4;
  /** own glyph instead of `choice.icon` */
  renderIcon?: (c: Choice) => ReactNode;
}) {
  const name = useId();
  const error = useFieldError(path, null);
  const errId = `${name}-err`;
  return (
    <fieldset
      className={`opt-cards is-${variant} ${cols ? `cols-${cols}` : ""} ${error ? "has-error" : ""}`}
      aria-describedby={error ? errId : undefined}
      data-path={path}
    >
      <legend className={hideLegend ? "sr-only" : undefined}>{legend}</legend>
      {choices.map((c) => (
        <label key={c.value} className={`opt-card ${value === c.value ? "is-on" : ""}`}>
          <input type="radio" name={name} value={c.value} checked={value === c.value} onChange={() => onChange(c.value)} />
          {(c.icon || renderIcon) && variant !== "pills" && (
            <span className="opt-icon">{renderIcon ? renderIcon(c) : <Icon name={c.icon!} size={variant === "list" ? 20 : 22} />}</span>
          )}
          <span className="opt-text">
            <span className="opt-label">{c.label}</span>
            {c.hint && variant !== "pills" && <small className="opt-hint">{c.hint}</small>}
          </span>
          {variant !== "pills" && <Icon name="check" size={16} className="opt-check" />}
        </label>
      ))}
      {error && (
        <p className="field-error opt-error" id={errId}>
          {error}
        </p>
      )}
    </fieldset>
  );
}

/* ---------- number field (locale decimal mark, keeps what the user types) ---------- */

const show = (v: number | null | undefined, scale: number, temperature = false) =>
  v === null || v === undefined ? "" : fmtInput(Math.round((temperature ? toTempDisplay(v) : v) * scale * 1e6) / 1e6, 6);

/** A °C placeholder ("20") in the display unit. */
const tempPlaceholder = (p: string) => {
  const v = parseDecimal(p);
  return v === null ? p : fmtNumber(Math.round(toTempDisplay(v)), 0);
};

export function NumField({
  label,
  value,
  onChange,
  unit,
  placeholder,
  hint,
  path,
  required = false,
  integer = false,
  scale = 1,
  wide = false,
  temperature = false,
}: {
  label: ReactNode;
  value: number | null | undefined;
  onChange: (v: number | null) => void;
  unit?: string;
  placeholder?: string;
  hint?: ReactNode;
  path?: string;
  /** empty is not allowed (the field has no "not given") */
  required?: boolean;
  integer?: boolean;
  /** shown = stored × scale (e.g. 100 for percent) */
  scale?: number;
  wide?: boolean;
  /** a temperature stored in °C, shown and typed in the property's unit (°C or °F) */
  temperature?: boolean;
}) {
  const id = useId();
  const [text, setText] = useState(() => show(value, scale, temperature));
  const [local, setLocal] = useState<string | null>(null);
  // follow outside changes (discard, presets) unless the text already means that value
  useEffect(() => {
    const parsed = text.trim() ? parseDecimal(text) : null;
    const current = parsed === null ? null : temperature ? fromTempDisplay(parsed / scale) : parsed / scale;
    const same = current === null ? value === null || value === undefined : value !== null && value !== undefined && Math.abs(current - value) < 1e-9;
    if (!same && local === null) setText(show(value, scale, temperature));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value, scale]);
  const error = useFieldError(path, local);

  const change = (input: string) => {
    setText(input);
    if (!input.trim()) {
      if (required) return setLocal(t("household.form.enter_value"));
      setLocal(null);
      return onChange(null);
    }
    const v = parseDecimal(input);
    if (v === null) return setLocal(t("household.form.enter_number"));
    if (integer && !Number.isInteger(v)) return setLocal(t("household.form.enter_integer"));
    setLocal(null);
    onChange(temperature ? fromTempDisplay(v / scale) : v / scale);
  };

  return (
    <div className={`field ${wide ? "field-wide" : ""}`}>
      <label htmlFor={id}>{label}</label>
      <div className={`input-unit ${error ? "is-invalid" : ""}`}>
        <input
          id={id}
          inputMode={integer ? "numeric" : "decimal"}
          value={text}
          placeholder={temperature && placeholder ? tempPlaceholder(placeholder) : placeholder}
          onChange={(e) => change(e.target.value)}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${id}-err` : hint ? `${id}-hint` : undefined}
          data-path={path}
          autoComplete="off"
        />
        {(temperature || unit) && <span className="unit" aria-hidden="true">{temperature ? tempUnit() : unit}</span>}
      </div>
      {error ? (
        <span className="field-error" id={`${id}-err`}>
          {error}
        </span>
      ) : (
        hint && (
          <span className="hint" id={`${id}-hint`}>
            {hint}
          </span>
        )
      )}
    </div>
  );
}

export function TextField({ label, value, onChange, placeholder, path }: { label: ReactNode; value: string; onChange: (v: string) => void; placeholder?: string; path?: string }) {
  const id = useId();
  const error = useFieldError(path, null);
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input id={id} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} aria-invalid={error ? true : undefined} data-path={path} />
      {error && <span className="field-error">{error}</span>}
    </div>
  );
}

export function SelectField({ label, value, onChange, choices, path }: { label: ReactNode; value: string; onChange: (v: string) => void; choices: Choice[]; path?: string }) {
  const id = useId();
  const error = useFieldError(path, null);
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)} data-path={path}>
        {choices.map((c) => (
          <option key={c.value} value={c.value}>
            {c.label}
          </option>
        ))}
      </select>
      {error && <span className="field-error">{error}</span>}
    </div>
  );
}

/* ---------- since / until ---------- */

function DateField({ label, value, onChange, empty, path }: { label: string; value: string | null; onChange: (v: string | null) => void; empty: string; path: string }) {
  const id = useId();
  const error = useFieldError(path, null);
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className="date-clear">
        <input id={id} type="date" value={value ?? ""} onChange={(e) => onChange(e.target.value || null)} aria-invalid={error ? true : undefined} data-path={path} />
        {value && (
          <button type="button" className="icon-btn" onClick={() => onChange(null)} aria-label={t("household.form.clear", { label })}>
            <Icon name="close" size={18} />
          </button>
        )}
      </div>
      {error ? <span className="field-error">{error}</span> : <span className="hint">{value ? "" : empty}</span>}
    </div>
  );
}

export function ValidityFields({
  value,
  onChange,
  path,
  sinceLabel,
  untilLabel,
  hideUntil = false,
}: {
  value: Validity;
  onChange: (v: Partial<Validity>) => void;
  path: string;
  sinceLabel?: string;
  untilLabel?: string;
  hideUntil?: boolean;
}) {
  return (
    <div className="form-grid validity-grid">
      <DateField label={sinceLabel ?? t("household.form.since")} value={value.since} onChange={(since) => onChange({ since })} empty={t("household.form.since_empty")} path={`${path}.since`} />
      {!hideUntil && (
        <DateField label={untilLabel ?? t("household.form.until")} value={value.until} onChange={(until) => onChange({ until })} empty={t("household.form.until_empty")} path={`${path}.until`} />
      )}
    </div>
  );
}

/* ---------- small bits ---------- */

/** Computed value under a group of fields: "≈ 285 kWh/year standby loss". */
export function Derived({ children, icon = "sparkles" }: { children: ReactNode; icon?: string }) {
  return (
    <p className="derived">
      <Icon name={icon} size={16} />
      <span>{children}</span>
    </p>
  );
}

export function Group({ title, children, hint }: { title: ReactNode; children: ReactNode; hint?: ReactNode }) {
  return (
    <div className="hh-group">
      <h3 className="hh-group-title">{title}</h3>
      {hint && <p className="hint hh-group-hint">{hint}</p>}
      {children}
    </div>
  );
}

export const kwh = (v: number) => `${fmtNumber(v, v >= 100 ? 0 : 1)} kWh`;
