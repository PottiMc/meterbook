import { useState, type ReactNode } from "react";
import { Link, Navigate } from "react-router-dom";
import { useMeters, useOnboarding, useOnboardingMutation, useOverview } from "../api/hooks";
import type { HeatmapYear, MeterOut, OverviewMeterOut, YearEstimateOut } from "../api/types";
import { Icon, KindBadge } from "../components/Icon";
import { InfoTip } from "../components/InfoTip";
import { ReadingSheet } from "../components/ReadingSheet";
import { RestoreFromFile } from "../components/RestoreFromFile";
import { MiniBars, Sparkline } from "../components/Sparkline";
import { EmptyState, ErrorBox, Skeleton, TrendChip } from "../components/ui";
import { useReviewCount } from "../components/Layout";
import { rich } from "./meter/rich";
import { averageMonth, compareChange, referenceFor, type Change } from "../lib/compare";
import { daysInclusive, fmtAmount, fmtDate, fmtDayMonth, fmtMoney0, fmtPercent, fmtRatio, fmtReading, fmtShortDateTime, fmtWeekdayDate, moneyIcon, todayISO, yearShare } from "../lib/format";
import { describeFormula, isRatioFormula } from "../lib/formula";
import { isFeedIn, kindInfo, meterLook } from "../lib/kinds";
import { useCurrentProperty } from "../lib/property";
import { useMedia, useStoredFlag } from "../lib/useMedia";
import { currentLocale, t, type TKey } from "../i18n";

/* ---------- hero ---------- */

interface Part {
  meter: MeterOut;
  costs: number;
  projected: number;
  /** costs of a whole year: the year estimate for a meter whose readings begin this year */
  yearly: number;
  /** the readings begin this year */
  partial: boolean;
}

interface Totals {
  costs: number;
  projected: number;
  /** sum of the parts' costs for a whole year */
  yearly: number;
  advances: number;
  balance: number;
  hasCosts: boolean;
  /** a meter with costs begins its readings this year: its projection covers only the time since then */
  partial: boolean;
  /**
   * every meter with costs begins its readings this year: nothing is known about the year so far, so
   * "so far" and the year's projection say little (set up on 10.12.: 0 € so far, the rest of December)
   */
  fresh: boolean;
  /** earliest first reading of the meters that begin this year */
  from: string | null;
  /** the meters behind the sums, largest projection first */
  parts: Part[];
  /** meters that would count but have no tariff: not in the sums */
  untariffed: MeterOut[];
}

/** Sums over meters that count on their own: no submeters, no virtual meters, no feed-in. */
function totals(meters: MeterOut[], ov: Map<number, OverviewMeterOut>): Totals {
  const sum: Totals = {
    costs: 0, projected: 0, yearly: 0, advances: 0, balance: 0, hasCosts: false, partial: false, fresh: false, from: null, parts: [], untariffed: [],
  };
  for (const m of meters) {
    const o = ov.get(m.id);
    if (!o || m.retired || m.parent_id !== null || m.formula || !m.costs_enabled || o.is_ratio || isFeedIn(m.kind)) continue;
    const part = partialYear(o);
    // no contract this year: no tariff (a meter with a tariff and no costs yet still counts)
    if (o.has_contract === false) {
      sum.untariffed.push(m);
      continue;
    }
    sum.costs += o.costs;
    sum.projected += o.projected_costs;
    if (o.projected_costs !== 0) sum.hasCosts = true;
    if (part) {
      sum.partial = true;
      if (sum.from === null || part.from < sum.from) sum.from = part.from;
    }
    if (o.projected_costs > 0) {
      const yearly = part && part.est.costs !== null ? part.est.costs : o.projected_costs;
      sum.yearly += yearly;
      sum.parts.push({ meter: m, costs: o.costs, projected: o.projected_costs, yearly, partial: part !== null });
    }
    if (o.advances_total > 0 && o.balance !== null) {
      sum.advances += o.advances_total;
      sum.balance += o.balance;
    }
  }
  sum.fresh = sum.parts.length > 0 && sum.parts.every((p) => p.partial);
  const weight = (p: Part) => (sum.fresh ? p.yearly : p.projected);
  sum.parts.sort((a, b) => weight(b) - weight(a));
  return sum;
}

/**
 * Names the meters left out of the sums for lack of a tariff, with the way to add one. `alone`:
 * no meter has a tariff yet, so there are no sums (and no hero card) – say what a tariff brings.
 */
function NoTariffNote({ meters, alone = false }: { meters: MeterOut[]; alone?: boolean }) {
  if (meters.length === 0) return null;
  const kinds = new Set(meters.map((m) => m.kind));
  const to = kinds.size === 1 ? `/contracts/new?kind=${encodeURIComponent(meters[0]!.kind)}` : "/contracts";
  return (
    <p className="hero-note">
      <Icon name="info" size={14} />
      <span>
        {alone
          ? t("overview.no_tariff_yet")
          : t("overview.hero.no_tariff", { names: new Intl.ListFormat(currentLocale(), { type: "conjunction" }).format(meters.map((m) => m.name)) })}{" "}
        <Link to={to}>{t("overview.hero.add_tariff")}</Link>
      </span>
    </p>
  );
}

function Hero({ sums, year, today, currency }: { sums: Totals; year: number; today: string; currency: string }) {
  if (sums.fresh) return <EstimateHero sums={sums} currency={currency} />;
  const share = yearShare(today);
  const pct = sums.projected > 0 ? Math.min(100, (sums.costs / sums.projected) * 100) : share * 100;
  const total = sums.parts.reduce((a, p) => a + p.projected, 0);
  return (
    <section className="hero" aria-label={t("overview.hero.title", { year })}>
      <div className="hero-top">
        <div className="hero-main">
          <span className="hero-label">
            {t("overview.hero.title", { year })}
            <InfoTip title={t("overview.hero.title", { year })}>
              <p>{t("overview.tip.hero", { year })}</p>
            </InfoTip>
          </span>
          <span className="hero-value">
            ≈ {fmtMoney0(sums.projected, currency)} {!sums.partial && <small>{t("common.per_year")}</small>}
          </span>
          <span className="hero-sub">
            {t(sums.partial ? "overview.hero.recorded_so_far" : "overview.hero.paid_so_far")} <strong>{fmtMoney0(sums.costs, currency)}</strong>
          </span>
        </div>
      </div>
      <div
        className="hero-bar"
        role="progressbar"
        aria-label={t("overview.hero.progress_aria")}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(pct)}
      >
        {total > 0 ? (
          sums.parts.map((p) => (
            <span
              key={p.meter.id}
              className="hero-seg"
              style={{ flexGrow: p.projected / total, ["--kind" as string]: meterLook(p.meter).color }}
              title={`${p.meter.name}: ${fmtMoney0(p.costs, currency)} / ≈ ${fmtMoney0(p.projected, currency)}`}
            >
              <span style={{ width: `${Math.min(100, Math.max(0, (p.costs / p.projected) * 100))}%` }} />
            </span>
          ))
        ) : (
          <span className="hero-seg">
            <span style={{ width: `${pct}%` }} />
          </span>
        )}
      </div>
      <div className="hero-foot">
        {sums.parts.length > 0 && (
          <ul className="hero-legend" aria-label={t("overview.hero.split_aria")}>
            {sums.parts.map((p) => (
              <li key={p.meter.id} style={{ ["--kind" as string]: meterLook(p.meter).color }}>
                <span className="hero-dot" aria-hidden="true" />
                <span className="hero-legend-name">{p.meter.name}</span>
                <span className="hero-legend-value">≈ {fmtMoney0(p.projected, currency)}</span>
              </li>
            ))}
          </ul>
        )}
        <span className="hero-share">{t("overview.hero.year_share", { pct: fmtPercent(Math.round(share * 100), 0) })}</span>
      </div>
      <NoTariffNote meters={sums.untariffed} />
    </section>
  );
}

/**
 * Every meter with costs was set up this year: there is no "so far" and no year to fill, only the
 * estimate for a whole year. The bar shows how it splits between the meters.
 */
function EstimateHero({ sums, currency }: { sums: Totals; currency: string }) {
  const total = sums.parts.reduce((a, p) => a + p.yearly, 0);
  return (
    <section className="hero" aria-label={t("overview.hero.title_estimate")}>
      <div className="hero-top">
        <div className="hero-main">
          <span className="hero-label">
            {t("overview.hero.title_estimate")}
            <InfoTip title={t("overview.hero.title_estimate")}>
              <p>{t("overview.tip.hero_estimate")}</p>
            </InfoTip>
          </span>
          <span className="hero-value">
            ≈ {fmtMoney0(sums.yearly, currency)} <small>{t("common.per_year")}</small>
          </span>
          <span className="hero-sub">{t("overview.hero.estimate_sub")}</span>
        </div>
      </div>
      {total > 0 && (
        <div className="hero-bar" role="img" aria-label={t("overview.hero.split_aria")}>
          {sums.parts.map((p) => (
            <span
              key={p.meter.id}
              className="hero-seg is-full"
              style={{ flexGrow: p.yearly / total, ["--kind" as string]: meterLook(p.meter).color }}
              title={`${p.meter.name}: ≈ ${fmtMoney0(p.yearly, currency)}`}
            />
          ))}
        </div>
      )}
      <div className="hero-foot">
        <ul className="hero-legend" aria-label={t("overview.hero.split_aria")}>
          {sums.parts.map((p) => (
            <li key={p.meter.id} style={{ ["--kind" as string]: meterLook(p.meter).color }}>
              <span className="hero-dot" aria-hidden="true" />
              <span className="hero-legend-name">{p.meter.name}</span>
              <span className="hero-legend-value">≈ {fmtMoney0(p.yearly, currency)}</span>
            </li>
          ))}
        </ul>
      </div>
      <NoTariffNote meters={sums.untariffed} />
    </section>
  );
}

/* ---------- greeting & plain-language summary ---------- */

function greetingKey(hour: number): TKey {
  if (hour >= 5 && hour < 11) return "overview.greeting.morning";
  if (hour >= 11 && hour < 18) return "overview.greeting.day";
  return "overview.greeting.evening";
}

/** Days since the newest reading of meters that are read by hand (no Home Assistant sensor). */
function daysSinceManualReading(meters: MeterOut[], today: string): number | null {
  const manual = meters.filter((m) => !m.retired && !m.formula && !m.ha_entity_id && m.last_reading_at);
  if (manual.length === 0) return null;
  const newest = manual
    .map((m) => m.last_reading_at!.slice(0, 10))
    .sort()
    .at(-1)!;
  return daysInclusive(newest, today) - 1;
}

function Greeting({
  title,
  today,
  sums,
  year,
  currency,
  reviewCount,
  readingDays,
  onRead,
}: {
  title: string;
  today: string;
  sums: Totals | null;
  year: number;
  currency: string;
  reviewCount: number;
  readingDays: number | null;
  onRead: (() => void) | null;
}) {
  let summary: ReactNode = null;
  if (sums?.hasCosts) {
    summary = sums.fresh
      ? rich(t("overview.summary.costs_new", { from: sums.from ? fmtDayMonth(sums.from) : "–", amount: fmtMoney0(sums.yearly, currency) }))
      : sums.advances > 0
        ? rich(t(sums.balance >= 0 ? "overview.summary.refund" : "overview.summary.payment", { amount: fmtMoney0(Math.abs(sums.balance), currency) }))
        : rich(
            t(sums.partial ? "overview.summary.costs_partial" : "overview.summary.costs", {
              costs: fmtMoney0(sums.costs, currency),
              projected: fmtMoney0(sums.projected, currency),
              year,
            }),
          );
  }
  const tone = sums && sums.advances > 0 ? (sums.balance >= 0 ? "good" : "bad") : "neutral";
  const readingDue = readingDays !== null && readingDays >= 45 && onRead !== null;
  return (
    <header className="ov-head">
      <p className="ov-date">
        <span>{fmtWeekdayDate(today)}</span>
        <span aria-hidden="true">·</span>
        <span>{title}</span>
      </p>
      <h1>{t(greetingKey(new Date().getHours()))}</h1>
      {summary && <p className={`ov-summary tone-${tone}`}>{summary}</p>}
      {(reviewCount > 0 || readingDue) && (
        <div className="ov-nudges">
          {reviewCount > 0 && (
            <Link to="/review" className="ov-nudge tone-warn">
              <Icon name="review" size={18} />
              <span className="ov-nudge-text">{t("overview.summary.review", { n: reviewCount })}</span>
              <span className="ov-nudge-action">
                {t("overview.summary.review_action")} <Icon name="chevron" size={16} />
              </span>
            </Link>
          )}
          {readingDue && (
            <button type="button" className="ov-nudge tone-info" onClick={onRead}>
              <Icon name="calendar" size={18} />
              <span className="ov-nudge-text">{t("overview.summary.reading_due", { days: readingDays })}</span>
              <span className="ov-nudge-action">
                {t("overview.fab_read")} <Icon name="chevron" size={16} />
              </span>
            </button>
          )}
        </div>
      )}
    </header>
  );
}

/** What the sparkline strokes mean (drawn in neutral ink: every card has its own colour). */
function SparkLegend({ year }: { year: number }) {
  return (
    <p className="spark-key muted small" aria-label={t("overview.legend.aria")}>
      <span className="key-item">
        <svg width="22" height="8" aria-hidden="true">
          <path d="M1 6 L21 2" className="key-cur" />
        </svg>
        {year}
      </span>
      <span className="key-item">
        <svg width="22" height="8" aria-hidden="true">
          <path d="M1 6 L21 2" className="key-forecast" />
        </svg>
        {t("common.forecast")}
      </span>
      <span className="key-item">
        <svg width="22" height="8" aria-hidden="true">
          <path d="M1 6 L21 2" className="key-prev" />
        </svg>
        {year - 1}
      </span>
    </p>
  );
}

function OverviewSkeleton() {
  return (
    <Skeleton label={t("common.loading")}>
      <span className="sk sk-line" style={{ width: "38%" }} />
      <span className="sk sk-head" />
      <span className="sk sk-line" style={{ width: "62%" }} />
      <span className="sk sk-hero" />
      {[0, 1, 2].map((i) => (
        <span key={i} className="sk-card">
          <span className="sk sk-badge" />
          <div>
            <span className="sk sk-title" />
            <span className="sk sk-line" style={{ width: "70%" }} />
          </div>
        </span>
      ))}
    </Skeleton>
  );
}

/* ---------- meter cards ---------- */

/** Year to date vs. the same days last year, judged against the meter's average month. */
function yearChange(o: OverviewMeterOut, meter: MeterOut): Change | null {
  if (o.is_ratio || isRatioFormula(meter.formula)) return compareChange(o.consumption, o.previous_consumption, null);
  const days = daysInclusive(`${o.year}-01-01`, o.today < `${o.year}-12-31` ? o.today : `${o.year}-12-31`);
  return compareChange(o.consumption, o.previous_consumption, referenceFor(averageMonth(o.months_previous, o.months), days));
}

/** This year's and last year's months from the overview (no extra request per meter). */
function yearsOf(o: OverviewMeterOut): { cur?: HeatmapYear; prev?: HeatmapYear } {
  if (!o.months || o.months.length !== 12) return {};
  const cur: HeatmapYear = {
    year: o.year,
    total: null,
    months: o.months.map((value, i) => ({ month: i + 1, value, state: o.month_states?.[i] ?? (value === null ? "none" : "actual") })),
  };
  const p = o.months_previous;
  const prev: HeatmapYear | undefined =
    p && p.length === 12 && p.some((v) => v !== null)
      ? { year: o.year - 1, total: null, months: p.map((value, i) => ({ month: i + 1, value, state: value === null ? "none" : "actual" })) }
      : undefined;
  return { cur, prev };
}

function MeterSpark({ meter, o, width, height }: { meter: MeterOut; o: OverviewMeterOut; width: number; height: number }) {
  const { cur, prev } = yearsOf(o);
  const color = meterLook(meter).color;
  if (!cur) return <span className="sparkline is-empty" style={{ width, height }} aria-hidden="true" />;
  if (o.is_ratio || isRatioFormula(meter.formula)) return <MiniBars cur={cur} color={color} width={width} height={height} />;
  return (
    <Sparkline
      id={meter.id}
      cur={cur}
      prev={prev}
      year={o.year}
      measured={o.consumption}
      projected={o.projected_consumption}
      splitAt={meter.formula ? null : meter.last_reading_at}
      today={o.today}
      color={color}
      unit={meter.unit}
      width={width}
      height={height}
    />
  );
}

interface Verdict {
  tone: string;
  icon: string;
  text: string;
  /** chip shows the amount first and lets the rest shorten (`text` stays the full sentence) */
  lead?: { amount: string; rest: string };
  /** secondary detail, shown when there is room */
  extra?: string;
  /** explanation behind the (i) */
  tip?: string;
}

/**
 * Readings that begin this year: the year's projection covers only the time since the first reading
 * (set up on 10.12.: just the rest of December). "In a year" then shows the estimate for a whole
 * year, and the projection is named with its span.
 */
function partialYear(o: OverviewMeterOut | undefined): { est: YearEstimateOut; from: string } | null {
  if (!o?.year_estimate || !o.covered_from || o.covered_from <= `${o.year}-01-01`) return null;
  return { est: o.year_estimate, from: o.covered_from };
}

/**
 * The one thing to know about a meter's money this year: do the advance payments cover it?
 * Without advances: feed-in revenue, the share of a parent meter, or the expected yearly costs.
 */
function verdict(meter: MeterOut, o: OverviewMeterOut | undefined, currency: string, parent: MeterOut | undefined): Verdict | null {
  if (!o) return null;
  const ratio = o.is_ratio || isRatioFormula(meter.formula);
  if (ratio) return { tone: "neutral", icon: "layers", text: t("overview.verdict.ratio", { value: `${fmtRatio(o.projected_consumption)}${meter.unit ? ` ${meter.unit}` : ""}` }) };
  const costs = meter.costs_enabled && o.has_contract !== false && (o.costs !== 0 || o.projected_costs !== 0);
  const amount = (v: number) => `${fmtAmount(v)} ${meter.unit}`.trim();
  const part = partialYear(o);
  const yearAmount = part ? part.est.consumption : o.projected_consumption;
  const yearCosts = part && part.est.costs !== null ? part.est.costs : o.projected_costs;
  const rest = (value: string) => (part ? t("overview.verdict.rest_of_year", { amount: value, from: fmtDayMonth(part.from) }) : undefined);
  if (isFeedIn(meter.kind)) {
    if (costs && o.advances_total > 0 && o.balance !== null) {
      // payouts from the grid operator: what the year's settlement brings (+ = still owed to you)
      const owed = o.balance >= 0;
      return {
        tone: owed ? "good" : "bad",
        icon: owed ? "refund" : "payment",
        text: t(owed ? "overview.verdict.feed_in_owed" : "overview.verdict.feed_in_repay", { amount: fmtMoney0(Math.abs(o.balance), currency) }),
        extra: t("overview.verdict.revenue_vs_payouts", {
          revenue: fmtMoney0(o.projected_costs, currency),
          payouts: fmtMoney0(o.advances_total, currency),
          year: o.year,
        }),
        tip: t("overview.tip.verdict_feed_in", { year: o.year }),
      };
    }
    return costs
      ? {
          tone: "good",
          icon: "wallet",
          text: t("overview.verdict.feed_in_revenue", { amount: fmtMoney0(yearCosts, currency) }),
          extra: t("overview.verdict.amount_per_year", { amount: amount(yearAmount) }),
        }
      : {
          tone: "neutral",
          icon: "electricity_feed_in",
          text: t("overview.verdict.approx_per_year", { amount: amount(yearAmount) }),
          extra: rest(amount(o.projected_consumption)),
        };
  }
  if (parent) {
    return {
      tone: "neutral",
      icon: "link",
      text: costs
        ? t("overview.verdict.per_year_part_of", { amount: fmtMoney0(yearCosts, currency), name: parent.name })
        : t("overview.verdict.part_of", { name: parent.name }),
    };
  }
  if (costs && o.advances_total > 0 && o.balance !== null) {
    // absolute numbers instead of a second percentage (the trend chip already is one, vs. last year)
    const diff = t("overview.verdict.costs_vs_advances", {
      costs: fmtMoney0(o.projected_costs, currency),
      advances: fmtMoney0(o.advances_total, currency),
      year: o.year,
    });
    if (o.balance >= 0) {
      return {
        tone: "good",
        icon: "refund",
        text: t("overview.verdict.advance_enough", { amount: fmtMoney0(o.balance, currency) }),
        lead: { amount: `≈ ${fmtMoney0(o.balance, currency)}`, rest: t("overview.verdict.advance_enough_rest") },
        extra: diff,
        tip: t("overview.tip.verdict", { year: o.year }),
      };
    }
    const rec = o.recommended_advance;
    const wwRec = o.recommended_waste_water_advance ?? null;
    const wwCurrent = o.waste_water_advance_amount ?? null;
    // water with a separate waste water advance: recommend both amounts
    const parts = [
      rec !== null && o.advance_amount !== null
        ? t(wwRec !== null ? "overview.verdict.water_advance_instead" : "overview.verdict.advance_instead", {
            recommended: fmtMoney0(rec, currency),
            current: fmtMoney0(o.advance_amount, currency),
          })
        : null,
      wwRec !== null && wwCurrent !== null && Math.abs(wwRec - wwCurrent) > 1
        ? t("overview.verdict.waste_water_advance_instead", { recommended: fmtMoney0(wwRec, currency), current: fmtMoney0(wwCurrent, currency) })
        : null,
    ].filter((x): x is string => x !== null);
    return {
      tone: "bad",
      icon: "payment",
      text: t("overview.verdict.additional_payment", { amount: fmtMoney0(-o.balance, currency) }),
      extra: parts.length ? parts.join(" · ") : diff,
      tip: t("overview.tip.verdict", { year: o.year }),
    };
  }
  if (costs) {
    const restCosts = rest(fmtMoney0(o.projected_costs, currency));
    return {
      tone: "neutral",
      icon: moneyIcon(currency),
      text: t("overview.verdict.approx_per_year", { amount: fmtMoney0(yearCosts, currency) }),
      extra: [restCosts, t("overview.verdict.no_advance")].filter(Boolean).join(" · "),
    };
  }
  return { tone: "neutral", icon: "forecast", text: t("overview.verdict.approx_per_year", { amount: amount(yearAmount) }), extra: rest(amount(o.projected_consumption)) };
}

function VerdictLine({ v, trend }: { v: Verdict | null; trend?: ReactNode }) {
  if (!v) return null;
  return (
    <span className="mcard-verdict">
      <span className={`verdict-chip tone-${v.tone}`} title={v.text}>
        <Icon name={v.icon} size={14} />
        {v.lead ? (
          <>
            <strong className="verdict-amount">{v.lead.amount}</strong>
            <span>{v.lead.rest}</span>
          </>
        ) : (
          <span>{v.text}</span>
        )}
      </span>
      {v.tip && (
        <InfoTip title={v.text}>
          <p>{v.tip}</p>
        </InfoTip>
      )}
      {trend}
      {v.extra && <span className="verdict-extra">{v.extra}</span>}
    </span>
  );
}

/** Right column: the current meter reading, large, with its time underneath. */
function ReadingValue({ meter, o, today }: { meter: MeterOut; o: OverviewMeterOut | undefined; today: string }) {
  if (meter.formula) {
    if (!o) return null;
    const ratio = o.is_ratio || isRatioFormula(meter.formula);
    return (
      <span className="mcard-reading">
        <span className="mcard-reading-value">
          {ratio ? fmtRatio(o.consumption) : fmtAmount(o.consumption)} <small>{meter.unit}</small>
        </span>
        <span className="mcard-reading-time">{ratio ? t("overview.reading.average", { year: o.year }) : t("overview.reading.so_far", { year: o.year })}</span>
      </span>
    );
  }
  if (meter.last_value === null) {
    return (
      <span className="mcard-reading">
        <span className="mcard-reading-time">{t("overview.no_reading_yet")}</span>
      </span>
    );
  }
  return (
    <span className="mcard-reading">
      <span className="mcard-reading-value">
        {fmtReading(meter.last_value, meter.decimals)} <small>{meter.unit}</small>
      </span>
      <span className="mcard-reading-time">{fmtShortDateTime(meter.last_reading_at, today)}</span>
    </span>
  );
}

function SubRow({ meter, parent, o, currency, today }: { meter: MeterOut; parent: MeterOut; o: OverviewMeterOut | undefined; currency: string; today: string }) {
  const [open, setOpen] = useStoredFlag(`meterbook.sub.${meter.id}`);
  const look = meterLook(meter);
  const wide = useMedia("(min-width: 600px)");
  const forecast = o && Math.abs(o.projected_consumption - o.consumption) > 0.0001;
  const sub = partialYear(o);
  const v = verdict(meter, o, currency, parent);
  return (
    <div className={`sub ${open ? "is-open" : ""}`}>
      <button type="button" className="sub-head" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name="chevron" size={16} className="sub-chevron" />
        <KindBadge kind={meter.kind} color={look.color} icon={look.icon} size={32} />
        <span className="sub-text">
          <span className="sub-name">{meter.name}</span>
          <span className="muted small sub-verdict">{v?.text ?? t("overview.verdict.part_of", { name: parent.name })}</span>
        </span>
        <ReadingValue meter={meter} o={o} today={today} />
      </button>
      <div className="collapse" {...({ inert: open ? undefined : "" } as object)}>
        <div className="collapse-inner">
          <div className="sub-body">
            {o && <MeterSpark meter={meter} o={o} width={wide ? 200 : 120} height={44} />}
            <div className="sub-facts">
              <span>
                {o ? t("overview.sub.so_far", { amount: `${fmtAmount(o.consumption)} ${meter.unit}`.trim(), year: o.year }) : "–"}
              </span>
              {forecast && (
                <span className="muted small">
                  {t("overview.sub.forecast", {
                    amount: `${fmtAmount(sub ? sub.est.consumption : o.projected_consumption)} ${meter.unit}`.trim(),
                    hasCosts: meter.costs_enabled && o.projected_costs ? "yes" : "no",
                    costs: fmtMoney0(sub && sub.est.costs !== null ? sub.est.costs : o.projected_costs, currency),
                  })}
                </span>
              )}
              {o && <TrendChip change={yearChange(o, meter)} unit={meter.unit} inverse={isFeedIn(meter.kind)} />}
            </div>
            <Link to={`/meters/${meter.id}`} className="btn btn-ghost btn-sm sub-link">
              {t("overview.analysis")} <Icon name="chevron" size={16} />
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}

function MeterCard({
  meter,
  o,
  subs,
  ov,
  currency,
  nameOf,
  pending,
  today,
}: {
  meter: MeterOut;
  o: OverviewMeterOut | undefined;
  subs: MeterOut[];
  ov: Map<number, OverviewMeterOut>;
  currency: string;
  nameOf: (id: number) => string | undefined;
  pending: boolean;
  today: string;
}) {
  const look = meterLook(meter);
  const wide = useMedia("(min-width: 600px)");
  const v = verdict(meter, o, currency, undefined);
  const trend =
    o && o.change_pct !== null ? (
      <TrendChip change={yearChange(o, meter)} unit={meter.unit} inverse={isFeedIn(meter.kind)} suffix={t("overview.trend_suffix")} />
    ) : undefined;
  return (
    <article className="mcard" style={{ ["--kind" as string]: look.color }}>
      <Link to={`/meters/${meter.id}`} className="mcard-main">
        <span className="mcard-badge">
          <KindBadge kind={meter.kind} color={look.color} icon={look.icon} size={wide ? 46 : 38} />
        </span>
        <span className="mcard-name">{meter.name}</span>
        <span className="mcard-spark">{o && <MeterSpark meter={meter} o={o} width={wide ? 132 : 44} height={wide ? 40 : 30} />}</span>
        <ReadingValue meter={meter} o={o} today={today} />
        <span className="mcard-sub">
          {v ? (
            <VerdictLine v={v} trend={trend} />
          ) : pending || meter.formula ? (
            <span className="muted small">{pending ? "…" : `= ${describeFormula(meter.formula!, nameOf)}`}</span>
          ) : null}
          {/* without a reading the right column says so already; with readings but without overview
              figures (e.g. the request failed) "no reading yet" would be wrong here */}
        </span>
      </Link>
      {subs.map((s) => (
        <SubRow key={s.id} meter={s} parent={meter} o={ov.get(s.id)} currency={currency} today={today} />
      ))}
    </article>
  );
}

function RetiredRow({ meter }: { meter: MeterOut }) {
  const info = kindInfo(meter.kind);
  const look = meterLook(meter);
  return (
    <Link to={`/meters/${meter.id}`} className="nav-row">
      <KindBadge kind={meter.kind} color={look.color} icon={look.icon} size={36} />
      <span className="nav-row-text">
        <span>{meter.name}</span>
        <span className="muted small">
          {meter.last_value !== null ? `${fmtReading(meter.last_value, meter.decimals)} ${meter.unit} · ${fmtDate(meter.last_reading_at)}` : info.label}
        </span>
      </span>
      <Icon name="chevron" size={18} className="nav-row-chevron" />
    </Link>
  );
}

/** Real meters first, then virtual ones, feed-in last. */
const rank = (m: MeterOut) => (isFeedIn(m.kind) ? 2 : m.formula ? 1 : 0);

export function Overview() {
  const { current, isLoading: propsLoading, error: propsError } = useCurrentProperty();
  const { data: meters, isLoading, error } = useMeters(current?.id);
  const { data: overview, error: overviewError, isLoading: overviewLoading } = useOverview(current?.id);
  const onboarding = useOnboarding();
  const hideReminder = useOnboardingMutation();
  const reviewCount = useReviewCount();
  const [sheet, setSheet] = useState(false);

  if (propsLoading || (!current && onboarding.isLoading)) return <OverviewSkeleton />;
  if (propsError) return <ErrorBox error={propsError} />;
  if (!current) {
    // first start: straight into the setup assistant
    if (onboarding.data?.auto_start) return <Navigate to="/setup" replace />;
    return (
      <EmptyState icon="home" art="home" title={t("overview.welcome.title")}>
        <p>{t("overview.welcome.text")}</p>
        <div className="empty-actions">
          <Link to="/setup" className="btn btn-primary">
            <Icon name="sparkles" size={18} /> {t("overview.welcome.start_setup")}
          </Link>
          <Link to="/import" className="btn btn-ghost">
            <Icon name="upload" size={18} /> {t("overview.welcome.import")}
          </Link>
          <RestoreFromFile replaces={false} />
        </div>
      </EmptyState>
    );
  }

  const byId = new Map((meters ?? []).map((m) => [m.id, m]));
  const nameOf = (id: number) => byId.get(id)?.name;
  const ov = new Map((overview ?? []).map((o) => [o.meter_id, o]));
  const active = meters?.filter((m) => !m.retired) ?? [];
  const retired = meters?.filter((m) => m.retired) ?? [];
  const parentOf = (m: MeterOut) => {
    const p = m.parent_id !== null ? byId.get(m.parent_id) : undefined;
    return p && !p.retired && p.id !== m.id ? p : undefined;
  };
  const roots = active.filter((m) => !parentOf(m)).sort((a, b) => rank(a) - rank(b));
  const children = (id: number) => active.filter((m) => parentOf(m)?.id === id);
  const year = overview?.[0]?.year ?? new Date().getFullYear();
  const today = overview?.[0]?.today;
  const sums = totals(meters ?? [], ov);
  const readable = active.filter((m) => !m.formula);

  return (
    <div className="page overview">
      <Greeting
        title={current.title}
        today={today ?? todayISO()}
        sums={overview && today ? sums : null}
        year={year}
        currency={current.currency}
        reviewCount={reviewCount}
        readingDays={meters ? daysSinceManualReading(meters, today ?? todayISO()) : null}
        onRead={readable.length > 0 ? () => setSheet(true) : null}
      />
      {onboarding.data?.state === "started" && !onboarding.data.reminder_hidden && (
        <div className="alert alert-info setup-resume">
          <Icon name="sparkles" size={18} />
          <span>{t("overview.setup_unfinished")}</span>
          <Link to="/setup" className="btn btn-ghost btn-sm">
            {t("overview.setup_continue")} <Icon name="arrowRight" size={16} />
          </Link>
          <button
            type="button"
            className="btn btn-ghost btn-sm setup-resume-hide"
            onClick={() => hideReminder.mutate({ state: "started", step: onboarding.data?.step ?? null, reminder_hidden: true })}
            disabled={hideReminder.isPending}
            aria-label={t("overview.setup_hide")}
            title={t("overview.setup_hide_hint")}
          >
            <Icon name="close" size={16} />
          </button>
        </div>
      )}
      {isLoading && <OverviewSkeleton />}
      <ErrorBox error={error ?? overviewError} />
      {overview && today && sums.hasCosts && <Hero sums={sums} year={year} today={today} currency={current.currency} />}
      {/* no tariff at all (e.g. right after the setup): without the hero the note above would never show */}
      {overview && today && !sums.hasCosts && sums.untariffed.length > 0 && (
        <div className="card pad">
          <NoTariffNote meters={sums.untariffed} alone />
        </div>
      )}
      {/* keep the hero's place while the year's numbers load, so the cards below don't jump */}
      {overviewLoading && active.some((m) => m.parent_id === null && !m.formula && m.costs_enabled && !isFeedIn(m.kind) && m.reading_count > 0) && (
        <Skeleton label={t("common.loading")}>
          <span className="sk sk-hero" />
        </Skeleton>
      )}
      {meters && meters.length === 0 && (
        <EmptyState icon="gauge" art="meters" title={t("overview.no_meters.title")}>
          <p>{t("overview.no_meters.text")}</p>
          <div className="empty-actions">
            <Link to="/property#meters" className="btn btn-primary">
              <Icon name="plus" size={18} /> {t("overview.no_meters.create")}
            </Link>
            <Link to="/import" className="btn btn-ghost">
              <Icon name="upload" size={18} /> {t("overview.no_meters.import")}
            </Link>
          </div>
        </EmptyState>
      )}
      {roots.length > 0 && (
        <section className="mcards" aria-label={t("common.meters")}>
          {roots.map((m) => (
            <MeterCard key={m.id} meter={m} o={ov.get(m.id)} subs={children(m.id)} ov={ov} currency={current.currency} nameOf={nameOf} pending={overviewLoading} today={today ?? todayISO()} />
          ))}
        </section>
      )}
      {roots.length > 0 && <SparkLegend year={year} />}
      {retired.length > 0 && (
        <details className="disclosure">
          <summary>
            <Icon name="chevron" size={16} className="summary-chevron" />
            {t("overview.retired", { n: retired.length })}
          </summary>
          <div className="nav-list card">
            {retired.map((m) => (
              <RetiredRow key={m.id} meter={m} />
            ))}
          </div>
          {active.some((m) => m.predecessor_id) && (
            <p className="muted small disclosure-note">{t("overview.retired_note")}</p>
          )}
        </details>
      )}
      {readable.length > 0 && (
        <button type="button" className="fab" onClick={() => setSheet(true)}>
          <Icon name="plus" size={22} />
          <span>{t("overview.fab_read")}</span>
        </button>
      )}
      <ReadingSheet open={sheet} onClose={() => setSheet(false)} meters={readable} />
    </div>
  );
}
