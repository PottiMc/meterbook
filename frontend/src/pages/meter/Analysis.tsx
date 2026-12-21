import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useHeatmap, useMeterModel, useMeters, useSetup, useStatistics, useWeather } from "../../api/hooks";
import { PERIODS, type BucketException, type BucketOut, type HeatmapOut, type MeterOut, type Period, type StatisticsOut, type WeatherPoint, type YearEstimateOut } from "../../api/types";
import { ConsumerBreakdown } from "../../components/ConsumerBreakdown";
import { Heatmap } from "../../components/Heatmap";
import { Icon } from "../../components/Icon";
import { MonthCompareChart, monthTotal, type MonthDatum } from "../../components/MonthCompareChart";
import { PeriodBars, type PeriodBar } from "../../components/PeriodBars";
import { Menu } from "../../components/Sheet";
import { ErrorBox, Loading, Skeleton, TrendChip } from "../../components/ui";
import { t, tField, tx, type TKey } from "../../i18n";
import {
  addDays,
  daysInclusive,
  fmtAmount,
  fmtDate,
  fmtDayMonth,
  fmtMoney,
  fmtMoney0,
  fmtMonthYear,
  fmtNumber,
  fmtRatio,
  moneyIcon,
  todayISO,
} from "../../lib/format";
import { averageMonth, compareChange, referenceFor, type Change } from "../../lib/compare";
import { isRatioFormula } from "../../lib/formula";
import { factorSentence, qualityText, SECTION_OF_GROUP } from "../../lib/household";
import { advanceInterval, isFeedIn, isWater, meterLook, MONTHS_SHORT, PERIOD_LABELS } from "../../lib/kinds";
import { perPerson, WATER_LITRES_PER_PERSON_DE, type PerPerson } from "../../lib/perPerson";
import { useCurrentProperty } from "../../lib/property";
import { fmtTemp, methodText, modelOf } from "../../lib/setup";
import { useStoredFlag } from "../../lib/useMedia";
import { B, rich } from "./rich";
import { AdvancesTip, AveragesTip, BalanceTip, CompareTip, ConsumptionTip, CostLineTip, DetailValueTip, PerPersonTip, ProjectionTip, SoFarTip, SumTip, WeatherTip, type CostKind } from "./tips";

const MAIN_PERIODS: { p: Period; labelKey: TKey }[] = [
  { p: "week", labelKey: "meter.analysis.tab.week" },
  { p: "month", labelKey: "meter.analysis.tab.month" },
  { p: "year", labelKey: "meter.analysis.tab.year" },
  { p: "contract", labelKey: "meter.analysis.tab.contract" },
];
const EXTRA_PERIODS: { p: Period; labelKey: TKey }[] = [
  { p: "day", labelKey: "meter.analysis.tab.day" },
  { p: "custom", labelKey: "meter.analysis.tab.custom" },
];
/** bars per chart page */
const WINDOW: Partial<Record<Period, number>> = { week: 12, day: 14, year: 12, contract: 10, custom: 12 };
const LIST_PAGE = 30;
/** List / chart heading of a period: "Years", "Contract periods", … */
const periodTitle = (p: Period) => tx(`meter.analysis.titles.${p}`, undefined, p);
/** "≈ as last year" for years and months, else "≈ as previous period". */
const sameTextFor = (p: Period) => (p === "year" || p === "month" ? t("common.trend.same") : t("meter.analysis.same_prev_period"));

const pad2 = (n: number) => String(n).padStart(2, "0");
/** Headline amounts: whole numbers from 100 on. */
const fmtWhole = (v: number) => (Math.abs(v) >= 100 ? fmtNumber(v, 0) : fmtAmount(v));
const hasForecast = (b: BucketOut) => b.forecast_consumption > 0;
/** The backend compares the measured days with the same days one period earlier. */
const measuredDays = (b: BucketOut) => (b.data_start && b.data_end ? daysInclusive(b.data_start, b.data_end) : b.days);

/** Backend label of a bucket, translated. */
const bucketLabel = (b: BucketOut) => tField(b.label, b.label_code, b.label_params);
/** Contract name (contract periods) or the label. */
const bucketName = (b: BucketOut) => b.name ?? bucketLabel(b);

/** First day the bucket's numbers cover: later than its start if the readings begin inside it. */
const coveredFrom = (b: BucketOut | undefined): string | null =>
  b?.covered_from && b.covered_from > b.start ? b.covered_from : null;
/** " · from 10.12." for a bucket whose readings begin inside it (the rest is not counted). */
function sinceSuffix(b: BucketOut | undefined): string {
  const from = coveredFrom(b);
  return from ? ` · ${t("meter.analysis.since", { date: fmtDayMonth(from) })}` : "";
}

/** Readable bucket name: "November 2026" for months, the contract name, else the backend label. */
function bucketTitle(b: BucketOut, period: Period): string {
  if (period === "month") return fmtMonthYear(b.start);
  if (period === "week") return t("meter.analysis.week_from", { date: fmtDate(b.start) });
  return bucketName(b);
}

/** Short axis label for a bucket. */
function axisLabel(b: BucketOut, period: Period): string {
  switch (period) {
    case "year":
      return b.start.slice(0, 4);
    case "week":
      return fmtDayMonth(b.start);
    case "day":
      return b.start.slice(8, 10);
    case "contract":
      return `${b.start.slice(5, 7)}/${b.start.slice(2, 4)}`;
    default:
      return bucketLabel(b);
  }
}

/** Monthly data of one year: statistics buckets (measured / forecast / costs), heatmap as fallback. */
function monthData(year: number, heat: HeatmapOut | undefined, buckets: BucketOut[] | undefined, ratio: boolean, noCosts: boolean): (MonthDatum | null)[] {
  const hy = heat?.years.find((y) => y.year === year);
  return Array.from({ length: 12 }, (_, i) => {
    const hm = hy?.months[i];
    const b = buckets?.find((x) => x.start === `${year}-${pad2(i + 1)}-01`);
    const state = hm && hm.value !== null ? hm.state : b ? (b.complete ? "actual" : "partial") : "none";
    if (state === "none") return null;
    if (b && (b.consumption !== 0 || b.forecast_consumption !== 0 || hm?.value != null)) {
      if (ratio) {
        const v = b.forecast_consumption !== 0 ? b.projected_consumption : b.consumption;
        return state === "forecast" ? { measured: 0, forecast: v, costs: null, state } : { measured: v, forecast: 0, costs: null, state };
      }
      return { measured: b.consumption, forecast: b.forecast_consumption, costs: noCosts || noTariff(b) ? null : b.projected_costs, state };
    }
    const v = hm?.value ?? 0;
    return state === "forecast" ? { measured: 0, forecast: v, costs: null, state } : { measured: v, forecast: 0, costs: null, state };
  });
}

/* ---------- small pieces ---------- */

/** No contract is in force in the bucket: its costs are 0 for lack of a tariff, not because it was free. */
const noTariff = (b: BucketOut | undefined) => b?.has_contract === false;

/** Costs of a bucket, or "no tariff" when no contract covers it. */
const costsText = (b: BucketOut, value: number, currency: string) => (noTariff(b) ? t("meter.analysis.no_tariff") : fmtMoney0(value, currency));

/** "No tariff for this period" with the way to add one. */
function NoTariffNote({ kind }: { kind: string }) {
  return (
    <p className="note">
      <Icon name="info" size={16} />
      <span>
        {t("meter.analysis.no_tariff_note")} <Link to={`/contracts/new?kind=${encodeURIComponent(kind)}`}>{t("meter.analysis.add_tariff")}</Link>
      </span>
    </p>
  );
}

const exceptionTitle = (e: BucketException) => t("meter.analysis.exception", { from: fmtDate(e.start), to: fmtDate(e.end) });

/** "05.08.–19.08.2026"; across a year boundary both dates in full */
const exceptionSpan = (e: BucketException) =>
  `${e.start.slice(0, 4) === e.end.slice(0, 4) ? fmtDayMonth(e.start) : fmtDate(e.start)}–${fmtDate(e.end)}`;

/** at most `max` periods are named; more than that: the first max-1 and a "+n more" */
function splitExceptions(items: BucketException[], max: number) {
  const shown = items.length <= max ? items : items.slice(0, max - 1);
  const rest = items.slice(shown.length);
  return { shown, rest, restTitle: rest.map((e) => `${e.label}: ${exceptionSpan(e)}`).join("\n") };
}

/** compact markers in list rows: label with day and month, the full dates in the tooltip */
function ExceptionBadges({ items }: { items: BucketException[] }) {
  if (items.length === 0) return null;
  const { shown, rest, restTitle } = splitExceptions(items, 2);
  return (
    <span className="exception-badges">
      {shown.map((e, i) => (
        <span key={`${e.label}-${i}`} className="exception-badge" title={exceptionTitle(e)}>
          <Icon name="flag" size={12} /> {e.label} · {fmtDayMonth(e.start)}–{fmtDayMonth(e.end)}
        </span>
      ))}
      {rest.length > 0 && (
        <span className="exception-badge" title={restTitle}>
          {t("meter.analysis.exception_more", { n: rest.length })}
        </span>
      )}
    </span>
  );
}

/** inside a card: one line naming the marked periods and what they do */
function ExceptionNote({ items }: { items: BucketException[] }) {
  if (items.length === 0) return null;
  const { shown, rest, restTitle } = splitExceptions(items, 3);
  const list = shown.map((e) => `<b>${e.label}</b> ${exceptionSpan(e)}`);
  if (rest.length > 0) list.push(`<more>${t("meter.analysis.exception_more", { n: rest.length })}</more>`);
  return (
    <p className="note note-exception">
      <Icon name="flag" size={16} />
      <span>
        {rich(t("meter.analysis.exception_note", { n: items.length, list: list.join(", ") }), {
          b: B,
          more: (c) => (
            <span className="note-more" title={restTitle}>
              {c}
            </span>
          ),
        })}{" "}
        <Link to="/exceptions">{t("meter.analysis.exception_edit")}</Link>
      </span>
    </p>
  );
}

function ChartNav({ label, onPrev, onNext, prevLabel, nextLabel }: { label: string; onPrev?: () => void; onNext?: () => void; prevLabel: string; nextLabel: string }) {
  return (
    <div className="chart-nav">
      <button type="button" className="icon-btn icon-btn-sm" onClick={onPrev} disabled={!onPrev} aria-label={prevLabel}>
        <Icon name="back" size={18} />
      </button>
      <span className="chart-nav-label">{label}</span>
      <button type="button" className="icon-btn icon-btn-sm" onClick={onNext} disabled={!onNext} aria-label={nextLabel}>
        <Icon name="chevron" size={18} />
      </button>
    </div>
  );
}

/** Line under the chart: the selected period on the left, the comparison on the right. */
function DetailRow({
  title,
  value,
  costs,
  compareLabel,
  compareValue,
  change,
  unit,
  sameText,
  inverse,
  extra,
}: {
  title: string;
  value: string;
  costs: string | null;
  compareLabel: string;
  compareValue: string | null;
  change: Change | null;
  unit: string;
  sameText: string;
  inverse: boolean;
  extra?: ReactNode;
}) {
  return (
    <div className="detail-row" aria-live="polite">
      <div className="detail-left">
        <span className="detail-title">
          {title}
          <DetailValueTip title={title} />
        </span>
        <span className="detail-value">
          {value}
          {costs && <span className="muted"> · {costs}</span>}
        </span>
      </div>
      {compareValue !== null && (
        <div className="detail-right">
          <span className="muted small">
            {compareLabel} {compareValue}
            <CompareTip />
          </span>
          <TrendChip change={change} unit={unit} sameText={sameText} inverse={inverse} />
        </div>
      )}
      {extra && <div className="detail-extra">{extra}</div>}
    </div>
  );
}

/** Mean temperature of the period (and normal) plus the weather-adjusted change. */
function WeatherLine({ point, bucket, inverse, reference, unit }: { point?: WeatherPoint; bucket?: BucketOut; inverse: boolean; reference: number | null; unit: string }) {
  const temp = point?.t_mean ?? bucket?.t_mean ?? null;
  const normal = point?.t_normal ?? null;
  const adjPct = bucket?.weather_adjusted_change_pct;
  // judge the weather-adjusted value like any other change (tiny bases, "about the same")
  const adj: Change | null =
    adjPct === null || adjPct === undefined
      ? null
      : bucket && bucket.weather_adjusted !== null && bucket.weather_adjusted !== undefined && adjPct > -100
        ? compareChange(bucket.weather_adjusted, bucket.weather_adjusted / (1 + adjPct / 100), reference)
        : { kind: "pct", pct: adjPct, diff: adjPct };
  if (temp === null && normal === null && !adj) return null;
  const est = point ? point.kind !== "measured" : false;
  return (
    <>
      {(temp !== null || normal !== null) && (
        <span className="detail-temp">
          <Icon name="thermometer" size={16} />
          <span>
            {temp !== null ? `${est ? "≈ " : "Ø "}${fmtTemp(temp)}` : ""}
            {normal !== null && (
              <span className="muted">
                {temp !== null ? " · " : ""}
                {t("meter.analysis.temp_normal", { temp: fmtTemp(normal) })}
              </span>
            )}
          </span>
        </span>
      )}
      {adj && (
        <TrendChip
          change={adj}
          unit={unit}
          inverse={inverse}
          label={t("meter.analysis.weather_adjusted")}
          sameText={t("common.trend.same")}
          title={t("meter.analysis.weather_adjusted_title")}
        />
      )}
      <WeatherTip />
    </>
  );
}

/* ---------- forecast explanation ---------- */

/** Heading of the household-model card per meter kind ("Where does the electricity go?"). */
const modelTitle = (kind: string) => tx(`meter.analysis.model_title.${kind}`, undefined, t("meter.analysis.model_title.default"));

/** Household model: split of the year by consumer, model quality and calibrated factors in words. */
function ModelCard({ meter, unit, projected }: { meter: MeterOut; unit: string; projected: number | null }) {
  const model = useMeterModel(meter.id);
  const setup = useSetup(meter.property_id);
  const m = model.data;
  if (model.isLoading) return <div className="card pad"><Loading /></div>;
  if (!m) return <ErrorBox error={model.error} />;
  const sentences = m.factors
    .map((f) => ({ f, text: factorSentence(f, setup.data?.setup) }))
    .filter((x): x is { f: typeof x.f; text: string } => x.text !== null);
  const section = SECTION_OF_GROUP[sentences[0]?.f.key.split(":")[0] ?? ""] ?? "household";
  const year = todayISO().slice(0, 4);
  const modelSum = m.breakdown_year.reduce((a, b) => a + b.value, 0);
  return (
    <section className="card pad model-card" aria-labelledby={`model-${meter.id}`}>
      <header className="card-head">
        <div className="card-title">
          <span className="section-head-icon" aria-hidden="true">
            <Icon name="layers" size={18} />
          </span>
          <div>
            <h2 id={`model-${meter.id}`}>{modelTitle(meter.kind)}</h2>
            <p className="muted small">{t("meter.analysis.model_sub", { year })}</p>
          </div>
        </div>
      </header>
      {m.breakdown_year.length > 0 ? (
        <>
          <ConsumerBreakdown items={m.breakdown_year} unit={unit} />
          {projected !== null && Math.abs(modelSum - projected) > Math.max(1, Math.abs(projected) * 0.03) && (
            <p className="hint">
              {t("meter.analysis.model_vs_projection", {
                model: `${fmtWhole(modelSum)} ${unit}`.trim(),
                projected: `${fmtWhole(projected)} ${unit}`.trim(),
              })}
            </p>
          )}
        </>
      ) : (
        <p className="muted small">{t("meter.analysis.model_no_breakdown")}</p>
      )}
      <p className="model-quality small">
        <Icon name="checkCircle" size={16} />
        <span>
          {qualityText(m, unit)}
        </span>
      </p>
      {sentences.length > 0 && (
        <details className="model-factors">
          <summary>
            <Icon name="sparkles" size={16} />
            <span>{t("meter.analysis.model_factors")}</span>
            <span className="count">{sentences.length}</span>
            <Icon name="chevronDown" size={16} className="summary-chevron" />
          </summary>
          <ul>
            {sentences.map(({ f, text }) => (
              <li key={f.key}>
                <Icon name={f.factor > 1 ? "trendUp" : "trendDown"} size={16} />
                <span>{text}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
      <Link to={`/household#${section}`} className="btn btn-ghost btn-sm forecast-link">
        <Icon name="edit" size={16} /> {t("meter.analysis.model_adjust")}
      </Link>
    </section>
  );
}

function ForecastCard({ stats, unit, meter }: { stats: StatisticsOut; unit: string; meter: MeterOut }) {
  const method = stats.forecast_method ?? "profile";
  if (method === "model") {
    const y = stats.buckets.find((b) => b.start <= stats.today && stats.today <= b.end);
    return <ModelCard meter={meter} unit={unit} projected={y ? y.projected_consumption : null} />;
  }
  const icon = method === "weather" ? "thermometer" : method === "estimate" ? "sparkles" : "history";
  const title =
    method === "weather"
      ? t("meter.analysis.forecast.by_weather")
      : method === "estimate"
        ? t("meter.analysis.forecast.estimate")
        : t("meter.analysis.forecast.by_profile");
  return (
    <details className="card disclosure-card forecast-card">
      <summary>
        <Icon name="forecast" size={18} className="disclosure-icon" />
        <span>
          <span className="disclosure-title">{t("meter.analysis.forecast.title")}</span>
          <span className="muted small">{title}</span>
        </span>
        <Icon name="chevronDown" size={18} className="summary-chevron" />
      </summary>
      <div className="disclosure-body forecast-body">
        <p className="forecast-method">
          <span className="icon-badge tone-primary" style={{ width: 32, height: 32 }}>
            <Icon name={icon} size={18} />
          </span>
          <span>{methodText(method, modelOf(stats), unit, stats.estimate_source)}</span>
        </p>
        {method === "weather" && (
          <p className="muted small">{t("meter.analysis.forecast.hdd_explained")}</p>
        )}
        <p className="small forecast-dep">
          <Icon name={stats.temperature_dependent ? "thermometer" : "minusCircle"} size={16} />
          <span>
            {stats.temperature_dependent ? t("meter.analysis.forecast.temp_dependent") : t("meter.analysis.forecast.not_temp_dependent")}
            {stats.temperature_reason
              ? ` – ${tField(stats.temperature_reason, stats.temperature_reason_code, stats.temperature_reason_params)}`
              : ""}
            {stats.temperature_dependent && method !== "weather" ? t("meter.analysis.forecast.no_weather_model") : ""}
          </span>
        </p>
        <Link to="/household" className="btn btn-ghost btn-sm forecast-link">
          <Icon name="heat_pump" size={16} /> {t("meter.settings.household_link")} <Icon name="chevron" size={16} />
        </Link>
      </div>
    </details>
  );
}

/* ---------- per person (water meters) ---------- */

/** Household size for per-person values: only set for water meters (null = not shown, 0 = persons unknown). */
interface PersonsInfo {
  persons: number | null;
  /** show the German average for comparison (cold water meter of a property in Germany) */
  reference: boolean;
}
const PersonsContext = createContext<PersonsInfo>({ persons: null, reference: false });

function perPersonOf(b: BucketOut, persons: number | null, unit: string): PerPerson | null {
  const basis = averageBasis(b);
  return perPerson(basis.consumption, basis.days, persons, unit);
}

/** Litres per day when the unit is a volume, else the amount in the meter unit. */
const fmtPerDay = (p: PerPerson, unit: string) =>
  p.litresPerDay !== null ? `${fmtNumber(p.litresPerDay, 0)} l` : `${fmtAmount(p.perDay)} ${unit}`;

/** "Per person: 15.2 m³ · 118 l a day" for one period. */
function PerPersonLine({ b, unit }: { b: BucketOut | undefined; unit: string }) {
  const { persons } = useContext(PersonsContext);
  const p = b ? perPersonOf(b, persons, unit) : null;
  if (!p) return null;
  return (
    <span className="muted small pp-line">
      <Icon name="users" size={14} /> {t("meter.analysis.pp.line", { total: `${fmtAmount(p.total)} ${unit}`, daily: fmtPerDay(p, unit) })}
    </span>
  );
}

/** Per-person block of the period card: in the period, per day, per month; hint when the persons are missing. */
function PerPersonBlock({ b, unit }: { b: BucketOut; unit: string }) {
  const { persons, reference } = useContext(PersonsContext);
  if (persons === null) return null;
  if (persons === 0)
    return (
      <p className="hint pp-missing">
        <Icon name="users" size={14} /> {t("meter.analysis.pp.missing")} <Link to="/household">{t("meter.analysis.pp.missing_link")}</Link>
      </p>
    );
  const p = perPersonOf(b, persons, unit);
  if (!p) return null;
  return (
    <div className="per-person">
      <p className="per-person-head">
        <Icon name="users" size={16} /> <span>{t("meter.analysis.pp.title")}</span>
        <PerPersonTip persons={persons} />{" "}
        <span className="muted small">{t("meter.analysis.pp.persons", { n: persons })}</span>
      </p>
      <dl className="averages3">
        <div>
          <dt>{t("meter.analysis.pp.period")}</dt>
          <dd>
            {fmtAmount(p.total)} {unit}
          </dd>
        </div>
        <div>
          <dt>{t("meter.analysis.avg.day")}</dt>
          <dd>{fmtPerDay(p, unit)}</dd>
        </div>
        <div>
          <dt>{t("meter.analysis.avg.month")}</dt>
          <dd>
            {fmtAmount((p.perDay * 365.25) / 12)} {unit}
          </dd>
        </div>
      </dl>
      {reference && p.litresPerDay !== null && <p className="hint">{t("meter.analysis.pp.reference", { litres: WATER_LITRES_PER_PERSON_DE })}</p>}
    </div>
  );
}

/* ---------- tiles and cost breakdown ---------- */

function Tiles({ b, currency, feedIn, hideAdvances, today }: { b: BucketOut; currency: string; feedIn: boolean; hideAdvances: boolean; today: string }) {
  const finished = b.end < today;
  if (!hideAdvances && b.advances_total > 0 && b.balance !== null) {
    // money to you: a refund, or (feed-in) remuneration the grid operator still owes
    const refund = b.balance >= 0;
    const paidPct = Math.min(100, (b.advances_paid / b.advances_total) * 100);
    const rec = b.recommended_advance;
    const interval = advanceInterval(b.advance_period_months);
    // water with a separate waste water advance: one recommendation per advance
    const split = b.recommended_waste_water_advance !== null && b.waste_water_advance_amount !== null;
    // some payment counts only in part (it also pays for days outside the period): say so
    const partShares = !!b.advances_prorated && (b.advance_payments ?? []).some((p) => p.days !== null && p.days < p.interval_days);
    return (
      <div className="tiles">
        <div className="tile2">
          <span className="tile2-label">
            <Icon name="wallet" size={16} /> {feedIn ? t("meter.analysis.tiles.payouts") : t("meter.analysis.tiles.advances")}
            <AdvancesTip b={b} currency={currency} feedIn={feedIn} />
          </span>
          <span className="tile2-value">{fmtMoney0(b.advances_paid, currency)}</span>
          <span className="tile2-sub">{t("meter.analysis.tiles.of_total", { total: fmtMoney0(b.advances_total, currency) })}</span>
          {partShares && (
            <span className="tile2-sub">
              {t("meter.analysis.tiles.prorated", { from: fmtDayMonth(b.covered_from && b.covered_from > b.start ? b.covered_from : b.start), to: fmtDayMonth(b.end) })}
            </span>
          )}
          {b.waste_water_advances_total > 0 && (
            <span className="tile2-sub">{t("meter.analysis.tiles.of_which_waste_water", { amount: fmtMoney0(b.waste_water_advances_total, currency) })}</span>
          )}
          <span className="tile2-bar" aria-hidden="true">
            <span style={{ width: `${paidPct}%` }} />
          </span>
        </div>
        <div className={`tile2 tone-${refund ? "good" : "bad"} is-tinted`}>
          <span className="tile2-label">
            <Icon name={refund ? "refund" : "payment"} size={16} />{" "}
            {finished ? t("meter.analysis.tiles.calculated") : balanceLabel(b.balance, feedIn)}
            <BalanceTip b={b} currency={currency} finished={finished} feedIn={feedIn} />
          </span>
          <span className="tile2-value">
            {finished ? (refund ? "+" : "−") : "≈ "}
            {fmtMoney0(Math.abs(b.balance), currency)}
          </span>
          {!finished && split ? (
            <>
              {rec !== null && b.advance_amount !== null && (
                <span className="tile2-sub">{partAdvanceText("water", rec, b.advance_amount, b.advance_period_months, currency)}</span>
              )}
              <span className="tile2-sub">
                {partAdvanceText("waste_water", b.recommended_waste_water_advance!, b.waste_water_advance_amount!, b.waste_water_advance_period_months, currency)}
              </span>
            </>
          ) : !finished && rec !== null && b.advance_amount !== null ? (
            <span className="tile2-sub">
              {Math.abs(rec - b.advance_amount) <= 1
                ? t("meter.analysis.tiles.advance_ok", { amount: fmtMoney0(b.advance_amount, currency) })
                : feedIn
                  ? t("meter.analysis.tiles.payout_rec", { amount: `${fmtMoney0(rec, currency)}${interval ? ` ${interval}` : ""}` })
                  : t("meter.analysis.tiles.advance_rec", {
                    amount: `${fmtMoney0(rec, currency)}${interval ? ` ${interval}` : ""}`,
                    refund: refund ? "yes" : "no",
                  })}
            </span>
          ) : (
            <span className="tile2-sub">
              {finished ? balanceLabel(b.balance, feedIn) : t("meter.analysis.tiles.expected")}
            </span>
          )}
        </div>
      </div>
    );
  }
  return (
    <div className="tiles">
      <div className="tile2">
        <span className="tile2-label">
          <Icon name={feedIn ? "wallet" : moneyIcon(currency)} size={16} />{" "}
          {feedIn ? t("meter.analysis.tiles.revenue_so_far") : t("meter.analysis.tiles.costs_so_far")}
          <SoFarTip b={b} feedIn={feedIn} />
        </span>
        <span className="tile2-value">{fmtMoney0(b.costs.total, currency)}</span>
        <span className="tile2-sub">{t("meter.analysis.tiles.until", { date: fmtDate(b.data_end ?? b.end) })}</span>
      </div>
      <div className="tile2">
        <span className="tile2-label">
          <Icon name="forecast" size={16} /> {hasForecast(b) ? t("meter.analysis.projection") : t("meter.analysis.tiles.total")}
          {hasForecast(b) && <ProjectionTip b={b} currency={currency} />}
        </span>
        <span className="tile2-value">
          {hasForecast(b) ? "≈ " : ""}
          {fmtMoney0(b.projected_costs, currency)}
        </span>
        <span className="tile2-sub">
          {bucketName(b)}
          {sinceSuffix(b)}
        </span>
      </div>
    </div>
  );
}

/** What the settlement brings: refund / additional payment, for feed-in still owed to you / to pay back. */
function balanceLabel(balance: number, feedIn: boolean): string {
  if (feedIn) return balance >= 0 ? t("meter.analysis.feed_in_owed") : t("meter.analysis.feed_in_repay");
  return balance >= 0 ? t("meter.analysis.refund") : t("meter.analysis.additional_payment");
}

/** The contract ran before the first reading: that time is estimated. Says on what, and how to make it exact. */
function EstimateNote({ b, meter }: { b: BucketOut; meter: MeterOut }) {
  if (!b.estimated_from || !b.estimated_to) return null;
  const basis = b.estimate_basis ?? "readings";
  return (
    <p className="note">
      <Icon name="forecast" size={16} />
      <span>
        {rich(
          t("meter.analysis.estimate_note", {
            from: fmtDate(b.estimated_from),
            to: fmtDate(b.estimated_to),
            first: fmtDate(addDays(b.estimated_to, 1)),
            basis,
          }),
          { b: B },
        )}{" "}
        <Link to={`/meters/${meter.id}/readings`}>{t("meter.analysis.estimate_note_reading")}</Link>
        {basis !== "supplier" && (
          <>
            {" · "}
            <Link to={`/meters/${meter.id}/settings`}>{t("meter.analysis.estimate_note_annual")}</Link>
          </>
        )}
      </span>
    </p>
  );
}

/** "Drinking water 20 € fits" / "Waste water 35 € monthly recommended" for one of two separate advances. */
function partAdvanceText(part: "water" | "waste_water", rec: number, current: number, months: number | null, currency: string): string {
  if (Math.abs(rec - current) <= 1) return t("meter.analysis.tiles.part_advance_ok", { part, amount: fmtMoney0(current, currency) });
  const interval = advanceInterval(months);
  return t("meter.analysis.tiles.part_advance_rec", {
    part,
    amount: `${fmtMoney0(rec, currency)}${interval ? ` ${interval}` : ""}`,
    refund: rec < current ? "yes" : "no",
  });
}

interface CostLine {
  kind: CostKind;
  label: string;
  icon: string;
  value: number;
  credit?: boolean;
}

function costLines(b: BucketOut, feedIn: boolean): CostLine[] {
  const f = b.forecast_costs;
  const c = b.costs;
  const lines: CostLine[] = [
    {
      kind: feedIn ? "feed_in" : "energy",
      label: feedIn ? t("meter.analysis.cost.feed_in") : t("meter.analysis.cost.energy"),
      icon: feedIn ? "wallet" : "electricity",
      value: c.energy + f.energy,
    },
  ];
  if (c.base + f.base) lines.push({ kind: "base", label: t("meter.analysis.cost.base"), icon: "home", value: c.base + f.base });
  if (c.meter + f.meter) lines.push({ kind: "meter", label: t("meter.analysis.cost.meter"), icon: "gauge", value: c.meter + f.meter });
  if (c.waste_water + f.waste_water)
    lines.push({ kind: "waste_water", label: t("meter.analysis.cost.waste_water"), icon: "water_cold", value: c.waste_water + f.waste_water });
  if (c.bonus + f.bonus) lines.push({ kind: "bonus", label: t("meter.analysis.cost.bonus"), icon: "gift", value: c.bonus + f.bonus, credit: true });
  return lines;
}

/** Averages: projection over the covered part, or the measured part of an unfinished bucket. */
function averageBasis(b: BucketOut): { consumption: number; costs: number; days: number; from: string; to: string } {
  if (b.complete || hasForecast(b) || !b.data_start || !b.data_end) {
    // the projection covers the costed days: from the estimate before the first reading, else the first reading
    const first = b.covered_from ?? b.data_start;
    const from = first && first > b.start ? first : b.start;
    const days = from > b.start ? daysInclusive(from, b.end) : b.days;
    return { consumption: b.projected_consumption, costs: b.projected_costs, days, from, to: b.end };
  }
  return { consumption: b.consumption, costs: b.costs.total, days: daysInclusive(b.data_start, b.data_end), from: b.data_start, to: b.data_end };
}

function Breakdown({
  b,
  unit,
  currency,
  feedIn,
  noCosts,
  billedViaParent,
  yearEstimate,
  today,
}: {
  b: BucketOut;
  unit: string;
  currency: string;
  feedIn: boolean;
  noCosts: boolean;
  billedViaParent: string | null;
  yearEstimate: YearEstimateOut | null;
  today: string;
}) {
  const forecast = hasForecast(b);
  const from = coveredFrom(b);
  // the running bucket covers only the time since the first reading: add the estimate for a whole year
  const est = from && yearEstimate && b.end >= today ? yearEstimate : null;
  const untariffed = !noCosts && noTariff(b);
  const lines = noCosts || untariffed ? [] : costLines(b, feedIn);
  const max = Math.max(0.01, ...lines.map((l) => Math.abs(l.value)));
  const basis = averageBasis(b);
  const avg = (factor: number) => (basis.days > 0 ? factor / basis.days : 0);
  const low = b.projected_costs_low;
  const high = b.projected_costs_high;
  const spread = forecast && low !== null && high !== null && Math.abs(high - low) >= 1;
  return (
    <section className="card pad costcard">
      <header className="card-head">
        <div className="card-title">
          <span className="section-head-icon" aria-hidden="true">
            <Icon name={noCosts ? "gauge" : feedIn ? "wallet" : "receipt"} size={18} />
          </span>
          <div>
            <h2>
              {t("meter.analysis.bd.title", { what: noCosts ? "consumption" : feedIn ? "feed_in" : "costs", name: bucketName(b) })}
            </h2>
            <p className="muted small">
              {fmtDate(from ?? b.start)} – {fmtDate(b.end)}
              {forecast ? ` · ${t("meter.analysis.bd.projected")}` : ""}
            </p>
          </div>
        </div>
      </header>
      {!noCosts && billedViaParent && (
        <p className="note">
          <Icon name="link" size={16} />
          <span>{rich(t("meter.analysis.bd.via_parent", { name: billedViaParent }))}</span>
        </p>
      )}
      <ExceptionNote items={b.exceptions} />
      {est && from && (
        <p className="note">
          <Icon name="forecast" size={16} />
          <span>
            {rich(
              t("meter.analysis.bd.year_estimate", {
                amount: `${fmtAmount(est.consumption)} ${unit}`.trim(),
                hasCosts: !noCosts && !untariffed && est.costs !== null ? "yes" : "no",
                costs: fmtMoney0(est.costs ?? 0, currency),
                low: fmtAmount(est.low),
                high: fmtAmount(est.high),
                from: fmtDate(from),
              }),
            )}
          </span>
        </p>
      )}
      <ul className="bd-lines">
        <li className="bd-usage">
          <span className="bd-label">
            <Icon name="gauge" size={16} /> <span>{feedIn ? t("meter.analysis.fed_in") : t("common.consumption")}</span>
            <ConsumptionTip b={b} unit={unit} title={feedIn ? t("meter.analysis.fed_in") : t("common.consumption")} />
          </span>
          <span className="bd-value">
            {forecast ? "≈ " : ""}
            {fmtAmount(b.projected_consumption)} {unit}
          </span>
          {forecast && (
            <span className="bd-sub muted small">
              {t("meter.analysis.bd.measured_estimated", {
                measured: fmtAmount(b.consumption),
                estimated: fmtAmount(b.forecast_consumption),
                low: fmtAmount(b.forecast_low),
                high: fmtAmount(b.forecast_high),
              })}
            </span>
          )}
        </li>
        {lines.map((l) => (
          <li key={l.label} className={l.credit ? "is-credit" : ""}>
            <span className="bd-label">
              <Icon name={l.icon} size={16} /> <span>{l.label}</span>
              <CostLineTip kind={l.kind} label={l.label} b={b} unit={unit} currency={currency} value={l.value} feedIn={feedIn} />
            </span>
            <span className="bd-value">{fmtMoney(l.value, currency)}</span>
            <span className="bd-bar" aria-hidden="true">
              <span style={{ width: `${(Math.abs(l.value) / max) * 100}%` }} />
            </span>
          </li>
        ))}
        {!noCosts && (
          <li className="bd-total">
            <span className="bd-label">
              <span>{feedIn ? t("meter.analysis.bd.revenue") : t("meter.analysis.bd.sum")}</span>
              <SumTip title={feedIn ? t("meter.analysis.bd.revenue") : t("meter.analysis.bd.sum")} spread={spread} />
            </span>
            <span className="bd-value">
              {untariffed ? (
                t("meter.analysis.no_tariff")
              ) : (
                <>
                  {forecast ? "≈ " : ""}
                  {fmtMoney(b.projected_costs, currency)}
                </>
              )}
            </span>
            {spread && !untariffed && (
              <span className="bd-sub muted small">
                {t("meter.analysis.bd.range", {
                  low: fmtMoney0(Math.min(low!, high!), currency),
                  high: fmtMoney0(Math.max(low!, high!), currency),
                })}
              </span>
            )}
          </li>
        )}
      </ul>
      {basis.days > 0 && (
        <dl className="averages3">
          {(
            [
              ["meter.analysis.avg.day", 1],
              ["meter.analysis.avg.week", 7],
              ["meter.analysis.avg.month", 365.25 / 12],
            ] as const
          ).map(([label, f]) => (
            <div key={label}>
              <dt>
                {t(label)}
                {f === 1 && <AveragesTip consumption={basis.consumption} days={basis.days} from={basis.from} to={basis.to} unit={unit} />}
              </dt>
              <dd>
                {fmtAmount(basis.consumption * avg(f))} {unit}
              </dd>
              {!noCosts && !untariffed && <dd className="muted small">{fmtMoney(basis.costs * avg(f), currency)}</dd>}
            </div>
          ))}
        </dl>
      )}
      <PerPersonBlock b={b} unit={unit} />
    </section>
  );
}

function RatioCard({ b, unit }: { b: BucketOut; unit: string }) {
  const forecast = b.forecast_consumption !== 0;
  return (
    <section className="card pad costcard">
      <header className="card-head">
        <div className="card-title">
          <span className="section-head-icon" aria-hidden="true">
            <Icon name="layers" size={18} />
          </span>
          <div>
            <h2>{t("meter.analysis.ratio.title", { name: bucketName(b) })}</h2>
            <p className="muted small">
              {fmtDate(b.start)} – {fmtDate(b.end)}
            </p>
          </div>
        </div>
      </header>
      <ExceptionNote items={b.exceptions} />
      <ul className="bd-lines">
        <li className="bd-usage">
          <span className="bd-label">{forecast ? t("meter.analysis.ratio.so_far") : t("common.value")}</span>
          <span className="bd-value">
            {fmtRatio(b.consumption)} {unit}
          </span>
        </li>
        {forecast && (
          <li>
            <span className="bd-label">{t("meter.analysis.projection")}</span>
            <span className="bd-value">≈ {fmtRatio(b.projected_consumption)}</span>
          </li>
        )}
        {b.previous_consumption !== null && (
          <li>
            <span className="bd-label">{t("meter.analysis.ratio.comparison")}</span>
            <span className="bd-value">
              {fmtRatio(b.previous_consumption)}{" "}
              <TrendChip change={compareChange(b.consumption, b.previous_consumption, null)} sameText={t("meter.analysis.same_prev_period")} />
            </span>
          </li>
        )}
      </ul>
      <p className="hint">{t("meter.analysis.ratio.hint")}</p>
    </section>
  );
}

/* ---------- period list ---------- */

function BucketRow({
  b,
  period,
  unit,
  currency,
  feedIn,
  ratio,
  noCosts,
  refMonth,
}: {
  b: BucketOut;
  period: Period;
  unit: string;
  currency: string;
  feedIn: boolean;
  ratio: boolean;
  noCosts: boolean;
  /** the meter's average month (for judging changes) */
  refMonth: number | null;
}) {
  const [open, setOpen] = useState(false);
  const forecast = isForecastBucket(b, ratio);
  const value = forecast ? b.projected_consumption : b.consumption;
  const sub = bucketSub(b, forecast);
  return (
    <li className={`prow ${open ? "is-open" : ""}`}>
      <button type="button" className="prow-main" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="prow-label">
          <span>{bucketTitle(b, period)}</span>
          {sub && <span className="muted small">{sub}</span>}
          <ExceptionBadges items={b.exceptions} />
        </span>
        <span className="prow-values">
          <span className="prow-value">
            {forecast ? "≈ " : ""}
            {ratio ? fmtRatio(value) : fmtWhole(value)} <small>{unit}</small>
          </span>
          {!noCosts && !ratio && <span className="muted small">{costsText(b, b.projected_costs, currency)}</span>}
        </span>
        <TrendChip
          change={compareChange(b.consumption, b.previous_consumption, ratio ? null : referenceFor(refMonth, measuredDays(b)))}
          unit={unit}
          inverse={feedIn}
          sameText={sameTextFor(period)}
          title={t("meter.analysis.change_title")}
        />
        <Icon name="chevron" size={16} className="prow-chevron" />
      </button>
      <div className="collapse" {...({ inert: open ? undefined : "" } as object)}>
        <div className="collapse-inner">
          <BucketDetail b={b} unit={unit} currency={currency} feedIn={feedIn} ratio={ratio} noCosts={noCosts} />
        </div>
      </div>
    </li>
  );
}

const isForecastBucket = (b: BucketOut, ratio: boolean) => (ratio ? b.forecast_consumption !== 0 : hasForecast(b));

/** Second line of a bucket: "Prognose" for pure forecasts, the measured span of a running one. */
function bucketSub(b: BucketOut, forecast: boolean): string | null {
  if (!b.data_start && forecast) return t("common.forecast");
  if (!b.complete && b.data_start) return t("meter.analysis.so_far_span", { from: fmtDate(b.data_start), to: fmtDate(b.data_end) });
  return null;
}

/** Facts of one bucket: span, measured / estimated amount, cost lines, comparison, balance. */
function BucketDetail({ b, unit, currency, feedIn, ratio, noCosts }: { b: BucketOut; unit: string; currency: string; feedIn: boolean; ratio: boolean; noCosts: boolean }) {
  const forecast = isForecastBucket(b, ratio);
  const untariffed = !noCosts && !ratio && noTariff(b);
  const lines = noCosts || ratio || untariffed ? [] : costLines(b, feedIn);
  return (
    <dl className="prow-detail">
      <div>
        <dt>{t("common.period")}</dt>
        <dd>
          {fmtDate(b.start)} – {fmtDate(b.end)}
        </dd>
      </div>
      <div>
        <dt>{forecast ? t("meter.analysis.measured_label") : feedIn ? t("meter.analysis.fed_in") : t("common.consumption")}</dt>
        <dd>
          {ratio ? fmtRatio(b.consumption) : fmtAmount(b.consumption)} {unit}
        </dd>
      </div>
      {forecast && !ratio && (
        <div>
          <dt>{t("meter.analysis.estimated")}</dt>
          <dd>
            + {fmtAmount(b.forecast_consumption)} {unit} <span className="muted small">({fmtAmount(b.forecast_low)} – {fmtAmount(b.forecast_high)})</span>
          </dd>
        </div>
      )}
      {lines.map((l) => (
        <div key={l.label}>
          <dt>{l.label}</dt>
          <dd>{fmtMoney(l.value, currency)}</dd>
        </div>
      ))}
      {untariffed && (
        <div>
          <dt>{t("common.costs")}</dt>
          <dd className="muted">{t("meter.analysis.no_tariff")}</dd>
        </div>
      )}
      {!ratio && <PerPersonRow b={b} unit={unit} />}
      {b.previous_consumption !== null && (
        <div>
          <dt>{t("meter.analysis.compare_before")}</dt>
          <dd>
            {ratio ? fmtRatio(b.previous_consumption) : fmtAmount(b.previous_consumption)} {unit}
          </dd>
        </div>
      )}
      {!noCosts && !ratio && b.advances_total > 0 && b.balance !== null && (
        <div>
          <dt>{balanceLabel(b.balance, feedIn)}</dt>
          <dd className={b.balance >= 0 ? "text-good" : "text-bad"}>{fmtMoney(Math.abs(b.balance), currency)}</dd>
        </div>
      )}
    </dl>
  );
}

/** Row "Per person" in the facts of one period. */
function PerPersonRow({ b, unit }: { b: BucketOut; unit: string }) {
  const { persons } = useContext(PersonsContext);
  const p = perPersonOf(b, persons, unit);
  if (!p) return null;
  return (
    <div>
      <dt>{t("meter.analysis.pp.title")}</dt>
      <dd>
        {fmtAmount(p.total)} {unit} <span className="muted small">· {t("meter.analysis.pp.daily", { daily: fmtPerDay(p, unit) })}</span>
      </dd>
    </div>
  );
}

/* ---------- month grid ---------- */

/** Tile amounts: whole numbers, one decimal only below 10 (ratios keep their own format). */
const fmtTile = (v: number, ratio: boolean) => (ratio ? fmtRatio(v) : fmtNumber(v, Math.abs(v) >= 10 ? 0 : 1));

/**
 * The twelve months of a year as compact tiles (rows of quarters / half-years) instead of a long list.
 * Each tile carries a small bar against the year's strongest month; a click opens the month's facts
 * below the grid and selects the month in the chart above.
 */
function MonthGrid({
  year,
  buckets,
  unit,
  currency,
  feedIn,
  ratio,
  noCosts,
  refMonth,
  today,
  selected,
  onSelect,
  color,
}: {
  year: number;
  buckets: BucketOut[];
  unit: string;
  currency: string;
  feedIn: boolean;
  ratio: boolean;
  noCosts: boolean;
  refMonth: number | null;
  today: string;
  selected: number;
  onSelect: (month: number) => void;
  color: string;
}) {
  const [open, setOpen] = useState(false);
  useEffect(() => setOpen(false), [year]);
  const months = useMemo(() => Array.from({ length: 12 }, (_, i) => buckets.find((b) => b.start === `${year}-${pad2(i + 1)}-01`)), [buckets, year]);
  const totalOf = (b: BucketOut) => (isForecastBucket(b, ratio) ? b.projected_consumption : b.consumption);
  const max = Math.max(0, ...months.map((b) => (b ? Math.abs(totalOf(b)) : 0)));
  const present = months.filter((b): b is BucketOut => !!b);
  const anyForecast = present.some((b) => isForecastBucket(b, ratio));
  const sum = present.reduce((s, b) => s + totalOf(b), 0);
  const sumCosts = present.reduce((s, b) => s + b.projected_costs, 0);
  // no month has a tariff: say so instead of 0 €
  const sumUntariffed = present.length > 0 && present.every(noTariff);
  // keep the selected month rendered while closed, so the panel can animate shut
  const sel = months[selected];
  const panelOpen = open && !!sel;
  const pct = (v: number) => `${max > 0 ? Math.max(0, Math.min(100, (Math.abs(v) / max) * 100)) : 0}%`;

  return (
    <section className="stack-sm">
      <div className="list-title mgrid-title">
        <h2>{t("meter.analysis.months_of", { year })}</h2>
        {!ratio && present.length > 0 && (
          <span className="muted">
            {anyForecast ? "≈ " : ""}
            {fmtWhole(sum)} {unit}
            {!noCosts && ` · ${sumUntariffed ? t("meter.analysis.no_tariff") : fmtMoney0(sumCosts, currency)}`}
          </span>
        )}
      </div>
      <div className="card mgrid-card" style={{ ["--kind" as string]: color }}>
        <div className="mgrid" role="list">
          {months.map((b, i) => {
            if (!b) {
              return (
                <div key={i} role="listitem" className="mtile is-empty">
                  <span className="mtile-month">{MONTHS_SHORT[i]}</span>
                  <span className="mtile-value muted">–</span>
                </div>
              );
            }
            const forecast = isForecastBucket(b, ratio);
            const pure = forecast && !b.data_start;
            const current = b.start <= today && today <= b.end;
            const isSel = open && selected === i;
            const change = compareChange(b.consumption, b.previous_consumption, ratio ? null : referenceFor(refMonth, measuredDays(b)));
            return (
              <div key={i} role="listitem">
                <button
                  type="button"
                  className={`mtile ${pure ? "is-forecast" : ""} ${current ? "is-current" : ""} ${isSel ? "is-selected" : ""}`}
                  aria-expanded={isSel}
                  aria-label={t("meter.analysis.month_aria", {
                    month: fmtMonthYear(b.start),
                    state: pure ? "forecast" : current ? "current" : "other",
                  })}
                  onClick={() => {
                    if (isSel) setOpen(false);
                    else {
                      onSelect(i);
                      setOpen(true);
                    }
                  }}
                >
                  <span className="mtile-head">
                    <span className="mtile-month">{MONTHS_SHORT[i]}</span>
                    {b.exceptions.length > 0 && (
                      <span className="mtile-flag" title={b.exceptions.map((e) => `${e.label}: ${exceptionTitle(e)}`).join("\n")}>
                        <Icon name="flag" size={12} />
                      </span>
                    )}
                    {current && <span className="mtile-now">{t("meter.analysis.running")}</span>}
                  </span>
                  <span className="mtile-value">
                    {forecast ? "≈ " : ""}
                    {fmtTile(totalOf(b), ratio)} <small>{unit}</small>
                  </span>
                  <span className="mtile-foot">
                    {!noCosts && !ratio ? <span className="muted small">{costsText(b, b.projected_costs, currency)}</span> : <span />}
                    {!pure && (
                      <TrendChip
                        change={change}
                        unit={unit}
                        inverse={feedIn}
                        sameText="≈"
                        title={t("meter.analysis.change_title_month")}
                      />
                    )}
                  </span>
                  <span className="mtile-bar" aria-hidden="true">
                    {ratio ? (
                      <span className={forecast ? "mtile-fc" : "mtile-measured"} style={{ width: pct(totalOf(b)) }} />
                    ) : (
                      <>
                        <span className="mtile-measured" style={{ width: pct(b.consumption) }} />
                        <span className="mtile-fc" style={{ width: pct(b.forecast_consumption) }} />
                      </>
                    )}
                  </span>
                </button>
              </div>
            );
          })}
        </div>
        <div className={`mgrid-detail-wrap ${panelOpen ? "is-open" : ""}`}>
          <div className="collapse" {...({ inert: panelOpen ? undefined : "" } as object)}>
            <div className="collapse-inner">
              {sel && (
                <div className="mgrid-detail">
                  <div className="mgrid-detail-head">
                    <span className="prow-label">
                      <span>{bucketTitle(sel, "month")}</span>
                      {bucketSub(sel, isForecastBucket(sel, ratio)) && <span className="muted small">{bucketSub(sel, isForecastBucket(sel, ratio))}</span>}
                      <ExceptionBadges items={sel.exceptions} />
                    </span>
                    <button type="button" className="icon-btn icon-btn-sm" onClick={() => setOpen(false)} aria-label={t("meter.analysis.close_details")}>
                      <Icon name="close" size={18} />
                    </button>
                  </div>
                  <BucketDetail b={sel} unit={unit} currency={currency} feedIn={feedIn} ratio={ratio} noCosts={noCosts} />
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

/* ---------- page ---------- */

export function Analysis({ meter, currency }: { meter: MeterOut; currency: string }) {
  const [params, setParams] = useSearchParams();
  const rawPeriod = params.get("period");
  const period: Period = (PERIODS as readonly string[]).includes(rawPeriod ?? "") ? (rawPeriod as Period) : "month";
  const nowYear = Number(todayISO().slice(0, 4));
  // "jahr" is the parameter's old (German) name, still read for saved links
  const selYear = Number(params.get("year") ?? params.get("jahr")) || nowYear;
  const customStart = params.get("start") ?? `${nowYear}-01-01`;
  const customEnd = params.get("end") ?? todayISO();
  const custom = period === "custom";
  const customValid = !custom || (!!customStart && !!customEnd && customStart <= customEnd);
  const isMonth = period === "month";

  const stats = useStatistics(
    meter.id,
    period,
    isMonth ? `${selYear - 1}-01-01` : custom ? customStart : undefined,
    isMonth ? `${selYear}-12-31` : custom ? customEnd : undefined,
    customValid,
  );
  const yearStats = useStatistics(meter.id, "year");
  const heatmap = useHeatmap(meter.id);
  const tempDependent = !!(stats.data ?? yearStats.data)?.temperature_dependent;
  const [showTemp, setShowTemp] = useStoredFlag("meterbook.tempOverlay");
  const weather = useWeather(meter.property_id, "month", `${selYear}-01-01`, `${selYear}-12-31`, isMonth && tempDependent);
  const weatherMonths = useMemo(() => {
    const out: (WeatherPoint | undefined)[] = Array(12).fill(undefined);
    for (const p of weather.data?.points ?? []) if (p.start.startsWith(String(selYear))) out[Number(p.start.slice(5, 7)) - 1] = p;
    return out;
  }, [weather.data, selYear]);
  const { data: meters } = useMeters(meter.property_id);
  const { properties } = useCurrentProperty();
  const property = properties.find((p) => p.id === meter.property_id);

  const data = stats.data;
  const feedIn = isFeedIn(meter.kind);
  const color = meterLook(meter).color;
  const unit = data?.unit ?? meter.unit;
  const today = data?.today ?? yearStats.data?.today ?? todayISO();
  const ratio = data?.is_ratio ?? yearStats.data?.is_ratio ?? isRatioFormula(meter.formula);
  const noCosts = ratio || !meter.costs_enabled;
  const parent = meters?.find((m) => m.id === meter.parent_id);
  const billedViaParent = (data ?? yearStats.data)?.billed_via_parent ? (parent?.name ?? t("meter.analysis.the_main_meter")) : null;
  const buckets = useMemo(() => data?.buckets ?? [], [data]);
  const personsInfo = useMemo<PersonsInfo>(
    () => ({
      persons: isWater(meter.kind) && !ratio && !meter.formula ? (property?.household_size ?? 0) : null,
      // the German average covers cold and hot water together: compare it on the cold water meter
      reference: meter.kind === "water_cold" && (property?.country ?? "DE").toUpperCase() === "DE",
    }),
    [meter.kind, meter.formula, ratio, property?.household_size, property?.country],
  );

  const setParam = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v === null) next.delete(k);
      else next.set(k, v);
    }
    setParams(next, { replace: true });
  };

  /* month view */
  const heatYears = heatmap.data?.years.map((y) => y.year) ?? [];
  const minYear = heatYears.length ? Math.min(...heatYears) : selYear;
  const maxYear = heatYears.length ? Math.max(...heatYears) : selYear;
  const curMonths = useMemo(() => monthData(selYear, heatmap.data, buckets, ratio, noCosts), [selYear, heatmap.data, buckets, ratio, noCosts]);
  const prevMonths = useMemo(() => monthData(selYear - 1, heatmap.data, buckets, ratio, noCosts), [selYear, heatmap.data, buckets, ratio, noCosts]);
  // the meter's average month: reference for judging changes (no "+300 %" on tiny bases)
  const refMonth = useMemo(() => (ratio ? null : averageMonth(curMonths.map(monthTotal), prevMonths.map(monthTotal))), [ratio, curMonths, prevMonths]);
  const currentMonth = selYear === nowYear ? Number(today.slice(5, 7)) - 1 : null;
  const defaultMonth = currentMonth ?? Math.max(0, curMonths.reduce((last, d, i) => (d ? i : last), 11));
  const [month, setMonth] = useState<number | null>(null);
  const selMonth = month ?? defaultMonth;
  useEffect(() => setMonth(null), [selYear, meter.id]);

  /* bar views */
  const size = WINDOW[period] ?? 12;
  const [offsetState, setOffsetState] = useState<number | null>(null);
  const [picked, setPicked] = useState<number | null>(null);
  useEffect(() => {
    setOffsetState(null);
    setPicked(null);
  }, [period, meter.id, customStart, customEnd]);
  // default window: the running period near the right edge (at most two forecast periods after it)
  const runningIdx = buckets.findIndex((b) => b.start <= today && today <= b.end);
  const defaultOffset = runningIdx >= 0 ? Math.max(0, buckets.length - runningIdx - 1 - 2) : 0;
  const offset = Math.min(offsetState ?? defaultOffset, Math.max(0, buckets.length - 1));
  const setOffset = (f: (o: number) => number) => setOffsetState(f(offset));
  const endIdx = Math.max(0, buckets.length - offset);
  const startIdx = Math.max(0, endIdx - size);
  const windowBuckets = isMonth ? [] : buckets.slice(startIdx, endIdx);
  const currentIdx = windowBuckets.findIndex((b) => b.start <= today && today <= b.end);
  const selIdx = picked ?? (currentIdx >= 0 ? currentIdx : windowBuckets.length - 1);
  const selBucket = windowBuckets[selIdx];
  const bars: PeriodBar[] = windowBuckets.map((b) => {
    const r = ratio ? (b.forecast_consumption !== 0 ? b.projected_consumption : b.consumption) : 0;
    return {
      key: `${b.start}-${b.label}`,
      label: axisLabel(b, period),
      title: bucketTitle(b, period),
      measured: ratio ? r : b.consumption,
      forecast: ratio ? 0 : b.forecast_consumption,
      partial: ratio ? b.forecast_consumption !== 0 || !b.complete : !b.complete && !hasForecast(b),
    };
  });

  /* focus bucket for tiles and breakdown */
  const yearBuckets = yearStats.data?.buckets ?? [];
  const focus: BucketOut | undefined =
    period === "year" || period === "contract"
      ? selBucket
      : isMonth
        ? yearBuckets.find((b) => b.start.startsWith(String(selYear)))
        : (yearBuckets.find((b) => b.start <= today && today <= b.end) ?? yearBuckets[yearBuckets.length - 1]);

  /* period list */
  const [shown, setShown] = useState(LIST_PAGE);
  useEffect(() => setShown(LIST_PAGE), [period, meter.id]);
  const listBuckets = useMemo(() => {
    const list = isMonth ? buckets.filter((b) => b.start.startsWith(String(selYear))) : buckets;
    return [...list].reverse();
  }, [buckets, isMonth, selYear]);

  const fmtV = (v: number) => (ratio ? fmtRatio(v) : fmtWhole(v));
  const extraActive = EXTRA_PERIODS.find((e) => e.p === period);

  /* detail row */
  let detail: JSX.Element | null = null;
  if (isMonth) {
    const c = curMonths[selMonth];
    const p = prevMonths[selMonth];
    const cTotal = monthTotal(c);
    const pTotal = monthTotal(p);
    detail = (
      <DetailRow
        title={`${fmtMonthYear(`${selYear}-${pad2(selMonth + 1)}`)}${sinceSuffix(buckets.find((b) => b.start === `${selYear}-${pad2(selMonth + 1)}-01`))}`}
        value={cTotal === null ? t("common.no_data") : `${c && c.forecast > 0 ? "≈ " : ""}${fmtV(cTotal)} ${unit}`}
        costs={
          noCosts
            ? null
            : noTariff(buckets.find((b) => b.start === `${selYear}-${pad2(selMonth + 1)}-01`))
              ? t("meter.analysis.no_tariff")
              : c && c.costs !== null
                ? fmtMoney0(c.costs, currency)
                : null
        }
        compareLabel={t("meter.analysis.prev_year")}
        compareValue={pTotal === null ? null : `${fmtV(pTotal)} ${unit}`}
        change={compareChange(cTotal, pTotal, ratio ? null : referenceFor(refMonth, new Date(selYear, selMonth + 1, 0).getDate()))}
        unit={unit}
        sameText={t("common.trend.same")}
        inverse={feedIn}
        extra={
          tempDependent ? (
            <WeatherLine
              point={weatherMonths[selMonth]}
              bucket={buckets.find((b) => b.start === `${selYear}-${pad2(selMonth + 1)}-01`)}
              inverse={feedIn}
              reference={referenceFor(refMonth, new Date(selYear, selMonth + 1, 0).getDate())}
              unit={unit}
            />
          ) : personsInfo.persons ? (
            <PerPersonLine b={buckets.find((b) => b.start === `${selYear}-${pad2(selMonth + 1)}-01`)} unit={unit} />
          ) : null
        }
      />
    );
  } else if (selBucket) {
    const fc = ratio ? selBucket.forecast_consumption !== 0 : hasForecast(selBucket);
    const v = fc ? selBucket.projected_consumption : selBucket.consumption;
    detail = (
      <DetailRow
        title={`${bucketTitle(selBucket, period)}${sinceSuffix(selBucket)}`}
        value={`${fc ? "≈ " : ""}${fmtV(v)} ${unit}`}
        costs={noCosts ? null : costsText(selBucket, selBucket.projected_costs, currency)}
        compareLabel={period === "year" ? t("meter.analysis.prev_year") : t("meter.analysis.before")}
        compareValue={selBucket.previous_consumption === null ? null : `${fmtV(selBucket.previous_consumption)} ${unit}`}
        change={compareChange(selBucket.consumption, selBucket.previous_consumption, ratio ? null : referenceFor(refMonth, measuredDays(selBucket)))}
        unit={unit}
        sameText={period === "year" ? t("common.trend.same") : t("meter.analysis.same_prev_period")}
        inverse={feedIn}
        extra={
          tempDependent ? (
            <WeatherLine bucket={selBucket} inverse={feedIn} reference={referenceFor(refMonth, measuredDays(selBucket))} unit={unit} />
          ) : personsInfo.persons && !ratio ? (
            <PerPersonLine b={selBucket} unit={unit} />
          ) : null
        }
      />
    );
  }

  const fetching = stats.isFetching && !stats.isLoading;

  return (
    <PersonsContext.Provider value={personsInfo}>
      <div className="stack analysis">
        <div className="period-bar">
          <div className="segmented" role="tablist" aria-label={t("common.period")}>
            {MAIN_PERIODS.map(({ p, labelKey }) => (
              <button key={p} type="button" role="tab" aria-selected={p === period} className={p === period ? "active" : ""} onClick={() => setParam({ period: p === "month" ? null : p })}>
                {t(labelKey)}
              </button>
            ))}
          </div>
          <Menu
            label={t("meter.analysis.more_periods")}
            buttonClass={`seg-more ${extraActive ? "active" : ""}`}
            buttonContent={extraActive ? <span>{t(extraActive.labelKey)}</span> : <Icon name="more" size={20} />}
          >
            {EXTRA_PERIODS.map(({ p, labelKey }) => (
              <button
                key={p}
                type="button"
                role="menuitem"
                className={`menu-item ${p === period ? "is-active" : ""}`}
                onClick={() => {
                  setParam({ period: p });
                  // the date fields appear under the period bar: show them (phones scroll them out of view)
                  if (p === "custom") {
                    window.setTimeout(() => {
                      const range = document.getElementById("analysis-range");
                      range?.scrollIntoView({ block: "center", behavior: "smooth" });
                      range?.querySelector("input")?.focus({ preventScroll: true });
                    }, 60);
                  }
                }}
              >
                <Icon name={p === "day" ? "calendar" : "sliders"} size={18} /> {t(labelKey)}
              </button>
            ))}
          </Menu>
        </div>

        {custom && (
          <div className="date-range" id="analysis-range">
            <label className="field">
              <span>{t("meter.analysis.from")}</span>
              <input type="date" value={customStart} max={customEnd} onChange={(e) => setParam({ start: e.target.value || null })} />
            </label>
            <label className="field">
              <span>{t("meter.analysis.to")}</span>
              <input type="date" value={customEnd} min={customStart} onChange={(e) => setParam({ end: e.target.value || null })} />
            </label>
            {!customValid && <p className="field-error">{t("meter.analysis.range_invalid")}</p>}
          </div>
        )}

        {meter.exclude_from_statistics && <div className="alert alert-info">{t("meter.analysis.excluded")}</div>}
        <ErrorBox error={stats.error ?? heatmap.error} />

        <section className={`card chart-card ${fetching ? "is-fetching" : ""}`} style={{ ["--kind" as string]: color }}>
          <header className="chart-card-head">
            <div className="card-title">
              <span className="section-head-icon" aria-hidden="true">
                <Icon name="bars" size={18} />
              </span>
              <h2>{isMonth ? t("meter.analysis.month_compare") : periodTitle(period)}</h2>
            </div>
            {isMonth ? (
              <ChartNav
                label={String(selYear)}
                prevLabel={t("meter.analysis.prev_year_nav")}
                nextLabel={t("meter.analysis.next_year_nav")}
                onPrev={selYear > minYear ? () => setParam({ year: String(selYear - 1), jahr: null }) : undefined}
                onNext={selYear < maxYear ? () => setParam({ year: selYear + 1 === nowYear ? null : String(selYear + 1), jahr: null }) : undefined}
              />
            ) : (
              buckets.length > size && (
                <ChartNav
                  label=""
                  prevLabel={t("meter.analysis.older_periods")}
                  nextLabel={t("meter.analysis.newer_periods")}
                  onPrev={startIdx > 0 ? () => (setOffset((o) => o + size), setPicked(null)) : undefined}
                  onNext={offset > 0 ? () => (setOffset((o) => Math.max(0, o - size)), setPicked(null)) : undefined}
                />
              )
            )}
          </header>
          {isMonth ? (
            <p className="legend small">
              <span className="lg-item">
                <span className="lg lg-prev" /> {selYear - 1}
              </span>
              <span className="lg-item">
                <span className="lg lg-cur" /> {selYear}
              </span>
              <span className="lg-item">
                <span className="lg lg-fc" /> {t("common.forecast")}
              </span>
              {tempDependent && (
                <button type="button" className={`lg-toggle ${showTemp ? "is-on" : ""}`} aria-pressed={showTemp} onClick={() => setShowTemp(!showTemp)}>
                  <Icon name="thermometer" size={14} /> {t("meter.analysis.temperature")}
                </button>
              )}
            </p>
          ) : (
            <p className="legend small">
              <span className="lg-item">
                <span className="lg lg-cur" /> {t("meter.analysis.measured")}
              </span>
              <span className="lg-item">
                <span className="lg lg-fc" /> {t("common.forecast")}
              </span>
            </p>
          )}
          {stats.isLoading || (isMonth && heatmap.isLoading) ? (
            <div className="chart-placeholder" aria-label={t("meter.analysis.chart_loading")} />
          ) : isMonth ? (
            <MonthCompareChart year={selYear} cur={curMonths} prev={prevMonths} color={color} unit={unit} selected={selMonth}
              onSelect={setMonth}
              currentMonth={currentMonth}
              temps={tempDependent && showTemp ? weatherMonths.map((p) => ({ t: p?.t_mean ?? null, est: !!p && p.kind !== "measured" })) : undefined}
            />
          ) : bars.length > 0 ? (
            <PeriodBars bars={bars} selected={selIdx} onSelect={setPicked} color={color} label={t("meter.analysis.chart_label", { period: PERIOD_LABELS[period], unit })} />
          ) : (
            <p className="muted chart-empty">{t("meter.analysis.no_data_range")}</p>
          )}
          {!stats.isLoading && !(isMonth && heatmap.isLoading) && detail}
        </section>

        {data && data.chain.length > 1 && (
          <p className="muted small inline-note">
            <Icon name="history" size={14} />
            <span>{t("meter.analysis.chain", { n: data.chain.length - 1 })}</span>
          </p>
        )}

        {focus && !noCosts && <h2 className="group-title">{t("meter.analysis.group.money")}</h2>}
        {focus && !noCosts && !noTariff(focus) && <Tiles b={focus} currency={currency} feedIn={feedIn} hideAdvances={!!meter.formula} today={today} />}
        {focus && !noCosts && noTariff(focus) && <NoTariffNote kind={meter.tariff === "parent" && parent ? parent.kind : meter.kind} />}
        {focus && <EstimateNote b={focus} meter={meter} />}
        {focus && (ratio ? <RatioCard b={focus} unit={unit} /> : <Breakdown b={focus} unit={unit} currency={currency} feedIn={feedIn} noCosts={noCosts} billedViaParent={billedViaParent} yearEstimate={yearStats.data?.year_estimate ?? null} today={today} />)}
        {/* hold the place of tiles and breakdown while they load (no jump of what follows) */}
        {!focus && (yearStats.isLoading || stats.isLoading) && (
          <div className="card pad analysis-placeholder">
            <Skeleton />
          </div>
        )}

        {((yearStats.data && yearStats.data.forecast_enabled && !ratio && yearStats.data.forecast_method) ||
          (heatmap.data && heatmap.data.years.length > 0) ||
          listBuckets.length > 0) && <h2 className="group-title">{t("meter.analysis.group.details")}</h2>}

        {yearStats.data && yearStats.data.forecast_enabled && !ratio && yearStats.data.forecast_method && (
          <ForecastCard stats={yearStats.data} unit={unit} meter={meter} />
        )}

        {heatmap.data && heatmap.data.years.length > 0 && (
          <details className="card disclosure-card">
            <summary>
              <Icon name="grid" size={18} className="disclosure-icon" />
              <span>
                <span className="disclosure-title">{t("meter.analysis.heatmap_title")}</span>
                <span className="muted small">{t("meter.analysis.heatmap_sub")}</span>
              </span>
              <Icon name="chevronDown" size={18} className="summary-chevron" />
            </summary>
            <div className="disclosure-body">
              <Heatmap data={heatmap.data} color={color} ratio={ratio} />
            </div>
          </details>
        )}

        {isMonth && listBuckets.length > 0 && (
          <MonthGrid
            year={selYear}
            buckets={buckets}
            unit={unit}
            currency={currency}
            feedIn={feedIn}
            ratio={ratio}
            noCosts={noCosts}
            refMonth={refMonth}
            today={today}
            selected={selMonth}
            onSelect={setMonth}
            color={color}
          />
        )}
        {!isMonth && listBuckets.length > 0 && (
          <section className="stack-sm">
            <h2 className="list-title">{periodTitle(period)}</h2>
            <ul className="plist card">
              {listBuckets.slice(0, shown).map((b) => (
                <BucketRow key={`${b.start}-${b.label}`} b={b} period={period} unit={unit} currency={currency} feedIn={feedIn} ratio={ratio} noCosts={noCosts} refMonth={refMonth} />
              ))}
            </ul>
            {listBuckets.length > shown && (
              <button type="button" className="btn btn-ghost" onClick={() => setShown((s) => s + LIST_PAGE)}>
                {t("meter.show_older", { n: listBuckets.length - shown })}
              </button>
            )}
          </section>
        )}
        {stats.isLoading && <Loading />}
      </div>
    </PersonsContext.Provider>
  );
}
