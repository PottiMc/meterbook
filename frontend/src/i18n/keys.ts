// Translation keys, derived from the German source files (locales/de/*.json).
// A new namespace = a new JSON file in every locales/<lang>/ folder plus one line here.

import type commonNS from "./locales/de/common.json";
import type langNS from "./locales/de/lang.json";
import type msgNS from "./locales/de/msg.json";
import type appNS from "./locales/de/app.json";
import type overviewNS from "./locales/de/overview.json";
import type reviewNS from "./locales/de/review.json";
import type meterNS from "./locales/de/meter.json";
import type contractsNS from "./locales/de/contracts.json";
import type propertyNS from "./locales/de/property.json";
import type settingsNS from "./locales/de/settings.json";
import type importNS from "./locales/de/import.json";
import type householdNS from "./locales/de/household.json";
import type setupNS from "./locales/de/setup.json";
import type haconnNS from "./locales/de/haconn.json";
import type backupNS from "./locales/de/backup.json";

interface Namespaces {
  common: typeof commonNS;
  lang: typeof langNS;
  msg: typeof msgNS;
  app: typeof appNS;
  overview: typeof overviewNS;
  review: typeof reviewNS;
  meter: typeof meterNS;
  contracts: typeof contractsNS;
  property: typeof propertyNS;
  settings: typeof settingsNS;
  import: typeof importNS;
  household: typeof householdNS;
  setup: typeof setupNS;
  haconn: typeof haconnNS;
  backup: typeof backupNS;
}

/** "<namespace>.<key>" for every key of the German source. */
export type TKey = { [N in keyof Namespaces]: `${N}.${keyof Namespaces[N] & string}` }[keyof Namespaces];
