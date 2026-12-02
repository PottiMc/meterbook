import { useState } from "react";
import { Link } from "react-router-dom";
import { useHaSettings } from "../../api/hooks";
import { Icon } from "../../components/Icon";
import { SectionHeader } from "../../components/ui";
import { t, tList } from "../../i18n";

/** default: installation-wide interval · own: own interval · off: no interval reminder */
export type ReminderMode = "default" | "own" | "off";

export interface ReminderValue {
  mode: ReminderMode;
  days: string;
  dates: string[];
}

export const reminderValue = (days: number | null | undefined, dates: string[] | undefined): ReminderValue => ({
  mode: days === null || days === undefined ? "default" : days === 0 ? "off" : "own",
  days: days ? String(days) : "",
  dates: dates ?? [],
});

/** Interval for the API: null = default, 0 = off; undefined = invalid input. */
export function reminderDays(v: ReminderValue): number | null | undefined {
  if (v.mode === "default") return null;
  if (v.mode === "off") return 0;
  const n = Number(v.days);
  return Number.isInteger(n) && n >= 1 && n <= 3660 ? n : undefined;
}

const pad = (n: number) => String(n).padStart(2, "0");

/** "12-31" -> "31. Dezember" (month name of the active language) */
export function fmtReadingDay(value: string): string {
  const [m, d] = value.split("-").map(Number);
  return t("meter.reminder.day_label", { day: d ?? 0, month: tList("common.months_long")[(m ?? 1) - 1] ?? "" });
}

export function ReminderSection({ value, onChange, automatic }: { value: ReminderValue; onChange: (v: ReminderValue) => void; automatic: boolean }) {
  const { data: settings } = useHaSettings();
  const [month, setMonth] = useState("12");
  const [day, setDay] = useState("31");
  const months = tList("common.months_long");
  const daysInMonth = new Date(2024, Number(month), 0).getDate(); // leap year: 29 February is allowed
  const add = () => {
    const d = Math.min(Number(day), daysInMonth);
    const v = `${pad(Number(month))}-${pad(d)}`;
    if (!value.dates.includes(v)) onChange({ ...value, dates: [...value.dates, v].sort() });
  };
  const defaultDays = settings?.reminder_days ?? 30;

  return (
    <section className="card pad form-section" id="reminder">
      <SectionHeader icon="bell" title={t("meter.reminder.title")} sub={t("meter.reminder.sub")} />
      {automatic && (
        <p className="hint">
          <Icon name="ha" size={14} /> {t("meter.reminder.automatic")}
        </p>
      )}
      <div className="form-grid">
        <label className="field">
          <span>{t("meter.reminder.interval")}</span>
          <select value={value.mode} onChange={(e) => onChange({ ...value, mode: e.target.value as ReminderMode })}>
            <option value="default">
              {defaultDays > 0 ? t("meter.reminder.mode_default", { n: defaultDays }) : t("meter.reminder.mode_default_off")}
            </option>
            <option value="own">{t("meter.reminder.mode_own")}</option>
            <option value="off">{t("meter.reminder.mode_off")}</option>
          </select>
        </label>
        {value.mode === "own" && (
          <label className="field">
            <span>{t("meter.reminder.days")}</span>
            <input inputMode="numeric" value={value.days} onChange={(e) => onChange({ ...value, days: e.target.value })} placeholder="30" />
          </label>
        )}
      </div>

      <h3 className="subsection-title">{t("meter.reminder.dates")}</h3>
      <p className="hint">{t("meter.reminder.dates_hint")}</p>
      {value.dates.length > 0 && (
        <ul className="chip-row reminder-days">
          {value.dates.map((d) => (
            <li key={d} className="chip">
              <Icon name="calendar" size={14} /> {fmtReadingDay(d)}
              <button type="button" className="chip-remove" aria-label={t("meter.reminder.remove", { day: fmtReadingDay(d) })}
                      onClick={() => onChange({ ...value, dates: value.dates.filter((x) => x !== d) })}>
                <Icon name="close" size={12} />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="inline-fields">
        <select aria-label={t("meter.reminder.day")} value={day} onChange={(e) => setDay(e.target.value)}>
          {Array.from({ length: daysInMonth }, (_, i) => (
            <option key={i + 1} value={i + 1}>
              {i + 1}.
            </option>
          ))}
        </select>
        <select aria-label={t("meter.reminder.month")} value={month} onChange={(e) => setMonth(e.target.value)}>
          {months.map((name, i) => (
            <option key={name} value={i + 1}>
              {name}
            </option>
          ))}
        </select>
        <button type="button" className="btn btn-ghost btn-sm" onClick={add} disabled={value.dates.length >= 12}>
          <Icon name="plus" size={16} /> {t("meter.reminder.add")}
        </button>
      </div>
      <p className="hint">
        {t("meter.reminder.where")} <Link to="/home-assistant#reminder">{t("meter.reminder.where_link")}</Link>
      </p>
    </section>
  );
}
