# Meterbook frontend

Vite + React 18 + TypeScript (strict), React Router, TanStack Query. Charts are inline SVG (no
charting library). Plain CSS (`src/styles/`, see below), light/dark via `prefers-color-scheme`,
mobile first (bottom tab bar; left sidebar from 900 px). Font: Inter Variable, bundled via
`@fontsource-variable/inter` (no CDN, so it works offline and behind Home Assistant ingress).

## Commands

```sh
pnpm install
pnpm dev          # http://localhost:5173, proxies /api to http://127.0.0.1:8000
pnpm typecheck    # tsc --noEmit
pnpm i18n:check   # translations: same keys and arguments in every language
pnpm build        # type-check + production build into dist/
pnpm preview      # serve dist/ locally
```

Start the backend first (from `backend/`):

```sh
METERBOOK_DATA_DIR=/some/dir uv run uvicorn --factory meterbook.main:create_app --port 8000
```

To point the dev server at a backend on another port, set `METERBOOK_BACKEND`, e.g.
`METERBOOK_BACKEND=http://127.0.0.1:8001 pnpm dev`.

In production the backend serves `frontend/dist` itself; no separate web server is needed.

## Layout

- `src/api/` – typed client (`types.ts` mirrors the backend schemas in
  `backend/src/meterbook/schemas.py` and the routers), TanStack Query hooks.
- `src/pages/`
  - `Overview` – property name as title, hero card with the energy costs (real meters only: no
    submeters, virtual meters or feed-in), one slim card per active meter (kind icon, amount · costs,
    sparkline this year vs. last year, trend chip), submeters as collapsible rows inside the parent
    card (open state in localStorage), retired meters behind an expander, floating "read meters"
    button → `components/ReadingSheet` (all meters, one date, save all).
  - `meter/` – `MeterDetail` (route `/meters/:id`, meter chips, ⋯ menu) with `Analysis` (week ·
    month · year · contract, day and custom range in the overflow menu; month comparison chart,
    advance payment tiles, cost breakdown, heatmap, period list) and the sub pages for readings
    (`ReadingsTab`) and settings (`SettingsTab`, incl. the Home Assistant sensor picker);
    `MeterCreateForm` and the shared pieces in `MeterFields.tsx`. `/analysis`
    (`AnalysisRedirect`) opens the last meter.
  - `Contracts` (current contract as a card with term progress and cancellation reminder) /
    `ContractForm` (full-screen sheet).
  - `More` (the "More" tab), `PropertyPage` (property and its meters), `ExceptionsPage` (+
    `property/Exceptions.tsx`: exception periods such as holidays or a burst pipe).
  - The household page (route `/household`, + `household/`: consumer sections, weather, impact of
    changes on the forecast).
  - `setup/` – setup assistant (route `/setup`): shown on first start, can be reopened from the
    settings; every step saves on "Next".
  - `Import` – two sources as tabs: EHW+ (JSON) and `CsvImport` (template download, preview per
    meter, commit; can create the first property).
  - `HomeAssistant` – connection (Home Assistant app / URL + write-only token, per property), test, daily pull,
    push of sensors with preview, sync log.
  - `Settings` – language, currency, setup assistant.
  - `Review` – review list: suspicious pulled values (status `review`) to confirm, correct or
    reject.
- `src/components/` – `Layout.tsx` (tab bar, sidebar, property switcher sheet), `Sheet.tsx` (bottom
  sheet / dialog on a native `<dialog>`, plus the ⋯ `Menu`), `Icon.tsx` (hand-drawn 24×24 stroke
  icons, one stroke width, no icon library), `ui.tsx`, charts: `MonthCompareChart.tsx`,
  `PeriodBars.tsx`, `Sparkline.tsx`, `TemperatureChart.tsx` (shared helpers in `charts.tsx`),
  `Heatmap.tsx`, `ConsumerBreakdown.tsx`, `ReadingSheet.tsx`, `HaSensorPicker.tsx`,
  `PropertyHaCard.tsx`, `SyncLog.tsx`, `Language.tsx`.
- `src/lib/` – locale-aware formatting, meter kind metadata, contract helpers, property selection,
  household setup helpers, `formula.ts`, `url.ts`, `useMedia.ts` (media query + localStorage flag),
  `base.ts` (path prefix, see below), `haUnits.ts` (mirror of `backend/src/meterbook/ha/units.py`
  for unit warnings in the sensor picker).
- `src/i18n/` – translations, see below.
- `public/` – PWA manifest and SVG icons (all paths relative).

Old German route names (e.g. from bookmarks or Home Assistant panel links) redirect to the English
routes. All charts are inline SVG measured to their container (crisp text, no library). Rarely used
pages (property, exceptions, household, import, review, Home Assistant, settings, setup assistant,
contract form) are lazy-loaded chunks.

## Translations

- All UI texts live in `src/i18n/locales/<lang>/<namespace>.json`; never hard-code text in
  components. Keys are `<namespace>.<key>`, used via `t("namespace.key", params)`.
- German (`de`) is the source language; `src/i18n/keys.ts` derives the key type from it, so a
  missing German key is a type error.
- Values are ICU-like templates (`{name}`, `{n, plural, one {…} other {…}}`), see `src/i18n/icu.ts`.
- German and English are written by the project (`REVIEWED_LANGS` in `src/i18n/state.ts`); the
  other languages are AI translations and the app shows a notice for them.
- Every language must have exactly the keys of German. `pnpm i18n:check` checks keys, ICU
  arguments and list lengths. A new key therefore goes into every language file.
- Each language is a lazy chunk; only the active language is downloaded.
- Backend messages carry a stable code plus parameters (namespace `msg`), so they are translated in
  the frontend as well.

## Styles and design tokens

`src/styles/index.css` imports, in this order (later files may refine earlier ones):

- `tokens.css` – the design tokens: type scale (`--fs-*`, `--fw-*`), 4-px spacing (`--sp-*`), radii
  (`--r-*`), motion (`--dur-*`, `--ease*`), elevation (`--shadow-1…4`), colour roles (warm neutral
  surfaces `--bg`/`--surface`/`--surface-2/3`/`--surface-raised`, ink
  `--text`/`--text-muted`/`--text-faint`, brand `--primary*`, `--secondary*`, semantic
  `--good/bad/warn/info` with `-soft` fills), state layers, and one identity colour per meter kind
  (`--kind-electricity`, `--kind-feed-in`, `--kind-heat-pump`, `--kind-water-cold/-hot`,
  `--kind-gas`, `--kind-heat`, `--kind-oil`, `--kind-garden`, `--kind-virtual`, `--kind-other`).
  Light and dark are tuned separately; text roles meet WCAG AA, kind colours reach 3:1 as graphics.
  Any element with an inline `--kind` gets `--kind-ink` (readable text/icon colour) and
  `--kind-soft` (tinted fill).
- `base.css` (reset, typography, utilities, focus, reduced motion), `controls.css` (buttons, inputs,
  fields, segmented, option cards), `components.css` (cards, section heads, alerts, chips, lists,
  sheets, menus, reading sheet, skeletons, empty states), `shell.css` (sidebar, top bar, tab bar),
  `charts.css`, and one file per area in `pages/`.

`lib/kinds.ts` maps kinds to these variables (`kindInfo(kind).color` is `var(--kind-…)`, so in SVG
use `style={{ fill }}`, not the `fill` attribute); `meterLook(meter)` adds the garden and virtual
identities.

## Running under a path prefix (Home Assistant ingress)

The same build works at `/` and behind Home Assistant ingress (`/api/hassio_ingress/<token>/`):

- `vite build` uses `base: "./"` (dev server stays at `/`), so assets, lazy chunks, icons and the
  manifest are relative.
- The backend injects `<base href="{X-Ingress-Path}/">` right after `<head>`; `index.html` carries a
  fallback `<base href="/">` further down (the first `<base>` wins), so deep links also work when
  served without injection.
- `src/lib/base.ts` reads the effective base once: React Router gets it as `basename`, and every API
  call and download link goes through `apiUrl()` / `assetUrl()`. Never write absolute `/api/...`
  URLs.

To try it locally, put a small reverse proxy in front of the backend that maps
`/api/hassio_ingress/<x>/…` to `/…` and sets `X-Ingress-Path: /api/hassio_ingress/<x>`, then open a
deep URL such as `/api/hassio_ingress/<x>/meters/2`.
