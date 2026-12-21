import { apiUrl } from "../lib/base";
import { t, tMsg } from "../i18n";
import type {
  ContractIn,
  CountriesOut,
  CsvCommitOut,
  CsvPreviewOut,
  HAEntity,
  HAPullIn,
  HAPullResult,
  HAHistoryCommitOut,
  HAHistoryPreview,
  HAHistoryPreviewIn,
  HAPushOut,
  HASensorPreview,
  HASettings,
  HASettingsIn,
  HATestOut,
  NotifyTarget,
  ReadingPlan,
  ReminderTestOut,
  StatisticsImportOut,
  ReviewReading,
  SyncLogEntry,
  ExceptionIn,
  ExceptionOut,
  ContractOut,
  HeatmapOut,
  ImportCommitOut,
  ImportMode,
  ImportPreviewOut,
  ISODate,
  MeterIn,
  MeterOut,
  MeterPatch,
  OverviewMeterOut,
  Period,
  PropertyIn,
  PropertyOut,
  PropertySetupIn,
  PropertySetupOut,
  MeterModelOut,
  MeterImpact,
  MeterModelDetail,
  SetupV2,
  ReadingBatchIn,
  ReadingBatchResult,
  WeatherOut,
  WeatherRefreshOut,
  ReadingIn,
  ReadingOut,
  ReadingPatch,
  StatisticsOut,
  ConsumerSensorRefreshOut,
  OnboardingIn,
  OnboardingOut,
  PropertyHaConnection,
  PropertyHaConnectionIn,
  BackupList,
  BackupOut,
  RestoreOut,
  SystemStatus,
} from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    /** raw `detail` of a FastAPI error (string or list of validation errors) */
    public detail?: unknown,
    /** message code of the error (`detail_code`), e.g. "meter.formula_invalid" */
    public code?: string,
    /** parameters of that message (`detail_params`), e.g. {path, value} */
    public params?: Record<string, unknown> | null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** Message code of a backend error answer ({detail, detail_code, detail_params}), if any. */
function errorCode(body: unknown): string | undefined {
  const code = body && typeof body === "object" ? (body as { detail_code?: unknown }).detail_code : undefined;
  return typeof code === "string" ? code : undefined;
}

/** Parameters of that message code (`detail_params`). */
function errorParams(body: unknown): Record<string, unknown> | null {
  const params = body && typeof body === "object" ? (body as { detail_params?: unknown }).detail_params : undefined;
  return params && typeof params === "object" ? (params as Record<string, unknown>) : null;
}

function errorMessage(status: number, body: unknown): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") {
      // translated by its message code (msg.<code>, like sync-log messages), else the backend's English text
      const code = errorCode(body);
      return code ? tMsg({ code, params: errorParams(body) }, detail) : detail;
    }
    if (Array.isArray(detail)) {
      // FastAPI validation errors
      return detail
        .map((d) => {
          const item = d as { loc?: unknown[]; msg?: string };
          const field = item.loc?.filter((l) => l !== "body").join(".");
          return field ? `${field}: ${item.msg}` : item.msg;
        })
        .join("; ");
    }
  }
  return t("common.error.request_failed", { status });
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, headers: {} };
  if (body instanceof FormData) {
    init.body = body;
  } else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
  }
  let res: Response;
  try {
    res = await fetch(apiUrl(path), init);
  } catch {
    // server unreachable (e.g. the app restarting): the browser's own text ("Failed to fetch",
    // "Load failed", …) is English and says nothing to the user
    throw new ApiError(0, t("common.error.network"));
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let data: unknown = undefined;
  let parsed = true;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
      parsed = false;
    }
  }
  if (!res.ok)
    throw new ApiError(
      res.status,
      errorMessage(res.status, data),
      data && typeof data === "object" && "detail" in data ? (data as { detail: unknown }).detail : undefined,
      errorCode(data),
      errorParams(data),
    );
  // e.g. an older backend without this route answers with the SPA's index.html
  if (!parsed) throw new ApiError(res.status, t("common.error.unexpected_response"));
  return data as T;
}

const get = <T>(path: string) => request<T>("GET", path);

function query(params: Record<string, string | undefined | null>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v) q.set(k, v);
  const s = q.toString();
  return s ? `?${s}` : "";
}

export const api = {
  // country profiles (static per version)
  countries: () => get<CountriesOut>("/countries"),
  // properties
  properties: () => get<PropertyOut[]>("/properties"),
  property: (id: number) => get<PropertyOut>(`/properties/${id}`),
  createProperty: (body: PropertyIn) => request<PropertyOut>("POST", "/properties", body),
  updateProperty: (id: number, body: PropertyIn) => request<PropertyOut>("PUT", `/properties/${id}`, body),
  overview: (id: number) => get<OverviewMeterOut[]>(`/properties/${id}/overview`),
  deleteProperty: (id: number) => request<void>("DELETE", `/properties/${id}`),

  // exception periods
  exceptions: (propertyId: number) => get<ExceptionOut[]>(`/properties/${propertyId}/exceptions`),
  createException: (propertyId: number, body: ExceptionIn) =>
    request<ExceptionOut>("POST", `/properties/${propertyId}/exceptions`, body),
  updateException: (id: number, body: ExceptionIn) => request<ExceptionOut>("PUT", `/exceptions/${id}`, body),
  deleteException: (id: number) => request<void>("DELETE", `/exceptions/${id}`),

  // meters
  meters: (propertyId: number) => get<MeterOut[]>(`/properties/${propertyId}/meters`),
  createMeter: (propertyId: number, body: MeterIn) =>
    request<MeterOut>("POST", `/properties/${propertyId}/meters`, body),
  meter: (id: number) => get<MeterOut>(`/meters/${id}`),
  updateMeter: (id: number, body: MeterPatch) => request<MeterOut>("PATCH", `/meters/${id}`, body),
  deleteMeter: (id: number) => request<void>("DELETE", `/meters/${id}`),

  // readings
  readings: (meterId: number) => get<ReadingOut[]>(`/meters/${meterId}/readings`),
  createReading: (meterId: number, body: ReadingIn) =>
    request<ReadingOut>("POST", `/meters/${meterId}/readings`, body),
  readingsBatch: (body: ReadingBatchIn) => request<ReadingBatchResult[]>("POST", "/readings/batch", body),
  updateReading: (id: number, body: ReadingPatch) =>
    request<ReadingOut>("PATCH", `/readings/${id}`, body),
  deleteReading: (id: number) => request<void>("DELETE", `/readings/${id}`),

  // contracts
  contracts: (propertyId: number, kind?: string) =>
    get<ContractOut[]>(`/properties/${propertyId}/contracts${query({ kind })}`),
  createContract: (propertyId: number, body: ContractIn) =>
    request<ContractOut>("POST", `/properties/${propertyId}/contracts`, body),
  contract: (id: number) => get<ContractOut>(`/contracts/${id}`),
  updateContract: (id: number, body: ContractIn) =>
    request<ContractOut>("PUT", `/contracts/${id}`, body),
  deleteContract: (id: number) => request<void>("DELETE", `/contracts/${id}`),

  // statistics
  statistics: (meterId: number, period: Period, start?: ISODate, end?: ISODate) =>
    get<StatisticsOut>(`/meters/${meterId}/statistics${query({ period, start, end })}`),
  heatmap: (meterId: number, includeNextYear = true) =>
    get<HeatmapOut>(`/meters/${meterId}/heatmap?include_next_year=${includeNextYear}`),

  // import
  importPreview: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<ImportPreviewOut>("POST", "/import/ehwplus/preview", form);
  },
  importCommit: (token: string, mode: ImportMode = "auto") =>
    request<ImportCommitOut>("POST", "/import/ehwplus/commit", { token, mode }),

  // CSV import
  /** template file; "de": German headers and examples (both are accepted on import) */
  csvTemplateUrl: (lang: "en" | "de" = "en") => apiUrl(lang === "de" ? "/import/csv/template?lang=de" : "/import/csv/template"),
  csvPreview: (file: File, propertyId: number, meterId?: number | null) => {
    const form = new FormData();
    form.append("file", file);
    form.append("property_id", String(propertyId));
    if (meterId) form.append("meter_id", String(meterId));
    return request<CsvPreviewOut>("POST", "/import/csv/preview", form);
  },
  csvCommit: (token: string, propertyId: number, meterId?: number | null) =>
    request<CsvCommitOut>("POST", "/import/csv/commit", { token, property_id: propertyId, meter_id: meterId ?? null }),

  // Home Assistant
  // setup assistant
  onboarding: () => get<OnboardingOut>("/onboarding"),
  updateOnboarding: (body: OnboardingIn) => request<OnboardingOut>("PUT", "/onboarding", body),

  haSettings: () => get<HASettings>("/ha/settings"),
  updateHaSettings: (body: HASettingsIn) => request<HASettings>("PUT", "/ha/settings", body),
  /** without a property: the installation-wide connection */
  haTest: (propertyId?: number) => request<HATestOut>("POST", `/ha/test${query({ property_id: propertyId?.toString() })}`),
  /** sensors from the Home Assistant of a property (without one: the installation-wide connection) */
  haEntities: (search: string, all: boolean, deviceClass?: string, propertyId?: number) =>
    get<HAEntity[]>(
      `/ha/entities${query({ search: search.trim() || undefined, all: all ? "true" : undefined, device_class: deviceClass, property_id: propertyId?.toString() })}`,
    ),
  haConnection: (propertyId: number) => get<PropertyHaConnection>(`/ha/properties/${propertyId}/connection`),
  updateHaConnection: (propertyId: number, body: PropertyHaConnectionIn) =>
    request<PropertyHaConnection>("PUT", `/ha/properties/${propertyId}/connection`, body),
  haPull: (body: HAPullIn = {}) => request<HAPullResult[]>("POST", "/ha/pull", body),
  haHistoryPreview: (body: HAHistoryPreviewIn) => request<HAHistoryPreview>("POST", "/ha/history/preview", body),
  haHistoryImport: (token: string) => request<HAHistoryCommitOut>("POST", "/ha/history/import", { token }),
  haLog: (meterId?: number, limit = 100) =>
    get<SyncLogEntry[]>(`/ha/log${query({ meter_id: meterId ? String(meterId) : undefined, limit: String(limit) })}`),
  haPush: () => request<HAPushOut>("POST", "/ha/push"),
  haSensors: (propertyId: number) => get<HASensorPreview[]>(`/ha/sensors/${propertyId}`),
  reviewList: (propertyId: number) => get<ReviewReading[]>(`/ha/review/${propertyId}`),
  notifyTargets: (propertyId?: number) => get<NotifyTarget[]>(`/ha/notify-targets${query({ property_id: propertyId?.toString() })}`),
  reminderTest: (propertyId: number) => request<ReminderTestOut>("POST", `/ha/reminder/test?property_id=${propertyId}`),
  importStatistics: () => request<StatisticsImportOut>("POST", "/ha/statistics/import"),

  // reading plan (reminders)
  readingPlan: (propertyId: number) => get<ReadingPlan>(`/properties/${propertyId}/reading-plan`),
  /** calendar file of the reading dates; "de" texts in German, else English */
  readingPlanIcsUrl: (propertyId: number, lang: string) =>
    apiUrl(`/properties/${propertyId}/reading-plan.ics?lang=${encodeURIComponent(lang)}`),

  // household setup & weather
  setup: (propertyId: number) => get<PropertySetupOut>(`/properties/${propertyId}/setup`),
  updateSetup: (propertyId: number, body: PropertySetupIn) =>
    request<PropertySetupOut>("PUT", `/properties/${propertyId}/setup`, body),
  locationFromHa: (propertyId: number) =>
    request<PropertySetupOut>("POST", `/properties/${propertyId}/location/from-ha`),
  refreshConsumerSensors: (propertyId: number) =>
    request<ConsumerSensorRefreshOut>("POST", `/properties/${propertyId}/consumer-sensors/refresh`),
  refreshWeather: (propertyId: number) =>
    request<WeatherRefreshOut>("POST", `/properties/${propertyId}/weather/refresh`),
  weather: (propertyId: number, period: "day" | "month", start?: ISODate, end?: ISODate) =>
    get<WeatherOut>(`/properties/${propertyId}/weather${query({ period, start, end })}`),
  forecastModel: (meterId: number) => get<MeterModelOut>(`/meters/${meterId}/forecast-model`),
  setupImpact: (propertyId: number) => get<MeterImpact[]>(`/properties/${propertyId}/setup/impact`),
  setupPreview: (propertyId: number, setup: SetupV2) =>
    request<MeterImpact[]>("POST", `/properties/${propertyId}/setup/preview`, setup),
  meterModel: (meterId: number) => get<MeterModelDetail>(`/meters/${meterId}/model`),

  // backups & system status
  backups: () => get<BackupList>("/backups"),
  /** complete backup as JSON (download) */
  backupJsonUrl: () => apiUrl("/backups/export.json"),
  createBackup: () => request<BackupOut>("POST", "/backups"),
  uploadBackup: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<BackupOut>("POST", "/backups/upload", form);
  },
  restoreBackup: (name: string) => request<RestoreOut>("POST", `/backups/${encodeURIComponent(name)}/restore`),
  deleteBackup: (name: string) => request<void>("DELETE", `/backups/${encodeURIComponent(name)}`),
  systemStatus: () => get<SystemStatus>("/system/status"),
  dismissIntegrityNotice: () => request<void>("DELETE", "/system/integrity-notice"),
};
