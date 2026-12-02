import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ApiError } from "../api/client";
import { useSetup, useSetupImpact, useSetupMutations, useSetupPreview } from "../api/hooks";
import type { PropertySetupOut, SetupV2 } from "../api/types";
import { Icon } from "../components/Icon";
import { hasKey, t, tx } from "../i18n";
import { Sheet } from "../components/Sheet";
import { EmptyState, ErrorBox, Loading } from "../components/ui";
import { fmtDate, todayISO } from "../lib/format";
import { weatherService } from "../lib/setup";
import { SECTION_KEY, sectionErrors, serverErrors, summaries, validate, type Errors } from "../lib/household";
import { useCurrentProperty } from "../lib/property";
import { useMedia } from "../lib/useMedia";
import { FormContext } from "./household/form";
import { headline, ImpactLine, ImpactPanel, ImpactStatus, impactRows } from "./household/ImpactPanel";
import {
  CoolingSection,
  EvSection,
  HeatingSection,
  HotWaterSection,
  HouseholdSection,
  OtherSection,
  PoolSection,
  PvSection,
  type SectionProps,
} from "./household/sections";
import { TemperatureCard, WeatherCard } from "./household/WeatherSection";

interface SectionDef {
  id: string;
  title: string;
  icon: string;
  intro?: string;
  Body?: (p: SectionProps) => ReactNode;
}

/** title and intro are read at render time (keys "household.section.<id>" and "….intro") */
const section = (id: string, icon: string, Body?: (p: SectionProps) => ReactNode): SectionDef => ({
  id,
  icon,
  Body,
  get title() {
    return tx(`household.section.${id}`, undefined, id);
  },
  get intro() {
    return hasKey(`household.section.${id}.intro`) ? tx(`household.section.${id}.intro`) : undefined;
  },
});

/** The ids are the URL hash (/household#heating) and, except "weather", the setup keys. */
const SECTIONS: SectionDef[] = [
  section("household", "users", HouseholdSection),
  section("heating", "radiator", HeatingSection),
  section("hot_water", "shower", HotWaterSection),
  section("pool", "pool", PoolSection),
  section("ev", "car", EvSection),
  section("cooling", "fan", CoolingSection),
  section("pv", "solarPanel", PvSection),
  section("other", "plug", OtherSection),
  section("weather", "sun"),
];

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  const key = JSON.stringify(value);
  useEffect(() => {
    const timer = setTimeout(() => setV(value), ms);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, ms]);
  return v;
}

/* ---------- page ---------- */

/** Household & technology page (/household): the household setup, section by section. */
export function HouseholdPage() {
  const { current, isLoading: propsLoading } = useCurrentProperty();
  const setup = useSetup(current?.id);

  if (propsLoading) return <Loading />;
  if (!current) {
    return (
      <EmptyState icon="building" title={t("household.no_property.title")}>
        <p>{t("household.no_property.text")}</p>
        <Link to="/property/new" className="btn btn-primary">
          <Icon name="plus" size={18} /> {t("household.no_property.create")}
        </Link>
      </EmptyState>
    );
  }
  return (
    <div className="page hh-page">
      <header className="page-head">
        <div>
          <h1>{t("household.page.title")}</h1>
          <p className="page-sub muted">{t("household.page.sub")}</p>
        </div>
      </header>
      {setup.isLoading && <Loading />}
      <ErrorBox error={setup.error} />
      {setup.data && <Editor key={current.id} propertyId={current.id} data={setup.data} />}
    </div>
  );
}

function Editor({ propertyId, data }: { propertyId: number; data: PropertySetupOut }) {
  const saved = data.setup;
  const today = todayISO();
  const [draft, setDraft] = useState<SetupV2>(saved);
  const [rev, setRev] = useState(0);
  const [justSaved, setJustSaved] = useState(false);
  const { save, refreshSensors } = useSetupMutations(propertyId);
  const dirty = !same(draft, saved);

  // the server can change the saved setup on its own (yearly values computed from consumer sensors):
  // take it over as long as there are no own unsaved edits
  const [base, setBase] = useState(saved);
  if (base !== saved) {
    setBase(saved);
    if (same(draft, base)) setDraft(saved);
  }

  // fields report text they cannot read as a number
  const [local, setLocal] = useState<Errors>({});
  const report = useCallback((path: string, msg: string | null) => {
    setLocal((prev) => {
      if ((prev[path] ?? null) === msg) return prev;
      const next = { ...prev };
      if (msg) next[path] = msg;
      else delete next[path];
      return next;
    });
  }, []);

  const clientErrors = useMemo(() => validate(draft), [draft]);
  const invalid = Object.keys(clientErrors).length + Object.keys(local).length > 0;

  // live preview of the unsaved setup (debounced)
  const debounced = useDebounced(dirty && !invalid ? draft : null, 600);
  const preview = useSetupPreview(propertyId, debounced);
  const impact = useSetupImpact(propertyId);
  const previewErrors = preview.error instanceof ApiError && preview.error.status === 422 ? serverErrors(preview.error) : {};
  const saveErrors = save.error instanceof ApiError && save.error.status === 422 ? serverErrors(save.error) : {};
  const errors: Errors = { ...previewErrors, ...saveErrors, ...clientErrors, ...local };
  const pending = dirty && !invalid && (!same(debounced, draft) || preview.isFetching);
  const previewFresh = dirty && !invalid && preview.data && same(debounced, draft) && !preview.isError;
  const rows = impactRows(impact.data, dirty && previewFresh ? preview.data : dirty && preview.data ? preview.data : undefined);
  const otherPreviewError = preview.error && !(preview.error instanceof ApiError && preview.error.status === 422) ? t("household.preview_failed") : null;
  const generalError = errors._ ?? null;

  const update = useCallback(
    (fn: (s: SetupV2) => SetupV2) => {
      setJustSaved(false);
      save.reset();
      setDraft((s) => fn(s));
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  );

  const discard = () => {
    setDraft(saved);
    setRev((r) => r + 1);
    save.reset();
  };
  const doSave = () =>
    save.mutate(
      { setup: draft },
      {
        onSuccess: (d) => {
          setDraft(d.setup);
          setJustSaved(true);
          // a newly linked consumer sensor: fetch its measured days right away
          if (d.consumer_sensors.some((s) => s.days === 0)) refreshSensors.mutate();
        },
      },
    );

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  /* layout & navigation: desktop shows one section inline, phones open it as a sheet */
  const wide = useMedia("(min-width: 1100px)");
  const withAside = useMedia("(min-width: 1400px)");
  const location = useLocation();
  const navigate = useNavigate();
  const hashId = location.hash.slice(1);
  const active = SECTIONS.find((s) => s.id === hashId)?.id ?? null;
  const shown = active ?? "household";
  const open = (id: string) => (wide ? navigate({ hash: id }, { replace: true }) : navigate({ hash: id }, { state: { sheet: true } }));
  const close = () => ((location.state as { sheet?: boolean } | null)?.sheet ? navigate(-1) : navigate({ hash: "" }, { replace: true }));
  const [details, setDetails] = useState(false);

  const sums = summaries(draft, today);
  sums.weather =
    data.latitude === null
      ? t("household.sum.location_missing")
      : `${data.temperature_source === "ha" ? t("household.weather.source_ha") : weatherService(data.weather_service).label} · ${
          data.weather_days ? t("household.sum.data_until", { date: fmtDate(data.weather_until) }) : t("household.sum.no_data_yet")
        }`;
  const marks = (id: string) => {
    const key = SECTION_KEY[id];
    return { changed: !!key && !same(draft[key], saved[key]), error: !!key && sectionErrors(errors, key).length > 0 };
  };
  const errorSections = SECTIONS.filter((s) => marks(s.id).error);

  const status = <ImpactStatus dirty={dirty} pending={pending} invalid={invalid} error={otherPreviewError} />;
  const actions = (
    <>
      {justSaved && !dirty && (
        <span className="saved">
          <Icon name="check" size={16} /> {t("common.saved")}
        </span>
      )}
      <button type="button" className="btn btn-ghost" disabled={!dirty || save.isPending} onClick={discard}>
        {t("household.discard")}
      </button>
      <button type="button" className="btn btn-primary" disabled={!dirty || invalid || save.isPending} onClick={doSave}>
        {save.isPending ? t("common.saving") : t("common.save")}
      </button>
    </>
  );
  const problems = (
    <>
      {errorSections.length > 0 && (
        <p className="impact-problems small">
          <Icon name="warning" size={14} /> {t("household.check_sections")}{" "}
          {errorSections.map((s, i) => (
            <span key={s.id}>
              {i > 0 && ", "}
              <a href={`#${s.id}`} onClick={(e) => (e.preventDefault(), open(s.id))}>
                {s.title}
              </a>
            </span>
          ))}
        </p>
      )}
      {generalError && <p className="field-error small">{generalError}</p>}
      {save.error && !(save.error instanceof ApiError && save.error.status === 422) && <ErrorBox error={save.error} />}
    </>
  );
  const top = headline(rows);
  const compact = (
    <div className={`impact-compact ${dirty || justSaved ? "" : "is-clean"}`}>
      <button type="button" className="impact-compact-main" onClick={() => setDetails(true)} aria-label={t("household.impact.show")}>
        {status}
        {top ? <ImpactLine row={top} /> : <span className="muted small">{t("household.impact.loading")}</span>}
        <Icon name="chevron" size={16} className="impact-compact-chevron" />
      </button>
      {problems}
      <div className="impact-compact-actions">{actions}</div>
    </div>
  );

  const body = (id: string) => {
    const def = SECTIONS.find((s) => s.id === id)!;
    if (id === "weather")
      return (
        <div className="stack">
          <WeatherCard propertyId={propertyId} data={data} />
          <TemperatureCard propertyId={propertyId} data={data} />
        </div>
      );
    const Body = def.Body!;
    return (
      <div className="hh-section-body">
        {def.intro && <p className="muted small hh-intro">{def.intro}</p>}
        <Body draft={draft} update={update} today={today} propertyId={propertyId} data={data} />
      </div>
    );
  };

  const nav = (
    <nav className="hh-nav" aria-label={t("household.nav.label")}>
      <ul>
        {SECTIONS.map((s) => {
          const m = marks(s.id);
          const current = wide && s.id === shown;
          return (
            <li key={s.id}>
              <button type="button" className={`hh-nav-item ${current ? "is-active" : ""}`} aria-current={current ? "true" : undefined} onClick={() => open(s.id)}>
                <span className="hh-nav-icon">
                  <Icon name={s.icon} size={20} />
                </span>
                <span className="hh-nav-text">
                  <span className="hh-nav-title">
                    {s.title}
                    {m.error && <Icon name="warning" size={14} className="hh-nav-warn" />}
                    {m.changed && !m.error && <span className="hh-nav-dot" title={t("household.nav.changed")} />}
                    {m.changed && <span className="sr-only"> ({t("household.nav.changed")})</span>}
                    {m.error && <span className="sr-only"> ({t("household.nav.check")})</span>}
                  </span>
                  <span className="hh-nav-sum">{sums[s.id]}</span>
                </span>
                {!wide && <Icon name="chevron" size={18} className="hh-nav-chevron" />}
              </button>
            </li>
          );
        })}
      </ul>
    </nav>
  );

  const shownDef = SECTIONS.find((s) => s.id === shown)!;
  const sheetDef = !wide && active ? SECTIONS.find((s) => s.id === active) : undefined;

  return (
    <FormContext.Provider value={{ errors, report }}>
      <div className={`hh-layout ${wide ? "is-wide" : ""} ${withAside ? "has-aside" : ""}`} key={rev}>
        {nav}
        {wide && (
          <section className="hh-editor" aria-labelledby="hh-editor-title">
            <header className="hh-editor-head">
              <span className="hh-nav-icon is-big">
                <Icon name={shownDef.icon} size={22} />
              </span>
              <div>
                <h2 id="hh-editor-title">{shownDef.title}</h2>
                <p className="muted small">{sums[shown]}</p>
              </div>
            </header>
            {shown === "weather" ? body(shown) : <div className="card pad">{body(shown)}</div>}
          </section>
        )}
        {withAside ? (
          <aside className="hh-aside">
            <ImpactPanel rows={rows} status={status} loading={impact.isLoading} actions={<>{problems}<div className="form-actions">{actions}</div></>} />
          </aside>
        ) : (
          <div className="impact-bar">{compact}</div>
        )}
      </div>

      {!wide && (
        <Sheet open={!!sheetDef} onClose={close} title={sheetDef?.title ?? ""} subtitle={sheetDef ? sums[sheetDef.id] : undefined} full footer={sheetDef && sheetDef.id !== "weather" ? compact : undefined}>
          {sheetDef && body(sheetDef.id)}
        </Sheet>
      )}
      <Sheet
        open={details && !withAside}
        onClose={() => setDetails(false)}
        title={t("household.impact.title")}
        subtitle={t("household.impact.subtitle", { year: rows[0]?.meter.year ?? new Date().getFullYear() })}
      >
        <ImpactPanel rows={rows} status={status} loading={impact.isLoading} />
        <p className="hint impact-explain">{t("household.impact.explain")}</p>
      </Sheet>
    </FormContext.Provider>
  );
}
