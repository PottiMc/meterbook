import type { BreakdownItem } from "../api/types";
import { t } from "../i18n";
import { fmtNumber, fmtPercent } from "../lib/format";
import { groupOf, itemLabel, slotOf } from "../lib/household";

const amount = (v: number, unit: string) => `${fmtNumber(v, Math.abs(v) >= 100 ? 0 : 1)} ${unit}`;
const pct = (v: number) => fmtPercent(v * 100, v < 0.1 ? 1 : 0);

/**
 * "Where does the electricity go?": the year split by consumer as a segmented bar (parts in fixed
 * colour order) with a table of names, amounts and shares. PV self-consumption is a hatched
 * offset under the bar: it covers part of the demand, the rest comes from the grid.
 */
export function ConsumerBreakdown({ items, unit }: { items: BreakdownItem[]; unit: string }) {
  const offsets = items.filter((i) => i.value < 0 && groupOf(i.key) === "pv");
  const parts = items
    .filter((i) => i.value > 0)
    .map((i) => ({ ...i, label: itemLabel(i) }))
    .sort((a, b) => slotOf(a.key) - slotOf(b.key) || a.key.localeCompare(b.key, "de", { numeric: true }));
  const gross = parts.reduce((a, p) => a + p.value, 0);
  if (gross <= 0) return null;
  // small parts (< 1 %) and "not assigned" would only add noise to the bar
  const shown = parts.filter((p) => p.value / gross >= 0.01 && groupOf(p.key) !== "rest");
  const small = gross - shown.reduce((a, p) => a + p.value, 0);
  const offset = -offsets.reduce((a, p) => a + p.value, 0);
  const net = gross - offset;
  const label = shown.map((p) => `${p.label} ${amount(p.value, unit)} (${pct(p.value / gross)})`).join(", ");

  return (
    <div className="cb">
      <div className="cb-bar" role="img" aria-label={t("household.cb.aria", { list: label })}>
        {shown.map((p) => {
          const share = p.value / gross;
          return (
            <span
              key={p.key}
              className={`cb-seg cs-${slotOf(p.key)}`}
              style={{ flexGrow: p.value }}
              title={`${p.label}: ${amount(p.value, unit)} · ${pct(share)}`}
            >
              {share >= 0.12 && <span className="cb-seg-label">{pct(share)}</span>}
            </span>
          );
        })}
        {small > gross * 0.005 && <span className="cb-seg cs-9" style={{ flexGrow: small }} title={`${t("household.cb.other")}: ${amount(small, unit)}`} />}
      </div>
      {offset > 0 && (
        <div className="cb-offset" aria-hidden="true">
          <span className="cb-offset-gap" style={{ flexGrow: Math.max(0, gross - offset) }} />
          <span className="cb-offset-bar" style={{ flexGrow: Math.min(offset, gross) }} />
        </div>
      )}
      <table className="cb-table">
        <caption className="sr-only">{t("household.cb.caption")}</caption>
        <tbody>
          {shown.map((p) => (
            <tr key={p.key}>
              <th scope="row">
                <span className={`cb-dot cs-${slotOf(p.key)}`} aria-hidden="true" />
                {p.label}
              </th>
              <td>{amount(p.value, unit)}</td>
              <td className="cb-pct">{pct(p.value / gross)}</td>
            </tr>
          ))}
          {small > gross * 0.005 && (
            <tr>
              <th scope="row">
                <span className="cb-dot cs-9" aria-hidden="true" />
                {t("household.cb.other")}
              </th>
              <td>{amount(small, unit)}</td>
              <td className="cb-pct">{pct(small / gross)}</td>
            </tr>
          )}
        </tbody>
        {offset > 0 && (
          <tfoot>
            <tr className="cb-offset-row">
              <th scope="row">
                <span className="cb-dot is-hatch" aria-hidden="true" />
                {t("household.cb.pv_covered")}
              </th>
              <td>−{amount(offset, unit)}</td>
              <td className="cb-pct">{pct(offset / gross)}</td>
            </tr>
            <tr className="cb-net-row">
              <th scope="row">{t("household.cb.grid")}</th>
              <td>{amount(net, unit)}</td>
              <td />
            </tr>
          </tfoot>
        )}
      </table>
    </div>
  );
}
