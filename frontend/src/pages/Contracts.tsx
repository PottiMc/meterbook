import { Link } from "react-router-dom";
import { useContracts } from "../api/hooks";
import { METER_KINDS, type ContractOut } from "../api/types";
import { Icon, KindBadge } from "../components/Icon";
import { EmptyState, ErrorBox, Loading } from "../components/ui";
import { advanceOn, basePriceGrossYearly, currentContractId, notablePriceChange, unitPriceGross, unitPriceNtGross, wasteWaterAdvanceOn } from "../lib/contracts";
import { addDays, daysInclusive, fmtDate, fmtMoney0, fmtNumber, minorUnit, todayISO } from "../lib/format";
import { advanceInterval, kindInfo } from "../lib/kinds";
import { useCurrentProperty } from "../lib/property";
import { t } from "../i18n";

function period(c: ContractOut): string {
  if (!c.start && !c.end) return t("contracts.no_term");
  return `${c.start ? fmtDate(c.start) : "…"} – ${c.end ? fmtDate(c.end) : t("contracts.open_ended")}`;
}

const priceUnit = (kind: string, currency: string) => {
  const u = kindInfo(kind).priceUnit;
  return u ? `${minorUnit(currency)}/${u}` : minorUnit(currency);
};

/** Term progress and the cancellation deadline of a contract. */
function term(c: ContractOut, today: string) {
  const progress = c.start && c.end && c.end > c.start ? Math.min(1, Math.max(0, (daysInclusive(c.start, today) - 1) / (daysInclusive(c.start, c.end) - 1))) : null;
  const ended = !!c.end && c.end < today;
  const daysLeft = c.end && !ended ? daysInclusive(today, c.end) - 1 : null;
  let deadline: { date: string; days: number; soon: boolean; passed: boolean } | null = null;
  if (c.end && c.cancellation_weeks) {
    const date = addDays(c.end, -7 * c.cancellation_weeks);
    const days = daysInclusive(today, date) - 1;
    deadline = { date, days, passed: days < 0, soon: days >= 0 && days <= (c.reminder_days ?? 30) };
  }
  return { progress, ended, daysLeft, deadline };
}

function CurrentCard({ c, currency }: { c: ContractOut; currency: string }) {
  const today = todayISO();
  const info = kindInfo(c.kind);
  const nt = unitPriceNtGross(c);
  const change = notablePriceChange(c);
  const tm = term(c, today);
  return (
    <Link to={`/contracts/${c.id}`} className="ccard" style={{ ["--kind" as string]: info.color }}>
      <div className="ccard-head">
        <span className="ccard-title">
          <span className="ccard-name">{c.name || t("common.unnamed")}</span>
          <span className="muted small">{c.number ? t("contracts.contract_number", { number: c.number }) : t("contracts.current_contract")}</span>
        </span>
        <span className="badge badge-accent">{t("contracts.badge_current")}</span>
      </div>
      <div className="ccard-prices">
        <div>
          <span className="ccard-big">{fmtNumber(unitPriceGross(c), 2)}</span> <span className="muted small">{priceUnit(c.kind, currency)}</span>
          {nt !== null && <span className="muted small block">{t("contracts.nt_price", { price: fmtNumber(nt, 2), minor: minorUnit(currency) })}</span>}
        </div>
        <div>
          <span className="ccard-mid">{fmtMoney0(basePriceGrossYearly(c), currency)}</span>
          <span className="muted small block">{t("contracts.base_per_year")}</span>
        </div>
        {advanceOn(c) > 0 && (
          <div>
            <span className="ccard-mid">{fmtMoney0(advanceOn(c), currency)}</span>
            <span className="muted small block">
              {t(wasteWaterAdvanceOn(c) > 0 ? "contracts.water_advance_interval" : "contracts.advance_interval", { interval: advanceInterval(c.advance_period_months) })}
            </span>
          </div>
        )}
        {wasteWaterAdvanceOn(c) > 0 && (
          <div>
            <span className="ccard-mid">{fmtMoney0(wasteWaterAdvanceOn(c), currency)}</span>
            <span className="muted small block">
              {t("contracts.waste_water_advance_interval", { interval: advanceInterval(c.waste_water_advance_period_months ?? c.advance_period_months) })}
            </span>
          </div>
        )}
      </div>
      <div className="ccard-term">
        <div className="ccard-term-text small">
          <span>{period(c)}</span>
          <span className="muted">
            {tm.ended ? t("contracts.still_running") : tm.daysLeft !== null ? t("contracts.days_left", { n: tm.daysLeft }) : ""}
          </span>
        </div>
        {tm.progress !== null && (
          <span className="ccard-bar" role="progressbar" aria-label={t("contracts.term_aria")} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(tm.progress * 100)}>
            <span style={{ width: `${tm.progress * 100}%` }} />
          </span>
        )}
      </div>
      {tm.deadline && !tm.ended && (
        <p className={`ccard-note ${tm.deadline.soon ? "tone-warn" : tm.deadline.passed ? "tone-neutral" : "tone-info"}`}>
          <Icon name={tm.deadline.passed ? "info" : "calendar"} size={16} />
          <span>
            {tm.deadline.passed
              ? t("contracts.deadline_passed", { date: fmtDate(tm.deadline.date) })
              : t("contracts.deadline", { date: fmtDate(tm.deadline.date), n: tm.deadline.days })}
          </span>
        </p>
      )}
      {change && (
        <p className="ccard-note tone-neutral">
          <Icon name="trendUp" size={16} />
          <span>
            {t(change.upcoming ? "contracts.price_change_upcoming" : "contracts.price_change_since", { date: fmtDate(change.change.valid_from) })}
          </span>
        </p>
      )}
    </Link>
  );
}

function ContractRow({ c, currency, hint }: { c: ContractOut; currency: string; hint?: string }) {
  return (
    <li>
      <Link to={`/contracts/${c.id}`} className="nav-row">
        <span className="nav-row-text">
          <span>{c.name || t("common.unnamed")}</span>
          <span className="muted small">
            {hint ? `${hint} · ` : ""}
            {period(c)}
          </span>
        </span>
        <span className="nav-row-value">
          <span>
            {fmtNumber(unitPriceGross(c), 2)} <small className="muted">{priceUnit(c.kind, currency)}</small>
          </span>
          <span className="muted small">{t("contracts.amount_per_year", { amount: fmtMoney0(basePriceGrossYearly(c), currency) })}</span>
        </span>
        <Icon name="chevron" size={18} className="nav-row-chevron" />
      </Link>
    </li>
  );
}

export function Contracts() {
  const { current } = useCurrentProperty();
  const { data, isLoading, error } = useContracts(current?.id);

  if (!current) {
    return (
      <EmptyState icon="contract" title={t("contracts.no_property.title")}>
        <p>{t("contracts.no_property.text")}</p>
        <Link to="/import" className="btn btn-primary">
          {t("contracts.no_property.to_import")}
        </Link>
      </EmptyState>
    );
  }

  const today = todayISO();
  const order = (k: string) => {
    const i = (METER_KINDS as readonly string[]).indexOf(k);
    return i < 0 ? 99 : i;
  };
  const groups = new Map<string, ContractOut[]>();
  for (const c of data ?? []) groups.set(c.kind, [...(groups.get(c.kind) ?? []), c]);
  const kinds = [...groups.keys()].sort((a, b) => order(a) - order(b));

  return (
    <div className="page narrow">
      <header className="page-head">
        <div>
          <h1>{t("contracts.title")}</h1>
          <p className="page-sub muted">{current.title}</p>
        </div>
        <Link to="/contracts/new" className="btn btn-primary">
          <Icon name="plus" size={18} /> {t("contracts.new")}
        </Link>
      </header>
      {isLoading && <Loading />}
      <ErrorBox error={error} />
      {data && data.length === 0 && (
        <EmptyState icon="contract" title={t("contracts.empty.title")}>
          <p>{t("contracts.empty.text")}</p>
        </EmptyState>
      )}
      {kinds.map((kind) => {
        const list = [...groups.get(kind)!].sort((a, b) => (b.start ?? "").localeCompare(a.start ?? ""));
        const currentId = currentContractId(list);
        const cur = list.find((c) => c.id === currentId);
        const upcoming = list.filter((c) => c.id !== currentId && c.start && c.start > today);
        const older = list.filter((c) => c.id !== currentId && !upcoming.includes(c));
        const info = kindInfo(kind);
        return (
          <section key={kind} className="contract-group">
            <h2 className="group-head">
              <KindBadge kind={kind} color={info.color} size={32} />
              <span>{info.label}</span>
              <Link to={`/contracts/new?kind=${kind}`} className="icon-btn icon-btn-sm group-add" aria-label={t("contracts.new_kind_aria", { kind: info.label })}>
                <Icon name="plus" size={18} />
              </Link>
            </h2>
            {cur && <CurrentCard c={cur} currency={current.currency} />}
            {upcoming.length > 0 && (
              <ul className="nav-list card">
                {upcoming.map((c) => (
                  <ContractRow key={c.id} c={c} currency={current.currency} hint={t("contracts.hint_upcoming")} />
                ))}
              </ul>
            )}
            {older.length > 0 && (
              <details className="disclosure">
                <summary>
                  <Icon name="chevron" size={16} className="summary-chevron" />
                  {t("contracts.older", { n: older.length })}
                </summary>
                <ul className="nav-list card">
                  {older.map((c) => (
                    <ContractRow key={c.id} c={c} currency={current.currency} />
                  ))}
                </ul>
              </details>
            )}
          </section>
        );
      })}
      {data && data.length > 0 && <p className="muted small">{t("contracts.footer")}</p>}
    </div>
  );
}
