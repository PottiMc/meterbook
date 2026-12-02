import { Navigate } from "react-router-dom";
import { useMeters } from "../api/hooks";
import { EmptyState, Loading } from "../components/ui";
import { useCurrentProperty } from "../lib/property";
import { t } from "../i18n";
import { LAST_METER_KEY } from "./meter/MeterDetail";

/** "Analysis" tab: the last meter looked at, else the first active real meter. */
export function AnalysisRedirect() {
  const { current, isLoading: propsLoading } = useCurrentProperty();
  const { data: meters, isLoading } = useMeters(current?.id);
  if (propsLoading || isLoading) return <Loading />;
  let last: number | null = null;
  try {
    last = Number(localStorage.getItem(LAST_METER_KEY)) || null;
  } catch {
    /* storage unavailable */
  }
  const active = (meters ?? []).filter((m) => !m.retired);
  const target =
    active.find((m) => m.id === last) ?? active.find((m) => m.parent_id === null && !m.formula) ?? active[0] ?? meters?.[0];
  if (!target) {
    return (
      <EmptyState icon="bars" title={t("app.analysis_empty.title")}>
        <p>{t("app.analysis_empty.text")}</p>
      </EmptyState>
    );
  }
  return <Navigate to={`/meters/${target.id}`} replace />;
}
