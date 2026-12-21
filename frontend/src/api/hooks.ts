import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import type {
  ContractIn,
  ExceptionIn,
  ISODate,
  MeterIn,
  MeterPatch,
  OnboardingIn,
  Period,
  PropertyHaConnectionIn,
  PropertyIn,
  PropertyOut,
  PropertySetupIn,
  PropertySetupOut,
  ReadingIn,
  ReadingPatch,
  SetupV2,
} from "./types";

export const keys = {
  countries: ["countries"] as const,
  properties: ["properties"] as const,
  meters: (propertyId: number) => ["meters", propertyId] as const,
  meter: (id: number) => ["meter", id] as const,
  readings: (meterId: number) => ["readings", meterId] as const,
  contracts: (propertyId: number) => ["contracts", propertyId] as const,
  contract: (id: number) => ["contract", id] as const,
  statistics: (meterId: number, period: Period, start?: string, end?: string) =>
    ["statistics", meterId, period, start ?? "", end ?? ""] as const,
  heatmap: (meterId: number) => ["heatmap", meterId] as const,
  overview: (propertyId: number) => ["overview", propertyId] as const,
  exceptions: (propertyId: number) => ["exceptions", propertyId] as const,
  setup: (propertyId: number) => ["setup", propertyId] as const,
  weather: (propertyId: number, period: string, start?: string, end?: string) =>
    ["weather", propertyId, period, start ?? "", end ?? ""] as const,
  forecastModel: (meterId: number) => ["forecastModel", meterId] as const,
  setupImpact: (propertyId: number) => ["setupImpact", propertyId] as const,
  meterModel: (meterId: number) => ["meterModel", meterId] as const,
};

/** Query families that depend on readings, meters or contracts. */
export const DERIVED = [["statistics"], ["heatmap"], ["overview"], ["forecastModel"], ["setupImpact"], ["setupPreview"], ["meterModel"], ["reading-plan"]] as const;

export const useProperties = () => useQuery({ queryKey: keys.properties, queryFn: api.properties });

export const useMeters = (propertyId: number | undefined) =>
  useQuery({
    queryKey: keys.meters(propertyId ?? 0),
    queryFn: () => api.meters(propertyId!),
    enabled: propertyId !== undefined,
  });

export const useMeter = (id: number) =>
  useQuery({ queryKey: keys.meter(id), queryFn: () => api.meter(id) });

export const useReadings = (meterId: number) =>
  useQuery({ queryKey: keys.readings(meterId), queryFn: () => api.readings(meterId) });

export const useContracts = (propertyId: number | undefined) =>
  useQuery({
    queryKey: keys.contracts(propertyId ?? 0),
    queryFn: () => api.contracts(propertyId!),
    enabled: propertyId !== undefined,
  });

export const useContract = (id: number | undefined) =>
  useQuery({
    queryKey: keys.contract(id ?? 0),
    queryFn: () => api.contract(id!),
    enabled: id !== undefined,
  });

export const useStatistics = (
  meterId: number,
  period: Period,
  start?: ISODate,
  end?: ISODate,
  enabled = true,
) =>
  useQuery({
    queryKey: keys.statistics(meterId, period, start, end),
    queryFn: () => api.statistics(meterId, period, start, end),
    enabled,
    placeholderData: (prev) => (prev && prev.meter_id === meterId ? prev : undefined),
  });

export const useOverview = (propertyId: number | undefined) =>
  useQuery({
    queryKey: keys.overview(propertyId ?? 0),
    queryFn: () => api.overview(propertyId!),
    enabled: propertyId !== undefined,
  });

export const useHeatmap = (meterId: number) =>
  useQuery({ queryKey: keys.heatmap(meterId), queryFn: () => api.heatmap(meterId) });

export const useExceptions = (propertyId: number | undefined) =>
  useQuery({
    queryKey: keys.exceptions(propertyId ?? 0),
    queryFn: () => api.exceptions(propertyId!),
    enabled: propertyId !== undefined,
  });

/** Anything that changes readings or meters invalidates statistics and meter summaries. */
export function useInvalidateMeterData() {
  const qc = useQueryClient();
  return () => {
    for (const queryKey of DERIVED) void qc.invalidateQueries({ queryKey });
    void qc.invalidateQueries({ queryKey: ["meters"] });
    void qc.invalidateQueries({ queryKey: ["meter"] });
    void qc.invalidateQueries({ queryKey: ["readings"] });
    // status changes move readings on/off the review list
    void qc.invalidateQueries({ queryKey: ["review"] });
  };
}

export function useReadingMutations(meterId: number) {
  const invalidate = useInvalidateMeterData();
  return {
    create: useMutation({
      mutationFn: (body: ReadingIn) => api.createReading(meterId, body),
      onSuccess: invalidate,
    }),
    update: useMutation({
      mutationFn: ({ id, body }: { id: number; body: ReadingPatch }) => api.updateReading(id, body),
      onSuccess: invalidate,
    }),
    remove: useMutation({ mutationFn: (id: number) => api.deleteReading(id), onSuccess: invalidate }),
  };
}

export function useMeterMutations() {
  const qc = useQueryClient();
  const invalidate = useInvalidateMeterData();
  return {
    create: useMutation({
      mutationFn: ({ propertyId, body }: { propertyId: number; body: MeterIn }) => api.createMeter(propertyId, body),
      onSuccess: invalidate,
    }),
    update: useMutation({
      mutationFn: ({ id, body }: { id: number; body: MeterPatch }) => api.updateMeter(id, body),
      onSuccess: invalidate,
    }),
    remove: useMutation({
      mutationFn: (id: number) => api.deleteMeter(id),
      onSuccess: (_data, id) => {
        // drop the deleted meter's own queries first so they don't refetch into a 404
        qc.removeQueries({ queryKey: keys.meter(id) });
        qc.removeQueries({ queryKey: keys.readings(id) });
        qc.removeQueries({ queryKey: keys.heatmap(id) });
        void qc.invalidateQueries({ queryKey: ["meters"] });
        for (const queryKey of DERIVED) void qc.invalidateQueries({ queryKey });
      },
    }),
  };
}

export function useContractMutations(propertyId: number | undefined) {
  const qc = useQueryClient();
  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: ["contracts"] });
    void qc.invalidateQueries({ queryKey: ["contract"] });
    for (const queryKey of DERIVED) void qc.invalidateQueries({ queryKey });
  };
  return {
    create: useMutation({
      mutationFn: (body: ContractIn) => api.createContract(propertyId!, body),
      onSuccess: invalidate,
    }),
    update: useMutation({
      mutationFn: ({ id, body }: { id: number; body: ContractIn }) => api.updateContract(id, body),
      onSuccess: invalidate,
    }),
    remove: useMutation({
      mutationFn: (id: number) => api.deleteContract(id),
      onSuccess: (_data, id) => {
        qc.removeQueries({ queryKey: keys.contract(id) });
        void qc.invalidateQueries({ queryKey: ["contracts"] });
        for (const queryKey of DERIVED) void qc.invalidateQueries({ queryKey });
      },
    }),
  };
}

export function usePropertyMutations() {
  const qc = useQueryClient();
  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: keys.properties });
    // currency or household data feed into the overview
    void qc.invalidateQueries({ queryKey: ["overview"] });
  };
  return {
    create: useMutation({
      mutationFn: (body: PropertyIn) => api.createProperty(body),
      onSuccess: (p) => {
        // make the new property selectable right away, before the refetch lands
        qc.setQueryData<PropertyOut[]>(keys.properties, (old) => [...(old ?? []).filter((o) => o.id !== p.id), p]);
        invalidate();
      },
    }),
    update: useMutation({
      mutationFn: ({ id, body }: { id: number; body: PropertyIn }) => api.updateProperty(id, body),
      onSuccess: invalidate,
    }),
    /** Deletes the property with everything in it (meters, readings, contracts, …). */
    remove: useMutation({
      mutationFn: (id: number) => api.deleteProperty(id),
      onSuccess: (_data, id) => {
        // drop it from the list right away so the selection falls back to another property
        qc.setQueryData<PropertyOut[]>(keys.properties, (old) => (old ?? []).filter((o) => o.id !== id));
        void qc.invalidateQueries({ queryKey: keys.properties });
        // everything below hangs off the property; refetches would 404 or show stale data
        void qc.invalidateQueries({ queryKey: ["meters"] });
        void qc.invalidateQueries({ queryKey: ["meter"] });
        void qc.invalidateQueries({ queryKey: ["readings"] });
        void qc.invalidateQueries({ queryKey: ["contracts"] });
        void qc.invalidateQueries({ queryKey: ["contract"] });
        void qc.invalidateQueries({ queryKey: ["review"] });
        for (const queryKey of DERIVED) void qc.invalidateQueries({ queryKey });
      },
    }),
  };
}

export function useExceptionMutations(propertyId: number) {
  const qc = useQueryClient();
  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: ["exceptions"] });
    // buckets carry the labels of overlapping exception periods
    void qc.invalidateQueries({ queryKey: ["statistics"] });
  };
  return {
    create: useMutation({
      mutationFn: (body: ExceptionIn) => api.createException(propertyId, body),
      onSuccess: invalidate,
    }),
    update: useMutation({
      mutationFn: ({ id, body }: { id: number; body: ExceptionIn }) => api.updateException(id, body),
      onSuccess: invalidate,
    }),
    remove: useMutation({ mutationFn: (id: number) => api.deleteException(id), onSuccess: invalidate }),
  };
}

// ---- Home Assistant ----

export const haKeys = {
  settings: ["ha", "settings"] as const,
  entities: (search: string, all: boolean, propertyId?: number) => ["ha", "entities", propertyId ?? 0, search, all] as const,
  connection: (propertyId: number) => ["ha", "connection", propertyId] as const,
  log: (meterId?: number) => ["ha", "log", meterId ?? 0] as const,
  sensors: (propertyId: number) => ["ha", "sensors", propertyId] as const,
  notifyTargets: ["ha", "notify-targets"] as const,
  review: (propertyId: number) => ["review", propertyId] as const,
};

export const useHaSettings = () => useQuery({ queryKey: haKeys.settings, queryFn: api.haSettings });

export const useNotifyTargets = (enabled = true) =>
  useQuery({ queryKey: haKeys.notifyTargets, queryFn: () => api.notifyTargets(), enabled, retry: false });

/** Which meter is due when; changes with every reading and meter. */
export const useReadingPlan = (propertyId: number | undefined) =>
  useQuery({ queryKey: ["reading-plan", propertyId ?? 0], queryFn: () => api.readingPlan(propertyId!), enabled: !!propertyId });

/** Sensors of the Home Assistant a property uses (without a property: the installation-wide one). */
export const useHaEntities = (search: string, all: boolean, enabled = true, propertyId?: number) =>
  useQuery({
    queryKey: haKeys.entities(search, all, propertyId),
    queryFn: () => api.haEntities(search, all, undefined, propertyId),
    enabled,
    // 409 = not connected: retrying won't help
    retry: false,
    placeholderData: (prev) => prev,
  });

export const useHaLog = (meterId?: number, enabled = true) =>
  useQuery({ queryKey: haKeys.log(meterId), queryFn: () => api.haLog(meterId), enabled });

export const useHaSensors = (propertyId: number | undefined, enabled = true) =>
  useQuery({
    queryKey: haKeys.sensors(propertyId ?? 0),
    queryFn: () => api.haSensors(propertyId!),
    enabled: enabled && propertyId !== undefined,
  });

export const useReviewList = (propertyId: number | undefined) =>
  useQuery({
    queryKey: haKeys.review(propertyId ?? 0),
    queryFn: () => api.reviewList(propertyId!),
    enabled: propertyId !== undefined,
  });

export function useHaMutations() {
  const qc = useQueryClient();
  const invalidate = useInvalidateMeterData();
  const afterSync = () => {
    invalidate();
    void qc.invalidateQueries({ queryKey: ["ha"] });
    void qc.invalidateQueries({ queryKey: ["review"] });
  };
  return {
    save: useMutation({
      mutationFn: api.updateHaSettings,
      onSuccess: (data) => {
        qc.setQueryData(haKeys.settings, data);
        void qc.invalidateQueries({ queryKey: ["ha", "entities"] });
        void qc.invalidateQueries({ queryKey: ["ha", "sensors"] });
      },
    }),
    test: useMutation({ mutationFn: api.haTest }),
    pull: useMutation({ mutationFn: (meterId?: number) => api.haPull(meterId ? { meter_id: meterId } : {}), onSuccess: afterSync, onError: afterSync }),
    push: useMutation({ mutationFn: api.haPush, onSuccess: () => void qc.invalidateQueries({ queryKey: ["ha"] }) }),
  };
}

/** Back-fill a meter from the long-term statistics of Home Assistant: preview, then import. */
export function useHaHistoryImport() {
  const qc = useQueryClient();
  const invalidate = useInvalidateMeterData();
  return {
    preview: useMutation({ mutationFn: api.haHistoryPreview }),
    commit: useMutation({
      mutationFn: api.haHistoryImport,
      onSuccess: () => {
        invalidate();
        void qc.invalidateQueries({ queryKey: ["review"] });
      },
    }),
  };
}

/** Confirm / reject / correct readings on the review list. */
export function useReviewMutations() {
  const qc = useQueryClient();
  const invalidate = useInvalidateMeterData();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: ReadingPatch }) => api.updateReading(id, body),
    onSuccess: () => {
      invalidate();
      void qc.invalidateQueries({ queryKey: ["review"] });
    },
  });
}

// ---- household setup & weather ----

export const useSetup = (propertyId: number | undefined) =>
  useQuery({
    queryKey: keys.setup(propertyId ?? 0),
    queryFn: () => api.setup(propertyId!),
    enabled: propertyId !== undefined,
  });

export const useWeather = (propertyId: number | undefined, period: "day" | "month", start?: ISODate, end?: ISODate, enabled = true) =>
  useQuery({
    queryKey: keys.weather(propertyId ?? 0, period, start, end),
    queryFn: () => api.weather(propertyId!, period, start, end),
    enabled: enabled && propertyId !== undefined,
    staleTime: 10 * 60_000,
    placeholderData: (prev) => prev,
  });

export const useForecastModels = (meterIds: number[]) =>
  useQueries({
    queries: meterIds.map((id) => ({ queryKey: keys.forecastModel(id), queryFn: () => api.forecastModel(id) })),
  });

/** Projected consumption of the year per meter with the saved setup. */
export const useSetupImpact = (propertyId: number | undefined) =>
  useQuery({
    queryKey: keys.setupImpact(propertyId ?? 0),
    queryFn: () => api.setupImpact(propertyId!),
    enabled: propertyId !== undefined,
  });

/** The same for an unsaved setup (pass an already debounced draft; null = off). */
export const useSetupPreview = (propertyId: number, setup: SetupV2 | null) =>
  useQuery({
    queryKey: ["setupPreview", propertyId, setup ? JSON.stringify(setup) : ""],
    queryFn: () => api.setupPreview(propertyId, setup!),
    enabled: setup !== null,
    staleTime: 5 * 60_000,
    retry: false,
    placeholderData: (prev) => prev,
  });

/** Calibrated household model of a meter (factors, quality, split of the year). */
export const useMeterModel = (meterId: number, enabled = true) =>
  useQuery({ queryKey: keys.meterModel(meterId), queryFn: () => api.meterModel(meterId), enabled, staleTime: 5 * 60_000 });

export const useTemperatureSensors = (enabled = true, propertyId?: number) =>
  useQuery({
    queryKey: ["ha", "entities", propertyId ?? 0, "temperature"],
    queryFn: () => api.haEntities("", false, "temperature", propertyId),
    enabled,
    retry: false,
  });

/** Setup, location and weather data change what statistics and forecasts say. */
export function useSetupMutations(propertyId: number) {
  const qc = useQueryClient();
  const store = (data: PropertySetupOut) => {
    qc.setQueryData(keys.setup(propertyId), data);
    for (const queryKey of DERIVED) void qc.invalidateQueries({ queryKey });
    void qc.invalidateQueries({ queryKey: ["weather"] });
  };
  return {
    save: useMutation({ mutationFn: (body: PropertySetupIn) => api.updateSetup(propertyId, body), onSuccess: store }),
    fromHa: useMutation({ mutationFn: () => api.locationFromHa(propertyId), onSuccess: store }),
    refreshSensors: useMutation({
      mutationFn: () => api.refreshConsumerSensors(propertyId),
      onSuccess: (out) => {
        qc.setQueryData<PropertySetupOut>(keys.setup(propertyId), out.setup);
        for (const queryKey of DERIVED) void qc.invalidateQueries({ queryKey });
      },
    }),
    refresh: useMutation({
      mutationFn: () => api.refreshWeather(propertyId),
      onSuccess: () => {
        void qc.invalidateQueries({ queryKey: keys.setup(propertyId) });
        void qc.invalidateQueries({ queryKey: ["weather"] });
        for (const queryKey of DERIVED) void qc.invalidateQueries({ queryKey });
      },
    }),
  };
}

// ---- setup assistant ----

export const onboardingKey = ["onboarding"] as const;

export const useOnboarding = () => useQuery({ queryKey: onboardingKey, queryFn: api.onboarding, retry: false });

export function useOnboardingMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: OnboardingIn) => api.updateOnboarding(body),
    onSuccess: (data) => qc.setQueryData(onboardingKey, data),
  });
}

// ---- Home Assistant per property ----

/** Which Home Assistant a property uses: the installation-wide one, its own instance or none. */
export const useHaConnection = (propertyId: number | undefined) =>
  useQuery({
    queryKey: haKeys.connection(propertyId ?? 0),
    queryFn: () => api.haConnection(propertyId!),
    enabled: propertyId !== undefined,
  });

export function useHaConnectionMutations(propertyId: number) {
  const qc = useQueryClient();
  return {
    save: useMutation({
      mutationFn: (body: PropertyHaConnectionIn) => api.updateHaConnection(propertyId, body),
      onSuccess: (data) => {
        qc.setQueryData(haKeys.connection(propertyId), data);
        // another instance has other sensors
        void qc.invalidateQueries({ queryKey: ["ha", "entities"] });
        void qc.invalidateQueries({ queryKey: ["ha", "sensors"] });
      },
    }),
    test: useMutation({ mutationFn: () => api.haTest(propertyId) }),
  };
}

/** Country profiles: usual tax rates, units and contract fields per country. They only change with a new version. */
export const useCountries = () =>
  useQuery({ queryKey: keys.countries, queryFn: api.countries, staleTime: Infinity, gcTime: Infinity });
