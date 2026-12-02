import type { ReactNode } from "react";

// Hand-drawn 24×24 stroke icons (no icon library, ~6 kB for the whole set).
// One stroke width (1.8) everywhere; sizes in use: 14 · 16 · 18 · 20 · 24 (+ badges).
const PATHS: Record<string, ReactNode> = {
  // ---- meter kinds ----
  electricity: <path d="M13 2 5 13.5h6L10 22l8.5-12H12.5L13 2Z" />,
  electricity_feed_in: (
    <>
      <circle cx="12" cy="9" r="3.5" />
      <path d="M12 1.5v2M12 14.5v2M4.5 9h2M17.5 9h2M6.7 3.7l1.4 1.4M15.9 12.9l1.4 1.4M6.7 14.3l1.4-1.4M15.9 5.1l1.4-1.4" />
      <path d="M8 22h8M12 18.5V22" />
    </>
  ),
  heat_pump: (
    <>
      <rect x="2.5" y="4.5" width="19" height="13" rx="2.5" />
      <circle cx="9" cy="11" r="3.6" />
      <path d="M9 7.4v7.2M5.4 11h7.2" />
      <path d="M15.5 8.5h3M15.5 11h3M15.5 13.5h3M6 20.5h12" />
    </>
  ),
  water_cold: <path d="M12 2.5S5.5 10 5.5 14.5a6.5 6.5 0 0 0 13 0C18.5 10 12 2.5 12 2.5Z" />,
  water_hot: (
    <>
      <path d="M10 4.5S4.5 10.5 4.5 14.5a5.5 5.5 0 0 0 11 0C15.5 10.5 10 4.5 10 4.5Z" />
      <path d="M18 3c1 1.2-.8 2.3 0 3.6M21 3c1 1.2-.8 2.3 0 3.6" />
    </>
  ),
  gas: (
    <path d="M12 22c4 0 6.5-2.6 6.5-6.3 0-4.2-3.2-6.4-4.4-10.7-1.9 1.6-2.7 3.7-2.6 5.6-1.3-.7-2-2-2.2-3.4C7.1 9.1 5.5 11.8 5.5 15.7 5.5 19.4 8 22 12 22Zm0 0c-1.6 0-2.7-1.1-2.7-2.7 0-1.8 1.6-2.7 2.7-4.6 1.1 1.9 2.7 2.8 2.7 4.6 0 1.6-1.1 2.7-2.7 2.7Z" />
  ),
  heat: (
    <>
      <path d="M10 14.8V4.5a2 2 0 0 1 4 0v10.3a4 4 0 1 1-4 0Z" />
      <path d="M12 9v8" />
    </>
  ),
  oil: (
    <>
      <path d="M6 3.5h12M6 20.5h12" />
      <rect x="6.5" y="3.5" width="11" height="17" rx="1.5" />
      <path d="M6.5 9h11M6.5 15h11" />
    </>
  ),
  other: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 12 16 8M12 5.5v1.5M5.5 12H7M17 12h1.5" />
      <circle cx="12" cy="12" r="1" />
    </>
  ),

  // ---- navigation ----
  home: (
    <>
      <path d="M3.5 10.5 12 3.5l8.5 7" />
      <path d="M5.5 9v11.5h13V9" />
      <path d="M10 20.5v-6h4v6" />
    </>
  ),
  dashboard: (
    <>
      <rect x="3.5" y="3.5" width="7" height="9" rx="1.8" />
      <rect x="13.5" y="3.5" width="7" height="5" rx="1.8" />
      <rect x="13.5" y="11.5" width="7" height="9" rx="1.8" />
      <rect x="3.5" y="15.5" width="7" height="5" rx="1.8" />
    </>
  ),
  contract: (
    <>
      <path d="M6 2.5h8.5l4 4v15H6Z" />
      <path d="M14 2.5v4.5h4.5M9 11h6.5M9 14.5h6.5M9 18h4" />
    </>
  ),
  upload: (
    <>
      <path d="M12 15.5v-12M7 8l5-5 5 5" />
      <path d="M4 14.5v5a1.5 1.5 0 0 0 1.5 1.5h13a1.5 1.5 0 0 0 1.5-1.5v-5" />
    </>
  ),
  download: (
    <>
      <path d="M12 3.5v12M7 10.5l5 5 5-5" />
      <path d="M4 14.5v5a1.5 1.5 0 0 0 1.5 1.5h13a1.5 1.5 0 0 0 1.5-1.5v-5" />
    </>
  ),
  building: (
    <>
      <path d="M4 21V8.5L12 3l8 5.5V21" />
      <path d="M2.5 21h19M9 21v-5h6v5M8.5 11h1.5M14 11h1.5" />
    </>
  ),
  settings: (
    <>
      <path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2Z" />
      <circle cx="12" cy="12" r="3" />
    </>
  ),
  sliders: (
    <>
      <path d="M4 7h9M17 7h3M4 17h3M11 17h9" />
      <circle cx="15" cy="7" r="2.2" />
      <circle cx="9" cy="17" r="2.2" />
    </>
  ),
  review: (
    <>
      <rect x="8" y="2.5" width="8" height="4" rx="1.2" />
      <path d="M16 4.5h1.5a2 2 0 0 1 2 2V19.5a2 2 0 0 1-2 2h-11a2 2 0 0 1-2-2V6.5a2 2 0 0 1 2-2H8" />
      <path d="m9 14 2.2 2.2L15.5 12" />
    </>
  ),
  chart: <path d="M4 20.5h16M7 17v-5M12 17V7M17 17v-8" />,
  list: <path d="M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01" />,
  link: (
    <>
      <path d="M10 14a4 4 0 0 0 5.7.3l3-3a4 4 0 0 0-5.7-5.6l-1.2 1.1" />
      <path d="M14 10a4 4 0 0 0-5.7-.3l-3 3a4 4 0 0 0 5.7 5.6l1.1-1.1" />
    </>
  ),
  external: (
    <>
      <path d="M14 4h6v6M20 4l-9 9" />
      <path d="M18 14v4.5a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 4 18.5v-11A1.5 1.5 0 0 1 5.5 6H10" />
    </>
  ),
  grid: (
    <>
      <rect x="3.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="3.5" y="13.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="13.5" width="7" height="7" rx="1.5" />
    </>
  ),

  // ---- money & figures ----
  euro: (
    <>
      <path d="M17.5 6.2A7 7 0 1 0 17.5 17.8" />
      <path d="M4 10h9M4 14h9" />
    </>
  ),
  coins: (
    <>
      <ellipse cx="9" cy="7" rx="5.5" ry="2.5" />
      <path d="M3.5 7v4c0 1.4 2.5 2.5 5.5 2.5s5.5-1.1 5.5-2.5V7" />
      <path d="M9.5 15.4c.9 1.2 3.1 2.1 5.5 2.1 3 0 5.5-1.1 5.5-2.5v-4c0-1.2-1.8-2.2-4.3-2.4" />
      <path d="M3.5 11v4c0 1.4 2.5 2.5 5.5 2.5" />
    </>
  ),
  wallet: (
    <>
      <path d="M17.5 7.5V5.5A1.5 1.5 0 0 0 16 4H6a2.5 2.5 0 0 0-2.5 2.5" />
      <rect x="3.5" y="7.5" width="17" height="13" rx="2.5" />
      <path d="M20.5 11.5h-4a2 2 0 0 0 0 4h4" />
    </>
  ),
  receipt: (
    <>
      <path d="M5.5 2.5h13v19l-2.2-1.4-2.1 1.4-2.2-1.4-2.2 1.4-2.1-1.4-2.2 1.4Z" />
      <path d="M9 8h6M9 11.5h6M9 15h3.5" />
    </>
  ),
  gift: (
    <>
      <rect x="3.5" y="8" width="17" height="4" rx="1" />
      <path d="M5 12v8.5h14V12M12 8v12.5" />
      <path d="M12 8S10.6 3.6 8 4.6C6.4 5.2 7.2 8 12 8Zm0 0s1.4-4.4 4-3.4c1.6.6.8 3.4-4 3.4Z" />
    </>
  ),
  gauge: (
    <>
      <path d="M3.8 18a9 9 0 1 1 16.4 0" />
      <path d="m12 14 4.5-4.5M12 14h.01" />
    </>
  ),
  forecast: (
    <>
      <path d="M3 18.5 8.5 13l3.5 3L17 11" />
      <path d="M17 11l4-4" strokeDasharray="2 2.4" />
      <path d="M16.5 7H21v4.5" />
    </>
  ),
  trendUp: <path d="M3 17l6-6 4 4 8-8M15 7h6v6" />,
  trendDown: <path d="M3 7l6 6 4-4 8 8M15 17h6v-6" />,
  refund: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7.5v9M8 12.5l4 4 4-4" />
    </>
  ),
  payment: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 16.5v-9M8 11.5l4-4 4 4" />
    </>
  ),
  calendar: (
    <>
      <rect x="3.5" y="5" width="17" height="15.5" rx="2.2" />
      <path d="M3.5 10h17M8 3v4M16 3v4" />
    </>
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5l3.2 2" />
    </>
  ),
  history: (
    <>
      <path d="M3.5 12a8.5 8.5 0 1 0 2.6-6.1L3.5 8.5" />
      <path d="M3.5 3.5v5h5M12 7.5V12l3 2" />
    </>
  ),
  ruler: (
    <>
      <rect x="2.5" y="7.5" width="19" height="9" rx="1.8" />
      <path d="M6.5 7.5V11M10 7.5v2M13.5 7.5V11M17 7.5v2" />
    </>
  ),

  // ---- Home Assistant & sync ----
  ha: (
    <>
      <path d="M3.5 11 12 3.5l8.5 7.5v8.5a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1Z" />
      <path d="M12 20.5v-9M12 13.5 9.2 10.7M12 16l2.8-2.8" />
      <circle cx="12" cy="10.2" r="1.3" />
      <circle cx="8.4" cy="9.9" r="1.2" />
      <circle cx="15.6" cy="12.4" r="1.2" />
    </>
  ),
  sensor: (
    <>
      <circle cx="12" cy="12" r="1.8" />
      <path d="M8.5 8.5a5 5 0 0 0 0 7M15.5 8.5a5 5 0 0 1 0 7M5.6 5.6a9 9 0 0 0 0 12.8M18.4 5.6a9 9 0 0 1 0 12.8" />
    </>
  ),
  plug: (
    <>
      <path d="M9 2.5v5M15 2.5v5" />
      <path d="M6.5 7.5h11v3a5.5 5.5 0 0 1-11 0Z" />
      <path d="M12 16v5.5" />
    </>
  ),
  pull: (
    <>
      <path d="M12 11.5v9M8.5 17l3.5 3.5 3.5-3.5" />
      <path d="M19.5 16.4A4.5 4.5 0 0 0 17.5 8h-1.2A6.8 6.8 0 1 0 4.5 14.6" />
    </>
  ),
  send: <path d="M21 3 10.5 13.5M21 3l-6.5 18-4-7.5-7.5-4Z" />,
  bell: (
    <>
      <path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15Z" />
      <path d="M10 21a2.2 2.2 0 0 0 4 0" />
    </>
  ),
  refresh: (
    <>
      <path d="M20 11a8 8 0 0 0-14.6-4.5L4 8M4 3.5V8h4.5" />
      <path d="M4 13a8 8 0 0 0 14.6 4.5L20 16M20 20.5V16h-4.5" />
    </>
  ),
  key: (
    <>
      <circle cx="7.5" cy="15.5" r="4.5" />
      <path d="M10.7 12.3 20 3M16.5 6.5l3 3M14 9l2 2" />
    </>
  ),
  lock: (
    <>
      <rect x="4.5" y="10.5" width="15" height="10.5" rx="2" />
      <path d="M8 10.5V7.5a4 4 0 0 1 8 0v3" />
    </>
  ),
  search: (
    <>
      <circle cx="11" cy="11" r="7" />
      <path d="m20.5 20.5-4.5-4.5" />
    </>
  ),
  eye: (
    <>
      <path d="M2.5 12S6 5 12 5s9.5 7 9.5 7-3.5 7-9.5 7S2.5 12 2.5 12Z" />
      <circle cx="12" cy="12" r="3" />
    </>
  ),

  // ---- files ----
  file: (
    <>
      <path d="M6 2.5h8.5l4 4v15H6Z" />
      <path d="M14 2.5v4.5h4.5" />
    </>
  ),
  fileJson: (
    <>
      <path d="M6 2.5h8.5l4 4v15H6Z" />
      <path d="M14 2.5v4.5h4.5" />
      <path d="M10.5 11c-1.2 0-1.2.8-1.2 1.6s-.6 1.4-1.2 1.4c.6 0 1.2.5 1.2 1.4s0 1.6 1.2 1.6M13.5 11c1.2 0 1.2.8 1.2 1.6s.6 1.4 1.2 1.4c-.6 0-1.2.5-1.2 1.4s0 1.6-1.2 1.6" />
    </>
  ),
  fileCsv: (
    <>
      <path d="M6 2.5h8.5l4 4v15H6Z" />
      <path d="M14 2.5v4.5h4.5" />
      <path d="M8.5 11.5h7v6.5h-7ZM8.5 14.7h7M12 11.5V18" />
    </>
  ),
  columns: (
    <>
      <rect x="3" y="4.5" width="18" height="15" rx="2" />
      <path d="M3 9h18M9 4.5v15M15 4.5v15" />
    </>
  ),
  layers: (
    <>
      <path d="m12 3 9 4.8-9 4.8-9-4.8Z" />
      <path d="m3 12 9 4.8 9-4.8M3 16.2 12 21l9-4.8" />
    </>
  ),
  sparkles: (
    <>
      <path d="M11 3.5 12.7 8l4.5 1.7-4.5 1.7L11 16l-1.7-4.6-4.5-1.7L9.3 8Z" />
      <path d="M18.5 14.5l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8Z" />
    </>
  ),
  smile: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M8.3 14.2s1.4 2.3 3.7 2.3 3.7-2.3 3.7-2.3M9 9.5v.6M15 9.5v.6" />
    </>
  ),
  inbox: (
    <>
      <path d="M3.5 13.5 6 5h12l2.5 8.5v5.5a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 19Z" />
      <path d="M3.5 13.5H8.5l1.2 2.5h4.6l1.2-2.5h5" />
    </>
  ),

  // ---- status ----
  info: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 11v5.5M12 7.8v.2" />
    </>
  ),
  checkCircle: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="m8 12.5 2.8 2.8L16 9.8" />
    </>
  ),
  xCircle: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="m9 9 6 6M15 9l-6 6" />
    </>
  ),
  minusCircle: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M8 12h8" />
    </>
  ),
  alertCircle: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7.5v5.5M12 16.3v.2" />
    </>
  ),
  plusCircle: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 8v8M8 12h8" />
    </>
  ),

  // ---- actions ----
  up: <path d="M12 19V5M6 11l6-6 6 6" />,
  down: <path d="M12 5v14M6 13l6 6 6-6" />,
  arrowRight: <path d="M5 12h14M13 6l6 6-6 6" />,
  chevron: <path d="m9 6 6 6-6 6" />,
  chevronDown: <path d="m6 9 6 6 6-6" />,
  back: <path d="m15 6-6 6 6 6" />,
  plus: <path d="M12 5v14M5 12h14" />,
  edit: <path d="M4 20h4L19 9l-4-4L4 16v4ZM13.5 6.5l4 4" />,
  trash: <path d="M4.5 6.5h15M9.5 6.5V4h5v2.5M6.5 6.5l1 14h9l1-14M10 10.5v6M14 10.5v6" />,
  copy: (
    <>
      <rect x="8.5" y="8.5" width="12" height="12" rx="2" />
      <path d="M15.5 8.5V5a1.5 1.5 0 0 0-1.5-1.5H5A1.5 1.5 0 0 0 3.5 5v9A1.5 1.5 0 0 0 5 15.5h3.5" />
    </>
  ),
  check: <path d="m5 12.5 4.5 4.5L19 7.5" />,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  flag: <path d="M5 21V4M5 4.5h11.5l-2.5 4 2.5 4H5" />,
  warning: (
    <>
      <path d="M12 3.5 2.5 20h19L12 3.5Z" />
      <path d="M12 10v4.5M12 17.2v.3" />
    </>
  ),
  more: (
    <>
      <circle cx="5.5" cy="12" r="1.3" />
      <circle cx="12" cy="12" r="1.3" />
      <circle cx="18.5" cy="12" r="1.3" />
    </>
  ),
  apps: (
    <>
      <rect x="4" y="4" width="6.5" height="6.5" rx="2" />
      <rect x="13.5" y="4" width="6.5" height="6.5" rx="2" />
      <rect x="4" y="13.5" width="6.5" height="6.5" rx="2" />
      <rect x="13.5" y="13.5" width="6.5" height="6.5" rx="2" />
    </>
  ),
  // ---- household & weather ----
  sun: (
    <>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" />
    </>
  ),
  thermometer: (
    <>
      <path d="M10 14.8V4.5a2 2 0 0 1 4 0v10.3a4 4 0 1 1-4 0Z" />
      <path d="M12 9v8" />
    </>
  ),
  car: (
    <>
      <path d="M4 16.5V12l2-5h12l2 5v4.5M4 16.5h16M4 12h16" />
      <path d="M5.5 16.5V19h3v-2.5M15.5 16.5V19h3v-2.5" />
      <circle cx="7.5" cy="14.2" r=".6" />
      <circle cx="16.5" cy="14.2" r=".6" />
    </>
  ),
  pool: (
    <>
      <path d="M2.5 17c1.6 0 1.6 1.2 3.2 1.2S7.3 17 8.9 17s1.6 1.2 3.1 1.2 1.6-1.2 3.2-1.2 1.6 1.2 3.2 1.2 1.6-1.2 3.1-1.2" />
      <path d="M8 14V5.5a2 2 0 0 1 3.5-1.3M15.5 14V5.5a2 2 0 0 1 3.5-1.3M8 8.5h7.5M8 12h7.5" />
    </>
  ),
  snowflake: (
    <path d="M12 2.5v19M3.8 7.2l16.4 9.6M3.8 16.8l16.4-9.6M9.5 4l2.5 2 2.5-2M9.5 20l2.5-2 2.5 2M4 10.5l3-.8-.8-3M20 13.5l-3 .8.8 3M4 13.5l3 .8-.8 3M20 10.5l-3-.8.8-3" />
  ),
  battery: (
    <>
      <rect x="6.5" y="4" width="11" height="17" rx="2" />
      <path d="M10 2.5h4M9.5 15h5M9.5 11.5h5" />
    </>
  ),
  mapPin: (
    <>
      <path d="M12 21.5s-7-6.2-7-12a7 7 0 0 1 14 0c0 5.8-7 12-7 12Z" />
      <circle cx="12" cy="9.5" r="2.5" />
    </>
  ),
  radiator: (
    <>
      <path d="M4 19.5h16M6 19.5V6.5M10 19.5V6.5M14 19.5V6.5M18 19.5V6.5" />
      <path d="M4 9h16M4 16h16" />
    </>
  ),
  logs: (
    <>
      <circle cx="7" cy="16.5" r="3" />
      <circle cx="17" cy="16.5" r="3" />
      <circle cx="12" cy="9" r="3" />
      <path d="M7 16.5h.01M17 16.5h.01M12 9h.01" />
    </>
  ),
  shower: (
    <>
      <path d="M4 20V7a3.5 3.5 0 0 1 7 0v.5" />
      <path d="M7.5 10.5a4 4 0 0 1 7 0Z" />
      <path d="M9 14v1M12 14v1.5M15 14v1M10.5 17.5v1M13.5 17.5v1" />
    </>
  ),
  boiler: (
    <>
      <rect x="6" y="2.5" width="12" height="16" rx="3" />
      <path d="M9.5 21.5v-3M14.5 21.5v-3M12 7.5l-1.5 3h3L12 13.5" />
    </>
  ),
  // ---- household & technology ----
  leaf: (
    <>
      <path d="M5 19c0-8 5-13.5 14.5-14-.3 9.5-5.8 14.5-13.5 14" />
      <path d="M5 19c2.5-4 5.5-7 9-9" />
    </>
  ),
  wind: <path d="M3 8.5h10.5a2.5 2.5 0 1 0-2.5-2.5M3 12.5h15a3 3 0 1 1-3 3M3 16.5h7" />,
  drop: <path d="M12 3.5s6 6.3 6 10.7a6 6 0 0 1-12 0C6 9.8 12 3.5 12 3.5Z" />,
  users: (
    <>
      <circle cx="9" cy="8" r="3.2" />
      <path d="M3.5 19.5c.4-3.3 2.6-5.3 5.5-5.3s5.1 2 5.5 5.3" />
      <path d="M15.5 4.9a3.2 3.2 0 0 1 0 6.2M17.5 14.6c1.8.6 2.8 2.3 3 4.9" />
    </>
  ),
  compass: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="m15.5 8.5-2 5-5 2 2-5Z" />
    </>
  ),
  fan: (
    <>
      <rect x="3" y="5" width="18" height="9" rx="2.5" />
      <path d="M6.5 11h11M8 17.5c0 1.2.8 2 2 2M12 17v3M16 17.5c0 1.2-.8 2-2 2" />
    </>
  ),
  solarPanel: (
    <>
      <path d="M3.5 15.5 6 5.5h12l2.5 10Z" />
      <path d="M4.7 10.5h14.6M10 5.5l-1 10M14 5.5l1 10M12 15.5v5M8.5 20.5h7" />
    </>
  ),
  cloud: <path d="M7 18.5a4.5 4.5 0 0 1-.4-9 6 6 0 0 1 11.4 1.5 3.8 3.8 0 0 1-.5 7.5Z" />,
  bars: (
    <>
      <path d="M4 20h16" />
      <rect x="5.5" y="11" width="3" height="6.5" rx="1" />
      <rect x="10.5" y="6" width="3" height="11.5" rx="1" />
      <rect x="15.5" y="9" width="3" height="8.5" rx="1" />
    </>
  ),
  globe: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M3.5 12h17M12 3.5c2.3 2.4 3.4 5.2 3.4 8.5s-1.1 6.1-3.4 8.5c-2.3-2.4-3.4-5.2-3.4-8.5s1.1-6.1 3.4-8.5Z" />
    </>
  ),
};

export function Icon({ name, size = 20, className }: { name: string; size?: number; className?: string }) {
  return (
    <svg
      className={className ? `icon ${className}` : "icon"}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {PATHS[name] ?? PATHS.other}
    </svg>
  );
}

/** Kind icon in a soft, rounded badge tinted with the kind colour (identity colour of the meter). */
export function KindBadge({ kind, color, size = 40, icon }: { kind: string; color: string; size?: number; icon?: string }) {
  return (
    <span className="kind-badge" style={{ width: size, height: size, ["--kind" as string]: color }}>
      <Icon name={icon ?? kind} size={Math.round(size * 0.52)} />
    </span>
  );
}

/** Generic icon in a tinted circle (stat rows, section headers, empty states). */
export function IconBadge({ name, tone = "primary", size = 32 }: { name: string; tone?: string; size?: number }) {
  return (
    <span className={`icon-badge tone-${tone}`} style={{ width: size, height: size }}>
      <Icon name={name} size={Math.round(size * 0.55)} />
    </span>
  );
}
