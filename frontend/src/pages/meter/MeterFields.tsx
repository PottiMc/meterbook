// Form pieces shared by "Add meter" (property page) and the meter settings tab.
import { useId, useRef, useState, type ReactNode } from "react";
import { ApiError } from "../../api/client";
import type { CountryProfile, MeterOut } from "../../api/types";
import { rateName, rateOfRegister, registerOfRate } from "../../lib/countries";
import { t } from "../../i18n";
import { analyzeFormula, prettyOp, type FormulaInfo } from "../../lib/formula";
import { isWater, kindInfo } from "../../lib/kinds";
import { safeUrl } from "../../lib/url";
import { rich } from "./rich";

/** Kinds where time-of-use registers (HT/NT, F1–F3 …) make sense. */
export const hasRegisterChoice = (kind: string) => kind === "electricity" || kind === "heat_pump";

/** Unit suggestions for kind "Sonstiges". */
const otherUnits = () => ["km", "mm", "°C", "h", t("meter.unit_pieces"), "l", "kWh", "m³"];

export function MeterTypeChoice({
  virtual,
  onChange,
  name,
}: {
  virtual: boolean;
  onChange: (virtual: boolean) => void;
  name: string;
}) {
  return (
    <fieldset className="radio-group type-choice">
      <legend>{t("meter.fields.type")}</legend>
      <label className="radio">
        <input type="radio" name={name} checked={!virtual} onChange={() => onChange(false)} />
        <span>
          <strong>{t("meter.fields.type_normal")}</strong>
          <small className="hint">{t("meter.fields.type_normal_hint")}</small>
        </span>
      </label>
      <label className="radio">
        <input type="radio" name={name} checked={virtual} onChange={() => onChange(true)} />
        <span>
          <strong>{t("meter.fields.type_virtual")}</strong>
          <small className="hint">{t("meter.fields.type_virtual_hint")}</small>
        </span>
      </label>
    </fieldset>
  );
}

export function UnitField({
  kind,
  value,
  onChange,
  listId,
  hint,
}: {
  kind: string;
  value: string;
  onChange: (v: string) => void;
  listId: string;
  hint?: ReactNode;
}) {
  const other = kind === "other";
  return (
    <label className="field">
      <span>{t("common.unit")}</span>
      <input value={value} onChange={(e) => onChange(e.target.value)} list={other ? listId : undefined} />
      {other && (
        <datalist id={listId}>
          {otherUnits().map((u) => (
            <option key={u} value={u} />
          ))}
        </datalist>
      )}
      {hint ? <small className="hint">{hint}</small> : other && <small className="hint">{t("meter.fields.unit_free_hint")}</small>}
    </label>
  );
}

const meterLabel = (m: MeterOut, all: MeterOut[]) => {
  const twin = all.some((o) => o.id !== m.id && o.name === m.name);
  return twin ? `${m.name} (${m.retired ? t("meter.retired") : `#${m.id}`})` : m.name;
};

interface Example {
  label: string;
  text: string;
  formula: string | null;
}

/** The two help examples, filled with real meter ids when the property has matching meters. */
function examples(meters: MeterOut[]): Example[] {
  const active = meters.filter((m) => !m.retired && !m.formula);
  const power = active.find((m) => m.kind === "electricity" && m.parent_id === null);
  const hp = active.find((m) => m.kind === "heat_pump");
  const heat = active.find((m) => m.kind === "heat");
  return [
    {
      label: t("meter.formula.example_house"),
      text: `[${kindInfo("electricity").label}] − [${kindInfo("heat_pump").label}]`,
      formula: power && hp ? `[${power.id}] - [${hp.id}]` : null,
    },
    {
      label: t("meter.formula.example_cop"),
      text: `[${kindInfo("heat").label}] ÷ [${kindInfo("heat_pump").label}]`,
      formula: heat && hp ? `[${heat.id}] / [${hp.id}]` : null,
    },
  ];
}

export function FormulaEditor({
  value,
  onChange,
  meters,
  selfId,
  serverError,
}: {
  value: string;
  onChange: (v: string) => void;
  meters: MeterOut[];
  selfId?: number;
  serverError?: string | null;
}) {
  const input = useRef<HTMLInputElement>(null);
  const info: FormulaInfo = analyzeFormula(value);
  const candidates = meters.filter((m) => m.id !== selfId);
  const byId = new Map(meters.map((m) => [m.id, m]));

  /** Insert at the cursor with tidy spacing and keep the cursor after the inserted text. */
  const insert = (piece: string) => {
    const el = input.current;
    const start = el?.selectionStart ?? value.length;
    const end = el?.selectionEnd ?? value.length;
    const before = value.slice(0, start);
    const after = value.slice(end);
    const lead = before && !/[\s(]$/.test(before) && piece !== ")" ? " " : "";
    const isOp = /^[+\-*/]$/.test(piece);
    const trail = piece !== "(" && !/^\s/.test(after) && (after || isOp) ? " " : "";
    const next = `${before}${lead}${piece}${trail}${after}`;
    onChange(next);
    const caret = before.length + lead.length + piece.length + trail.length;
    requestAnimationFrame(() => {
      input.current?.focus();
      input.current?.setSelectionRange(caret, caret);
    });
  };

  return (
    <div className="formula-editor">
      <label className="field">
        <span>{t("meter.formula.label")}</span>
        <input
          ref={input}
          className="formula-input"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={t("meter.formula.placeholder")}
          spellCheck={false}
          autoCapitalize="off"
          autoComplete="off"
          aria-describedby="formula-preview"
        />
      </label>

      <div className="formula-tools" role="group" aria-label={t("meter.formula.tools")}>
        <div className="chip-row">
          {candidates.map((m) => (
            <button
              key={m.id}
              type="button"
              className={`chip ${info.references.includes(m.id) ? "is-used" : ""}`}
              style={{ ["--kind" as string]: kindInfo(m.kind).color }}
              onClick={() => insert(`[${m.id}]`)}
              title={t("meter.formula.insert", { what: `[${m.id}]` })}
            >
              <span className="chip-dot" aria-hidden="true" />
              {meterLabel(m, meters)}
              <span className="chip-id">[{m.id}]</span>
            </button>
          ))}
        </div>
        <div className="chip-row op-row">
          {(["+", "-", "*", "/", "(", ")"] as const).map((op) => (
            <button key={op} type="button" className="chip chip-op" onClick={() => insert(op)} aria-label={t("meter.formula.insert", { what: prettyOp(op) })}>
              {prettyOp(op)}
            </button>
          ))}
        </div>
      </div>

      <div id="formula-preview" className="formula-preview" aria-live="polite">
        {info.tokens.length === 0 ? (
          <span className="muted">{t("meter.formula.preview_empty")}</span>
        ) : (
          <span className="formula-tokens">
            {info.tokens.map((tok, i) => {
              if (tok.type === "ref") {
                const m = byId.get(tok.id);
                return (
                  <span
                    key={i}
                    className={`f-ref ${m && tok.id !== selfId ? "" : "is-bad"}`}
                    style={m ? { ["--kind" as string]: kindInfo(m.kind).color } : undefined}
                  >
                    {m ? meterLabel(m, meters) : t("meter.formula.unknown_ref", { id: tok.id })}
                  </span>
                );
              }
              if (tok.type === "op") return <span key={i} className="f-op">{prettyOp(tok.op)}</span>;
              if (tok.type === "bad") return <span key={i} className="f-bad">{tok.text}</span>;
              return <span key={i} className="f-num">{tok.text}</span>;
            })}
          </span>
        )}
      </div>
      {info.error ? (
        <p className="field-error">{info.error}</p>
      ) : info.linear === true ? (
        <p className="hint formula-kind">
          {rich(t("meter.formula.kind_sum"))}
        </p>
      ) : info.linear === false ? (
        <p className="hint formula-kind">
          {rich(t("meter.formula.kind_ratio"))}
        </p>
      ) : null}
      {serverError && (
        <p className="field-error" role="alert">
          {serverError}
        </p>
      )}

      <details className="formula-help">
        <summary>{t("meter.formula.help_title")}</summary>
        <p className="hint">{t("meter.formula.help_text")}</p>
        <ul className="formula-examples">
          {examples(meters).map((ex) => (
            <li key={ex.label}>
              <span>
                {ex.label}: <code>{ex.text}</code>
              </span>
              {ex.formula && (
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange(ex.formula!)}>
                  {t("common.apply")}
                </button>
              )}
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}

/** Server errors (by message code) that belong to the formula field rather than the whole form. */
const FORMULA_ERRORS = ["meter.formula_invalid", "meter.formula_self", "meter.formula_other_property"];
export const isFormulaError = (error: unknown) => error instanceof ApiError && FORMULA_ERRORS.includes(error.code ?? "");

export function RegisterChoice({
  value,
  onChange,
  name,
  profile,
}: {
  value: string;
  onChange: (v: string) => void;
  name: string;
  profile: CountryProfile;
}) {
  const [more, setMore] = useState(false);
  // as many rates as the country names (at least two), all six on request or when one is in use
  const count = more ? 6 : Math.max(2, profile.registers.length, rateOfRegister(value));
  const options = [
    { v: "single", label: t("meter.register.single"), hint: t("meter.register.single_hint") },
    ...Array.from({ length: count }, (_, i) => {
      const n = i + 1;
      return {
        v: registerOfRate(n),
        label: rateName(profile, n),
        hint: n === 1 ? t("meter.register.rate_hint_1") : t("meter.register.rate_hint_n", { name: rateName(profile, n) }),
      };
    }),
  ];
  return (
    <fieldset className="radio-group">
      <legend>{t("meter.register.legend")}</legend>
      <div className="radio-row">
        {options.map((o) => (
          <label key={o.v} className="radio">
            <input type="radio" name={name} checked={value === o.v} onChange={() => onChange(o.v)} />
            <span>
              <strong>{o.label}</strong>
              <small className="hint">{o.hint}</small>
            </span>
          </label>
        ))}
      </div>
      {count < 6 && (
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => setMore(true)}>
          {t("meter.register.more")}
        </button>
      )}
    </fieldset>
  );
}

export function RegisterHint() {
  return (
    <p className="note">
      <span>{rich(t("meter.register.hint"))}</span>
    </p>
  );
}

export function GardenCheck({
  kind,
  checked,
  onChange,
  hasParent,
}: {
  kind: string;
  checked: boolean;
  onChange: (v: boolean) => void;
  hasParent: boolean;
}) {
  if (!isWater(kind)) return null;
  return (
    <label className={`check ${hasParent ? "" : "is-readonly"}`}>
      <input type="checkbox" checked={checked && hasParent} disabled={!hasParent} onChange={(e) => onChange(e.target.checked)} />
      <span>
        {t("meter.garden.label")}
        <small className="hint block">
          {hasParent ? t("meter.garden.hint") : t("meter.garden.hint_no_parent")}
        </small>
      </span>
    </label>
  );
}

export function PortalField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const href = safeUrl(value);
  const id = useId();
  return (
    <div className="field field-wide">
      <span>
        <label htmlFor={id}>{t("meter.portal.label")}</label>
      </span>
      <span className="input-with-action">
        <input id={id} type="url" inputMode="url" value={value} onChange={(e) => onChange(e.target.value)} placeholder="https://…" />
        {href && (
          <a className="btn btn-ghost" href={href} target="_blank" rel="noopener noreferrer">
            {t("meter.portal.open")}
          </a>
        )}
      </span>
      {value.trim() && !href && <small className="field-error">{t("meter.portal.invalid")}</small>}
    </div>
  );
}
