/**
 * Explanations behind the (i) of the analysis: what a value is and how it is worked out, with the
 * bucket's own numbers where the calculation is simple enough to show.
 */
import type { AdvancePayment, BucketOut } from "../../api/types";
import { InfoTip, TipRow } from "../../components/InfoTip";
import { t } from "../../i18n";
import { addDays, currencySymbol, daysInclusive, fmtAmount, fmtDate, fmtDayMonth, fmtMoney, fmtNumber, fmtUnitPrice } from "../../lib/format";

/** Average days per month (a twelfth of 365.25 days), as the backend counts months. */
const DAYS_PER_MONTH = 365.25 / 12;

/** First day the bucket's costs and advances count for (the first reading inside it, else its start). */
const coveredStart = (b: BucketOut) => (b.covered_from && b.covered_from > b.start ? b.covered_from : b.start);

/** Months of the covered days, whole for whole calendar months and years (like the backend). */
function coveredMonths(b: BucketOut): { days: number; months: number } {
  const days = daysInclusive(coveredStart(b), b.end);
  let months = days / DAYS_PER_MONTH;
  if (Math.abs(months - Math.round(months)) < 0.1) months = Math.round(months);
  return { days, months: Math.max(months, 1 / DAYS_PER_MONTH) };
}

const withUnit = (v: number, unit: string) => `${fmtAmount(v)} ${unit}`.trim();

/** The part of the forecast before the first reading (estimated) and after the last one. */
function estimateParts(b: BucketOut) {
  const before = b.estimated_from && b.estimated_to ? { from: b.estimated_from, to: b.estimated_to, first: addDays(b.estimated_to, 1) } : null;
  const consumptionBefore = before ? (b.estimated_consumption ?? 0) : 0;
  const costsBefore = before ? (b.estimated_costs ?? 0) : 0;
  return {
    before,
    consumptionBefore,
    costsBefore,
    consumptionAfter: b.forecast_consumption - consumptionBefore,
    costsAfter: b.forecast_costs.total - costsBefore,
  };
}

const isWhole = (p: AdvancePayment) => p.days === null || p.days >= p.interval_days;

/** Runs of whole payments of the same amount, stream and state as one group (12 × 30 €); shares stay single. */
function groupPayments(payments: AdvancePayment[]): AdvancePayment[][] {
  const groups: AdvancePayment[][] = [];
  for (const p of [...payments].sort((a, b) => (a.stream === b.stream ? a.due.localeCompare(b.due) : a.stream === "water" ? -1 : 1))) {
    const last = groups[groups.length - 1];
    const prev = last?.[last.length - 1];
    if (last && prev && isWhole(p) && isWhole(prev) && p.stream === prev.stream && p.paid === prev.paid && Math.abs(p.amount - prev.amount) < 0.005)
      last.push(p);
    else groups.push([p]);
  }
  return groups;
}

/* ---------- money tiles ---------- */

export function AdvancesTip({ b, currency, feedIn = false }: { b: BucketOut; currency: string; feedIn?: boolean }) {
  const payments = b.advance_payments ?? [];
  const from = coveredStart(b);
  // a payment that counts only in part, as the example for the explanation
  const part = b.advances_prorated ? payments.find((p) => !isWhole(p)) : undefined;
  // a payment from another year than the period (e.g. December before) gets its year
  const day = payments.some((p) => p.due.slice(0, 4) !== b.start.slice(0, 4)) ? fmtDate : fmtDayMonth;
  return (
    <InfoTip title={feedIn ? t("meter.analysis.tiles.payouts") : t("meter.analysis.tiles.advances")}>
      <p>
        {feedIn
          ? t("meter.analysis.tip.payouts.intro", { prorated: b.advances_prorated ? "yes" : "no" })
          : b.advances_prorated
            ? t("meter.analysis.tip.advances.prorated")
            : t("meter.analysis.tip.advances.contract")}
      </p>
      {from > b.start && (
        <p>{t(feedIn ? "meter.analysis.tip.payouts.first_reading" : "meter.analysis.tip.advances.first_reading", { date: fmtDate(from) })}</p>
      )}
      {part && (
        <p>{t("meter.analysis.tip.advances.partial", { date: fmtDate(part.due), interval: part.interval_days, days: part.days ?? 0 })}</p>
      )}
      {payments.length > 0 && (
        <div className="infotip-calc">
          {groupPayments(payments).map((g) => {
            const p = g[0]!;
            const amount = fmtMoney(p.amount, currency);
            const date = day(p.due);
            let row =
              g.length > 1
                ? t("meter.analysis.tip.advances.group", { n: g.length, amount, from: day(p.due), to: day(g[g.length - 1]!.due) })
                : p.days === null || p.days >= p.interval_days
                  ? t("meter.analysis.tip.advances.full", { date, amount })
                  : t("meter.analysis.tip.advances.share", { date, amount, days: p.days, interval: p.interval_days });
            if (p.stream === "waste_water") row = t("meter.analysis.tip.advances.waste", { row });
            if (!p.paid) row = t("meter.analysis.tip.advances.open", { row });
            const counted = g.reduce((a, x) => a + x.counted, 0);
            return <TipRow key={`${p.stream}-${p.due}`} label={row} value={fmtMoney(counted, currency)} muted={!p.paid} />;
          })}
          <TipRow label={t("meter.analysis.tip.advances.total")} value={fmtMoney(b.advances_total, currency)} strong />
          <TipRow label={t(feedIn ? "meter.analysis.tip.payouts.paid" : "meter.analysis.tip.advances.paid")} value={fmtMoney(b.advances_paid, currency)} muted />
        </div>
      )}
    </InfoTip>
  );
}

export function BalanceTip({ b, currency, finished, feedIn = false }: { b: BucketOut; currency: string; finished: boolean; feedIn?: boolean }) {
  if (feedIn) return <PayoutBalanceTip b={b} currency={currency} finished={finished} />;
  const balance = b.balance ?? 0;
  const refund = balance >= 0;
  const rec = b.recommended_advance;
  const split = b.recommended_waste_water_advance !== null && b.waste_water_advance_amount !== null;
  const { days, months } = coveredMonths(b);
  const parts = estimateParts(b);
  const after = parts.consumptionAfter > 1e-9 || parts.costsAfter > 0.005;
  return (
    <InfoTip title={refund ? t("meter.analysis.refund") : t("meter.analysis.additional_payment")}>
      <p>{t("meter.analysis.tip.balance.intro")}</p>
      {finished && <p>{t("meter.analysis.tip.balance.finished")}</p>}
      <div className="infotip-calc">
        <TipRow label={t("meter.analysis.tip.balance.advances")} value={fmtMoney(b.advances_total, currency)} />
        <TipRow label={t("meter.analysis.tip.balance.costs")} value={fmtMoney(b.projected_costs, currency)} />
        <TipRow label={t("meter.analysis.tip.balance.result", { refund: refund ? "yes" : "no" })} value={fmtMoney(Math.abs(balance), currency)} strong />
      </div>
      {parts.before && b.data_end && after && (
        <p>{t("meter.analysis.tip.balance.estimated_both", { first: fmtDate(parts.before.first), last: fmtDate(b.data_end) })}</p>
      )}
      {parts.before && !(b.data_end && after) && <p>{t("meter.analysis.tip.balance.estimated_before", { first: fmtDate(parts.before.first) })}</p>}
      {!parts.before && after && b.data_end && <p>{t("meter.analysis.tip.balance.forecast", { date: fmtDate(b.data_end) })}</p>}
      {!finished && rec !== null && b.advance_amount !== null && (
        <>
          <p className="infotip-title">{t("meter.analysis.tip.rec.title")}</p>
          {!split && (
            <>
              <p>{t("meter.analysis.tip.rec.intro")}</p>
              <div className="infotip-calc">
                <TipRow label={t("meter.analysis.tip.rec.costs")} value={fmtMoney(b.projected_costs, currency)} />
                <TipRow label={t("meter.analysis.tip.rec.days", { days, months: fmtNumber(months, 2) })} value="" muted />
                <TipRow label={t("meter.analysis.tip.rec.per_month")} value={fmtMoney(b.projected_costs / months, currency)} />
                <TipRow label={t("meter.analysis.tip.rec.per_payment")} value={fmtMoney(rec, currency)} strong />
              </div>
            </>
          )}
          <p>{t("meter.analysis.tip.rec.instalments")}</p>
        </>
      )}
      {!finished && rec === null && b.advances_prorated && <p>{t("meter.analysis.tip.rec.none")}</p>}
    </InfoTip>
  );
}

/** Feed-in: the remuneration earned against the payouts received, and the payout that would fit. */
function PayoutBalanceTip({ b, currency, finished }: { b: BucketOut; currency: string; finished: boolean }) {
  const balance = b.balance ?? 0;
  const owed = balance >= 0;
  const rec = b.recommended_advance;
  const { days, months } = coveredMonths(b);
  const parts = estimateParts(b);
  const after = parts.consumptionAfter > 1e-9 || parts.costsAfter > 0.005;
  return (
    <InfoTip title={owed ? t("meter.analysis.feed_in_owed") : t("meter.analysis.feed_in_repay")}>
      <p>{t("meter.analysis.tip.payout_balance.intro")}</p>
      {finished && <p>{t("meter.analysis.tip.payout_balance.finished")}</p>}
      <div className="infotip-calc">
        <TipRow label={t("meter.analysis.tip.payout_balance.revenue")} value={fmtMoney(b.projected_costs, currency)} />
        <TipRow label={t("meter.analysis.tip.payout_balance.payouts")} value={fmtMoney(b.advances_total, currency)} />
        <TipRow label={t("meter.analysis.tip.payout_balance.result", { owed: owed ? "yes" : "no" })} value={fmtMoney(Math.abs(balance), currency)} strong />
      </div>
      {parts.before && b.data_end && after && (
        <p>{t("meter.analysis.tip.payout_balance.estimated_both", { first: fmtDate(parts.before.first), last: fmtDate(b.data_end) })}</p>
      )}
      {parts.before && !(b.data_end && after) && (
        <p>{t("meter.analysis.tip.payout_balance.estimated_before", { first: fmtDate(parts.before.first) })}</p>
      )}
      {!parts.before && after && b.data_end && <p>{t("meter.analysis.tip.payout_balance.forecast", { date: fmtDate(b.data_end) })}</p>}
      {!finished && rec !== null && b.advance_amount !== null && (
        <>
          <p className="infotip-title">{t("meter.analysis.tip.payout_rec.title")}</p>
          <p>{t("meter.analysis.tip.payout_rec.intro")}</p>
          <div className="infotip-calc">
            <TipRow label={t("meter.analysis.tip.payout_balance.revenue")} value={fmtMoney(b.projected_costs, currency)} />
            <TipRow label={t("meter.analysis.tip.rec.days", { days, months: fmtNumber(months, 2) })} value="" muted />
            <TipRow label={t("meter.analysis.tip.payout_rec.per_month")} value={fmtMoney(b.projected_costs / months, currency)} />
            <TipRow label={t("meter.analysis.tip.payout_rec.per_payment")} value={fmtMoney(rec, currency)} strong />
          </div>
          <p>{t("meter.analysis.tip.payout_rec.instalments")}</p>
        </>
      )}
      {!finished && rec === null && b.advance_amount !== null && <p>{t("meter.analysis.tip.payout_rec.none")}</p>}
    </InfoTip>
  );
}

/** "Costs so far" / "Payment so far" tile (no advances). */
export function SoFarTip({ b, feedIn }: { b: BucketOut; feedIn: boolean }) {
  const params = { from: fmtDate(b.data_start ?? coveredStart(b)), to: fmtDate(b.data_end ?? b.end) };
  return (
    <InfoTip title={feedIn ? t("meter.analysis.tiles.revenue_so_far") : t("meter.analysis.tiles.costs_so_far")}>
      <p>{feedIn ? t("meter.analysis.tip.revenue_so_far", params) : t("meter.analysis.tip.costs_so_far", params)}</p>
    </InfoTip>
  );
}

/** "Projection" tile: measured costs plus the forecast. */
export function ProjectionTip({ b, currency }: { b: BucketOut; currency: string }) {
  const parts = estimateParts(b);
  return (
    <InfoTip title={t("meter.analysis.projection")}>
      <p>{t("meter.analysis.tip.projection")}</p>
      <div className="infotip-calc">
        <TipRow label={t("meter.analysis.tip.measured")} value={fmtMoney(b.costs.total, currency)} />
        {parts.before && <TipRow label={t("meter.analysis.tip.estimated_before")} value={fmtMoney(parts.costsBefore, currency)} />}
        {(!parts.before || Math.abs(parts.costsAfter) >= 0.005) && (
          <TipRow label={t("meter.analysis.tip.forecast")} value={fmtMoney(parts.costsAfter, currency)} />
        )}
        <TipRow label={t("meter.analysis.tip.total")} value={fmtMoney(b.projected_costs, currency)} strong />
      </div>
    </InfoTip>
  );
}

/* ---------- cost breakdown ---------- */

export function ConsumptionTip({ b, unit, title }: { b: BucketOut; unit: string; title: string }) {
  const parts = estimateParts(b);
  const after = parts.consumptionAfter > 1e-9;
  return (
    <InfoTip title={title}>
      {b.data_start && b.data_end && b.data_start < b.data_end && (
        <p>{t("meter.analysis.tip.consumption", { from: fmtDate(b.data_start), to: fmtDate(b.data_end) })}</p>
      )}
      {parts.before && (
        <p>
          {t("meter.analysis.tip.consumption_before", {
            from: fmtDate(parts.before.from),
            to: fmtDate(parts.before.to),
            basis: b.estimate_basis ?? "readings",
          })}
        </p>
      )}
      {after && <p>{t("meter.analysis.tip.consumption_forecast", { to: fmtDate(b.end) })}</p>}
      {(parts.before || after) && (
        <>
          <div className="infotip-calc">
            <TipRow label={t("meter.analysis.tip.measured")} value={withUnit(b.consumption, unit)} />
            {parts.before && <TipRow label={t("meter.analysis.tip.estimated_before")} value={withUnit(parts.consumptionBefore, unit)} />}
            {after && <TipRow label={t("meter.analysis.tip.forecast")} value={withUnit(parts.consumptionAfter, unit)} />}
            <TipRow label={t("meter.analysis.tip.total")} value={withUnit(b.projected_consumption, unit)} strong />
          </div>
        </>
      )}
    </InfoTip>
  );
}

export type CostKind = "energy" | "feed_in" | "base" | "meter" | "waste_water" | "bonus";

export function CostLineTip({
  kind,
  label,
  b,
  unit,
  currency,
  value,
  feedIn,
}: {
  kind: CostKind;
  label: string;
  b: BucketOut;
  unit: string;
  currency: string;
  value: number;
  /** feed-in: fees are deducted from the remuneration, bonuses added */
  feedIn: boolean;
}) {
  const consumption = b.projected_consumption;
  const avgPrice = (kind === "energy" || kind === "feed_in") && consumption > 0 && unit ? value / consumption : null;
  const days = daysInclusive(coveredStart(b), b.end);
  const text =
    kind === "energy"
      ? t("meter.analysis.tip.energy")
      : kind === "feed_in"
        ? t("meter.analysis.tip.feed_in")
        : kind === "base"
          ? t(feedIn ? "meter.analysis.tip.base_feed_in" : "meter.analysis.tip.base", { days })
          : kind === "meter"
            ? t(feedIn ? "meter.analysis.tip.meter_feed_in" : "meter.analysis.tip.meter")
            : kind === "waste_water"
              ? t("meter.analysis.tip.waste_water")
              : t(feedIn ? "meter.analysis.tip.bonus_feed_in" : "meter.analysis.tip.bonus");
  return (
    <InfoTip title={label}>
      <p>{text}</p>
      {kind === "energy" && b.price_cap && <p>{t("meter.analysis.tip.energy_cap")}</p>}
      {avgPrice !== null && (
        <div className="infotip-calc">
          <TipRow
            label={withUnit(consumption, unit)}
            value={t("meter.analysis.tip.energy_avg", { price: `${fmtUnitPrice(avgPrice * 100)} ${currencySymbol(currency)}`, unit })}
          />
          <TipRow label={label} value={fmtMoney(value, currency)} strong />
        </div>
      )}
    </InfoTip>
  );
}

export function SumTip({ title, spread }: { title: string; spread: boolean }) {
  return (
    <InfoTip title={title}>
      <p>{t("meter.analysis.tip.sum")}</p>
      {spread && <p>{t("meter.analysis.tip.range")}</p>}
    </InfoTip>
  );
}

/** Averages per day, week and month of the period. */
export function AveragesTip({ consumption, days, from, to, unit }: { consumption: number; days: number; from: string; to: string; unit: string }) {
  const amount = withUnit(consumption, unit);
  return (
    <InfoTip title={t("meter.analysis.avg.day")}>
      <p>{t("meter.analysis.tip.avg.basis", { amount, days, from: fmtDate(from), to: fmtDate(to) })}</p>
      <div className="infotip-calc">
        <TipRow label={t("meter.analysis.tip.avg.day", { amount, days })} value={withUnit(consumption / days, unit)} />
        <TipRow label={t("meter.analysis.tip.avg.week")} value={withUnit((consumption / days) * 7, unit)} />
        <TipRow label={t("meter.analysis.tip.avg.month")} value={withUnit((consumption / days) * DAYS_PER_MONTH, unit)} />
      </div>
      <p>{t("meter.analysis.tip.avg.month_note")}</p>
    </InfoTip>
  );
}

export function PerPersonTip({ persons }: { persons: number }) {
  return (
    <InfoTip title={t("meter.analysis.pp.title")}>
      <p>{t("meter.analysis.tip.pp", { n: persons })}</p>
    </InfoTip>
  );
}

/* ---------- line under the chart ---------- */

export function DetailValueTip({ title }: { title: string }) {
  return (
    <InfoTip title={title}>
      <p>{t("meter.analysis.tip.detail.value")}</p>
    </InfoTip>
  );
}

export function CompareTip() {
  return (
    <InfoTip title={t("common.trend.title")}>
      <p>{t("meter.analysis.tip.detail.compare")}</p>
    </InfoTip>
  );
}

export function WeatherTip() {
  return (
    <InfoTip title={t("meter.analysis.temperature")}>
      <p>{t("meter.analysis.tip.detail.weather")}</p>
    </InfoTip>
  );
}
