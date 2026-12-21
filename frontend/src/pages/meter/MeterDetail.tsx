import { lazy, Suspense, useEffect, useRef, type ReactNode } from "react";
import { Link, Navigate, Route, Routes, useLocation, useParams } from "react-router-dom";
import { useMeter, useMeters } from "../../api/hooks";
import type { MeterOut } from "../../api/types";
import { Icon, KindBadge } from "../../components/Icon";
import { Menu } from "../../components/Sheet";
import { Badge, ErrorBox, isNotFound, Loading, NotFound, SectionHeader, Skeleton } from "../../components/ui";
import { t } from "../../i18n";
import { fmtDate, fmtReading } from "../../lib/format";
import { describeFormula, isRatioFormula } from "../../lib/formula";
import { kindInfo, meterLook } from "../../lib/kinds";
import { useCurrentProperty } from "../../lib/property";
import { safeUrl } from "../../lib/url";
import { Analysis } from "./Analysis";

// readings and settings are opened now and then: load them on demand
const ReadingsTab = lazy(() => import("./ReadingsTab").then((m) => ({ default: m.ReadingsTab })));
const SettingsTab = lazy(() => import("./SettingsTab").then((m) => ({ default: m.SettingsTab })));

export const LAST_METER_KEY = "meterbook.lastMeter";

/** Active meters in overview order (submeters right after their parent), plus `current` if retired. */
function switcherMeters(all: MeterOut[], current: MeterOut): MeterOut[] {
  const active = all.filter((m) => !m.retired);
  const roots = active.filter((m) => m.parent_id === null || !active.some((p) => p.id === m.parent_id));
  const out: MeterOut[] = [];
  for (const r of roots) {
    out.push(r);
    out.push(...active.filter((m) => m.parent_id === r.id && m.id !== r.id));
  }
  if (!out.some((m) => m.id === current.id)) out.push(current);
  return out;
}

function MeterChips({ meters, current }: { meters: MeterOut[]; current: MeterOut }) {
  const { search } = useLocation();
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    // keep the active chip visible in the horizontally scrolling row
    const nav = ref.current;
    const el = nav?.querySelector<HTMLElement>(".mchip.active");
    if (!nav || !el) return;
    const left = el.offsetLeft - nav.offsetLeft;
    if (left < nav.scrollLeft || left + el.offsetWidth > nav.scrollLeft + nav.clientWidth) nav.scrollLeft = left - 8;
  }, [current.id]);
  return (
    <nav className="mchips" aria-label={t("meter.detail.switch_meter")} ref={ref}>
      {meters.map((m) => {
        const look = meterLook(m);
        const active = m.id === current.id;
        return (
          <Link
            key={m.id}
            to={{ pathname: `/meters/${m.id}`, search }}
            className={`mchip ${active ? "active" : ""}`}
            aria-current={active ? "page" : undefined}
            style={{ ["--kind" as string]: look.color }}
          >
            <Icon name={look.icon} size={16} />
            <span>{m.name}</span>
          </Link>
        );
      })}
    </nav>
  );
}

function MeterMenu({ meter }: { meter: MeterOut }) {
  const portal = safeUrl(meter.portal_url);
  return (
    <Menu label={t("meter.detail.more_actions")}>
      {!meter.formula && (
        <Link to={`/meters/${meter.id}/readings`} role="menuitem" className="menu-item">
          <Icon name="list" size={18} /> {t("meter.detail.readings")}
        </Link>
      )}
      <Link to={`/meters/${meter.id}/settings`} role="menuitem" className="menu-item">
        <Icon name="sliders" size={18} /> {t("meter.detail.settings")}
      </Link>
      {!meter.formula && (
        <Link to={`/meters/${meter.id}/settings#ha`} role="menuitem" className="menu-item">
          <Icon name="ha" size={18} /> {t("meter.detail.ha_sensor")}
        </Link>
      )}
      {portal && (
        <a href={portal} target="_blank" rel="noopener noreferrer" role="menuitem" className="menu-item">
          <Icon name="external" size={18} /> {t("meter.detail.portal")}
        </a>
      )}
    </Menu>
  );
}

function AnalysisHead({ meter, siblings }: { meter: MeterOut; siblings: MeterOut[] | undefined }) {
  const info = kindInfo(meter.kind);
  const look = meterLook(meter);
  const nameOf = (mid: number | null) => siblings?.find((m) => m.id === mid)?.name;
  const virtual = !!meter.formula;
  const sub = [
    info.label,
    virtual ? `= ${describeFormula(meter.formula!, (mid) => nameOf(mid))}` : null,
    meter.meter_number ? t("meter.detail.number", { number: meter.meter_number }) : null,
  ].filter(Boolean);
  return (
    <>
      <div className="analysis-top">
        <Link to="/" className="icon-btn back-btn" aria-label={t("meter.detail.back_overview")}>
          <Icon name="back" size={22} />
        </Link>
        {siblings && <MeterChips meters={switcherMeters(siblings, meter)} current={meter} />}
      </div>
      <header className="analysis-head">
        <KindBadge kind={meter.kind} color={look.color} icon={look.icon} size={52} />
        <div className="analysis-title">
          <h1>
            {meter.name} {meter.retired && <Badge>{t("meter.retired")}</Badge>}{" "}
            {virtual && <Badge tone="accent">{isRatioFormula(meter.formula) ? t("meter.detail.ratio") : t("meter.detail.virtual")}</Badge>}
          </h1>
          <p className="muted small">{sub.join(" · ")}</p>
        </div>
        <MeterMenu meter={meter} />
      </header>
    </>
  );
}

function MeterLinks({ meter, nameOf }: { meter: MeterOut; nameOf: (id: number) => string | undefined }) {
  const portal = safeUrl(meter.portal_url);
  return (
    <>
    <h2 className="group-title">{t("meter.analysis.group.manage")}</h2>
    <ul className="nav-list card">
      {!meter.formula && (
        <li>
          <Link to={`/meters/${meter.id}/readings`} className="nav-row">
            <span className="nav-row-icon">
              <Icon name="list" size={20} />
            </span>
            <span className="nav-row-text">
              <span>{t("meter.detail.readings")}</span>
              <span className="muted small">
                {t("meter.detail.values", { n: meter.reading_count })}
                {meter.last_value !== null &&
                  ` · ${t("meter.detail.last_value", {
                    value: `${fmtReading(meter.last_value, meter.decimals)} ${meter.unit}`,
                    date: fmtDate(meter.last_reading_at),
                  })}`}
              </span>
            </span>
            <Icon name="chevron" size={18} className="nav-row-chevron" />
          </Link>
        </li>
      )}
      <li>
        <Link to={`/meters/${meter.id}/settings`} className="nav-row">
          <span className="nav-row-icon">
            <Icon name="sliders" size={20} />
          </span>
          <span className="nav-row-text">
            <span>{t("meter.detail.settings")}</span>
            <span className="muted small">{t("meter.detail.settings_sub")}</span>
          </span>
          <Icon name="chevron" size={18} className="nav-row-chevron" />
        </Link>
      </li>
      {!meter.formula && (
        <li>
          <Link to={`/meters/${meter.id}/settings#ha`} className="nav-row">
            <span className="nav-row-icon">
              <Icon name="ha" size={20} />
            </span>
            <span className="nav-row-text">
              <span>Home Assistant</span>
              <span className="muted small">{meter.ha_entity_id ?? t("meter.detail.no_sensor")}</span>
            </span>
            <Icon name="chevron" size={18} className="nav-row-chevron" />
          </Link>
        </li>
      )}
      {portal && (
        <li>
          <a href={portal} target="_blank" rel="noopener noreferrer" className="nav-row">
            <span className="nav-row-icon">
              <Icon name="external" size={20} />
            </span>
            <span className="nav-row-text">
              <span>{t("meter.detail.portal")}</span>
              <span className="muted small">{t("meter.detail.new_tab")}</span>
            </span>
            <Icon name="chevron" size={18} className="nav-row-chevron" />
          </a>
        </li>
      )}
      {meter.predecessor_id && (
        <li>
          <Link to={`/meters/${meter.predecessor_id}`} className="nav-row">
            <span className="nav-row-icon">
              <Icon name="history" size={20} />
            </span>
            <span className="nav-row-text">
              <span>{t("meter.detail.predecessor")}</span>
              <span className="muted small">{nameOf(meter.predecessor_id) ?? `#${meter.predecessor_id}`}</span>
            </span>
            <Icon name="chevron" size={18} className="nav-row-chevron" />
          </Link>
        </li>
      )}
      {meter.successor_id && (
        <li>
          <Link to={`/meters/${meter.successor_id}`} className="nav-row">
            <span className="nav-row-icon">
              <Icon name="arrowRight" size={20} />
            </span>
            <span className="nav-row-text">
              <span>{t("meter.settings.successor")}</span>
              <span className="muted small">{nameOf(meter.successor_id) ?? `#${meter.successor_id}`}</span>
            </span>
            <Icon name="chevron" size={18} className="nav-row-chevron" />
          </Link>
        </li>
      )}
    </ul>
    </>
  );
}

/** Header of the meter's sub pages (readings, settings). */
function SubPage({ meter, title, children }: { meter: MeterOut; title: string; children: ReactNode }) {
  const look = meterLook(meter);
  return (
    <>
      <header className="sub-page-head">
        <Link to={`/meters/${meter.id}`} className="icon-btn back-btn" aria-label={t("meter.detail.back_analysis", { name: meter.name })}>
          <Icon name="back" size={22} />
        </Link>
        <div>
          <h1>{title}</h1>
          <p className="muted small sub-page-meter">
            <span className="sub-page-kind" aria-hidden="true">
              <Icon name={look.icon} size={14} />
            </span>
            {meter.name}
          </p>
        </div>
      </header>
      <Suspense fallback={<Skeleton />}>{children}</Suspense>
    </>
  );
}

export function MeterDetail() {
  const id = Number(useParams().id);
  const { data: meter, isLoading, error } = useMeter(id);
  const { properties, current, select } = useCurrentProperty();
  const { data: siblings } = useMeters(meter?.property_id);

  // a link to a meter of another property (bookmark, Home Assistant): switch to that property, so
  // the header, the tabs and "back to the overview" match the meter shown
  const meterProperty = meter?.property_id;
  useEffect(() => {
    if (meterProperty !== undefined && current && meterProperty !== current.id && properties.some((p) => p.id === meterProperty)) select(meterProperty);
  }, [meterProperty, current, properties, select]);
  const { hash, pathname } = useLocation();

  useEffect(() => {
    if (!meter) return;
    try {
      localStorage.setItem(LAST_METER_KEY, String(meter.id));
    } catch {
      /* storage unavailable */
    }
  }, [meter]);

  // only on navigation (and once the meter is there for a #hash): not on every refetch of the
  // meter, which happens while the page loads and would throw the reader back to the top
  const loaded = !!meter;
  useEffect(() => {
    if (hash && loaded) document.getElementById(hash.slice(1))?.scrollIntoView({ block: "start" });
    else if (!hash) window.scrollTo({ top: 0 });
  }, [hash, pathname, loaded]);

  if (isLoading) return <Loading />;
  if (!meter || isNotFound(error)) {
    if (error && !isNotFound(error)) return <ErrorBox error={error} />;
    return <NotFound error={error} title={t("meter.detail.not_found")} />;
  }

  const currency = properties.find((p) => p.id === meter.property_id)?.currency ?? "EUR";
  const nameOf = (mid: number) => siblings?.find((m) => m.id === mid)?.name;

  return (
    <div className="page meter-page" style={{ ["--kind" as string]: meterLook(meter).color }}>
      <Routes>
        <Route
          index
          element={
            <>
              <AnalysisHead meter={meter} siblings={siblings} />
              <Analysis key={meter.id} meter={meter} currency={currency} />
              <MeterLinks meter={meter} nameOf={nameOf} />
            </>
          }
        />
        <Route path="stats" element={<Navigate to={`/meters/${meter.id}`} replace />} />
        <Route
          path="readings"
          element={
            <SubPage meter={meter} title={t("meter.detail.readings")}>
              {meter.formula ? (
                <div className="card pad">
                  <SectionHeader icon="layers" title={t("meter.detail.no_readings")} />
                  <p className="muted">{t("meter.detail.virtual_no_readings", { name: meter.name })}</p>
                </div>
              ) : (
                <ReadingsTab key={meter.id} meter={meter} />
              )}
            </SubPage>
          }
        />
        <Route
          path="settings"
          element={
            <SubPage meter={meter} title={t("meter.detail.settings")}>
              <SettingsTab key={meter.id} meter={meter} />
            </SubPage>
          }
        />
        <Route path="*" element={<Navigate to={`/meters/${meter.id}`} replace />} />
      </Routes>
    </div>
  );
}
