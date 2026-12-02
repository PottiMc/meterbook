// Mirror of backend/src/meterbook/ha/units.py: which sensor units can be converted to a
// meter unit. The server converts (or rejects) every pulled value itself; this is only
// for warnings in the sensor picker.

const GROUPS: Record<string, Record<string, number>> = {
  energy: { wh: 0.001, kwh: 1, mwh: 1000, gwh: 1_000_000, mj: 1 / 3.6, gj: 1000 / 3.6 },
  volume: { l: 0.001, liter: 0.001, litre: 0.001, "m³": 1, m3: 1, "ft³": 0.0283168, ccf: 2.83168 },
};

function normalize(unit: string | null | undefined): string {
  return (unit ?? "").trim().toLowerCase().replace("^3", "³");
}

function group(unit: string): [string, number] | null {
  for (const [name, units] of Object.entries(GROUPS)) {
    if (unit in units) return [name, units[unit]!];
  }
  return null;
}

/** Converted value, or null when the units are not compatible (same as the backend). */
export function convertUnit(value: number, from: string | null | undefined, to: string | null | undefined): number | null {
  const src = normalize(from);
  const dst = normalize(to);
  if (src === dst) return value;
  const a = group(src);
  const b = group(dst);
  if (!a || !b || a[0] !== b[0]) return null;
  return (value * a[1]) / b[1];
}

export type UnitCheck = { ok: true; same: boolean; factor: number } | { ok: false };

export function checkUnits(sensorUnit: string | null | undefined, meterUnit: string | null | undefined): UnitCheck {
  const f = convertUnit(1, sensorUnit, meterUnit);
  if (f === null) return { ok: false };
  return { ok: true, same: normalize(sensorUnit) === normalize(meterUnit), factor: f };
}

/** Icon for a Home Assistant device class. */
export function deviceClassIcon(deviceClass: string | null | undefined): string {
  switch (deviceClass) {
    case "energy":
      return "electricity";
    case "water":
      return "water_cold";
    case "gas":
      return "gas";
    case "volume":
    case "volume_storage":
      return "oil";
    case "monetary":
      return "coins";
    default:
      return "sensor";
  }
}
