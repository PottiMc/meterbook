import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { useProperties } from "../api/hooks";
import type { PropertyOut } from "../api/types";
import { setRegion } from "../i18n";

const STORAGE_KEY = "meterbook.property";

interface PropertyContextValue {
  properties: PropertyOut[];
  current: PropertyOut | undefined;
  isLoading: boolean;
  error: unknown;
  select: (id: number) => void;
}

const PropertyContext = createContext<PropertyContextValue | null>(null);

function readStored(): number | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? Number(raw) : null;
  } catch {
    return null;
  }
}

export function PropertyProvider({ children }: { children: ReactNode }) {
  const { data, isLoading, error } = useProperties();
  const [selected, setSelected] = useState<number | null>(readStored);

  const select = useCallback((id: number) => {
    setSelected(id);
    try {
      localStorage.setItem(STORAGE_KEY, String(id));
    } catch {
      /* storage unavailable */
    }
  }, []);

  const value = useMemo<PropertyContextValue>(() => {
    const properties = data ?? [];
    const current = properties.find((p) => p.id === selected) ?? properties[0];
    // numbers and dates follow the property's country (en-US, de-CH …); set before the children render
    setRegion(current?.country);
    return { properties, current, isLoading, error, select };
  }, [data, selected, isLoading, error, select]);

  return <PropertyContext.Provider value={value}>{children}</PropertyContext.Provider>;
}

export function useCurrentProperty(): PropertyContextValue {
  const ctx = useContext(PropertyContext);
  if (!ctx) throw new Error("useCurrentProperty outside PropertyProvider");
  return ctx;
}
