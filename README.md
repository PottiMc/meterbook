**English** | [Deutsch](README.de.md)

# Meterbook

Self-hosted meter reading and utility cost tracker with first-class Home Assistant integration.

Meterbook keeps your meter readings, supply contracts and advance payments in one place, works out
consumption and costs for any period, and forecasts the rest of the year from a model of your
household and the weather. It runs as a Home Assistant app (formerly add-on) or as a standalone
Docker container. All data stays on your own machine.

> **Status:** early development. Stages 1 to 4 and the first part of stage 5 are done (see
> [ROADMAP.md](ROADMAP.md)).
> The data model can still change; keep backups.

![Overview: costs of the year, advance payment balance and the latest reading of every meter](docs/screenshots/overview.png)

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/analysis.png" alt="Analysis of a meter: monthly comparison with the previous year and the forecast for the current month"></td>
    <td width="50%"><img src="docs/screenshots/household.png" alt="Household and equipment: the details the forecast model starts from"></td>
  </tr>
  <tr>
    <td><b>Analysis:</b> month by month against the previous year, forecast hatched, temperature in the detail.</td>
    <td><b>Household &amp; equipment:</b> heating, hot water, PV, cars and other consumers for the forecast.</td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/consumers.png" alt="Breakdown of the electricity forecast by consumer"></td>
    <td align="center"><img src="docs/screenshots/mobile-overview.png" alt="Overview on a phone" width="260"></td>
  </tr>
  <tr>
    <td><b>Where does the electricity go?</b> The consumer model, calibrated on the readings.</td>
    <td><b>On the phone:</b> as an app on the home screen or in the Home Assistant app.</td>
  </tr>
</table>

<sub>Screenshots with real readings of one household; names, household details and contract data are
replaced.</sub>

## Features

- **Meters:** electricity, PV feed-in, heat pump, cold and hot water, gas (m³ converted to kWh with
  calorific value and z-number), heat, oil and free meters with any unit. Rising meters, level
  gauges that fall and get refilled, and meters with individual consumption values.
- **Special meters:** submeters (e.g. a heat pump measured behind the main meter), multi-rate
  meters (up to six time-of-use registers: day/night, HP/HC, F1–F3, P1–P6 …), garden water meters deducted from waste water, virtual meters with a
  formula over other meters (`[2] - [5]`, `[7] / [5]`). Replaced meters are chained, so statistics
  run across the replacement.
- **Readings:** enter all meters in one go, pull them daily from Home Assistant (including years of
  history from its long-term statistics), or import them.
  Suspicious values go to a review list first.
- **Reading reminders** for meters read by hand: every n days and/or on fixed reading days (e.g.
  31 December), as a Home Assistant notification or as a calendar file (ICS) for any calendar app.
- **Contracts:** standing charge per year, month or day, unit price (gross or net plus tax) per
  kWh, MWh, therm, MJ or per meter unit (m³, gallons, ccf), meter costs, price changes within a
  contract, up to six time-of-use prices, tiered prices, power charge per kW, recurring credit,
  fixed, percentage and first-year bonuses, price cap with relief contingent, waste water by volume
  (with a billable share), as a fixed amount or included, advance payment schedule (e.g. 11
  instalments), net metering for feed-in, cancellation reminder.
- **Country of the property:** the country sets tax rates, units, number and date formats, °C or
  °F, the name of the supply point ID (market location, EAN, MPAN, POD, CUPS …) and which contract
  fields are shown. Profiles exist for DE, AT, CH, FR, BE, NL, LU, GB, IE, IT, ES, PT, PL, CZ, DK,
  SE, NO, FI, US, CA and AU; other countries start without defaults and show every field. The
  profile only suggests: tax rates are defaults to check, and "show all fields" reveals everything
  in any country.
- **Analysis:** day, week, month, year, contract period or custom range; month-by-month comparison
  with previous years, consumption heatmap, cost breakdown, advance payment balance (refund or
  back payment) and recommended advance, weather-adjusted comparison.
- **Forecast:** a consumer-based household model (base load, heating, hot water, heat pump, pool,
  EV, air conditioning, PV with battery, other consumers), calibrated on your readings and run over
  the weather of all past years. Every forecast comes with a range and can be split by consumer.
  Details: [docs/forecast-model.md](docs/forecast-model.md).
- **Exception periods:** holidays, vacancy or a burst pipe can be excluded from model and comparison.
- **Several properties**, each with its own Home Assistant connection if needed.
- **Backups:** automatic database backups with an integrity check at every start, plus a full
  export as JSON that can be restored again.
- **Setup assistant** on first start; installable as a web app (PWA), light and dark theme,
  built for phones first.
- **Languages:** German and English; French, Italian, Spanish, Portuguese, Polish, Swedish, Danish,
  Norwegian and Dutch are machine translations (marked as such in the app).

## Installation

### Home Assistant app (recommended)

The app runs inside Home Assistant, opens in the sidebar (ingress) and uses the Supervisor's
access, so no token is needed. Only users logged in to Home Assistant get in; the app opens no
port of its own. Its data is part of the Home Assistant backups, and Meterbook also backs up its
database by itself (daily, before updates and imports; *More → Backups*).

1. In Home Assistant open *Settings → Apps → Install app → ⋮ → Repositories* and add
   `https://github.com/PottiMc/meterbook`.
2. Install "Meterbook" (prebuilt for amd64 and aarch64, e.g. Raspberry Pi 4/5), start it and open
   it from the sidebar.

Updates appear in Home Assistant like those of any other app, with the changelog; Meterbook backs
up its database before a new version changes it.

**Beta channel:** test versions run as a separate app "Meterbook Beta" next to the stable one,
with their own data and sensors. Repository: `https://github.com/PottiMc/meterbook#beta`. Details:
[docs/release-channels.md](docs/release-channels.md).

**Local app** (to try out changes from the sources): `python scripts/build_addon.py` creates
`build/addon/meterbook`; copy it to the `addons` share of Home Assistant (Samba or SSH app),
then *Install app → ⋮ → Check for updates* and install "Meterbook" from the local apps. Home
Assistant builds it on the device, which takes a few minutes.

### Docker (standalone)

```sh
docker compose up -d
```

Open http://localhost:8099. Data is stored in the volume `meterbook-data` (mounted at `/data`).
Set `TZ` in `docker-compose.yml` to your time zone. Without Docker Compose, with the prebuilt image
(amd64 and arm64):

```sh
docker run -d -p 127.0.0.1:8099:8099 -v meterbook-data:/data -e TZ=Europe/Berlin ghcr.io/pottimc/meterbook:latest
```

`docker build -t meterbook .` builds the image from the sources instead.

Meterbook has no login of its own, so both examples make it reachable from this machine only. To use
it from other devices, put a reverse proxy with authentication in front of it.

## Connecting Home Assistant

As an app, Meterbook is connected automatically. As a standalone container, open
*More → Home Assistant* and enter the URL of your Home Assistant and a long-lived access token
(Home Assistant: your profile → *Security* → *Long-lived access tokens*). The token is stored
write-only.

Each property can use the installation-wide connection, its own Home Assistant instance (URL and
token) or none. On a meter's settings page you pick the sensor that provides its reading.

- **Daily pull** (on by default, 20:00): the value of each meter's sensor at that time is read from
  the history and converted explicitly to the meter's unit. Suspicious values (unit mismatch,
  falling reading, unusually high consumption, `unknown`/`unavailable`) go to the review list and
  only count after you confirm them. Missed days are caught up, up to 9 days back (Home Assistant
  keeps 10 days of history by default). A pull never changes meter settings.
- **Import history** (per meter, under *Readings → Home Assistant*): older readings come from the
  long-term statistics, which Home Assistant keeps forever for meter sensors (state_class
  `total`/`total_increasing`). Meterbook takes the meter reading at the end of every day, week or
  month, optionally for a chosen period, and shows a preview first. Periods that already have a
  reading are skipped, values are converted to the meter's unit, and suspicious values (a reset,
  a spike) go to the review list with the same checks as the daily pull. A backup is made before
  the import. The setup assistant offers this for all meters at once, right after the sensors are
  linked.
- **Sensors back to Home Assistant** (off by default): per meter the reading, consumption and costs
  of the current year, the projection for the year, the advance payment balance and the recommended
  advance as `sensor.meterbook_…`, plus `sensor.meterbook_<property>_review` with the number of
  values waiting for review.
- **Measured consumers:** a consumer in the household model (e.g. the wallbox of an EV or a sauna) can name an
  energy sensor. Meterbook then reads its daily values from Home Assistant's long-term statistics
  every six hours and uses them instead of the estimate.
- **Outdoor temperature:** optionally your own outdoor sensor from the long-term statistics replaces
  the weather service's temperature.
- **Reading reminders** (off by default): once a day at the chosen time Meterbook checks which
  manual meters are due (default interval for all meters, own interval or fixed reading days per
  meter) and sends one notification through a `notify` service of your choice (e.g. the companion
  app) or as a persistent notification. It repeats after a few days while a meter stays due and is
  withdrawn once all are read. The reading plan is also available as a calendar file (ICS).
- **Long-term statistics** (off by default): after the daily pull Meterbook writes daily
  consumption and costs of every meter as external statistics (`meterbook:meter_<id>_consumption`,
  `…_costs`) into Home Assistant, including the whole history from the readings. They can be
  chosen in the energy dashboard, also for meters without a sensor. This needs a connection with
  administrator rights (as an app it has them).

## Import

Under *More → Import*:

- **EHW+ object export (JSON)**, with a preview of meters, readings, contracts and warnings before
  anything is saved. Importing a newer export of the same object again only adds what is new.
  The original file is archived.
- **CSV.** The template ([docs/meterbook-template.csv](docs/meterbook-template.csv)) has the columns

  ```text
  meter;kind;unit;timestamp;value;comment
  ```

  `kind` is one of `electricity`, `electricity_feed_in`, `heat_pump`, `water_cold`, `water_hot`,
  `gas`, `heat`, `oil`, `other`. Several meters can share one file; they are matched by name (or
  by meter number in an optional `number` column), unknown names create new meters. Dates can be ISO (`2026-01-31 08:00`) or
  German (`31.01.2026 08:00`); decimal point and decimal comma both work. A `consumption` column
  instead of `value` adds up consumption values. A file with just two columns (time; reading) can
  be imported into a meter you choose.

  German headers (`zaehler;art;einheit;zeitpunkt;stand;kommentar`, `verbrauch`) and German kind
  names (`Strom`, `Kaltwasser`, …) are accepted as well. A German template is in
  [docs/meterbook-template.de.csv](docs/meterbook-template.de.csv); the app offers the template for
  download (`GET /api/import/csv/template`, `?lang=de` for German headers).

## How consumption and costs are calculated

- Consumption between two readings is spread linearly over time and split into calendar days.
  Every statistic (day, week, month, year, contract period, custom range) sums these daily values.
- Replaced meters are chained (predecessor → successor), so statistics run across the replacement.
- A small drop in a meter value is treated as a correction (no negative consumption), a large drop
  as a reset, two readings with the same timestamp and a large drop as a meter swap.
- Daily costs use the contract in force on that day: unit price (gross, or net plus tax), price cap
  with a daily share of the relief contingent, base price and meter costs pro rata, first-year bonus
  spread over the first 365 contract days. The newest contract keeps running after its end date
  until a successor is entered.
- Contracts can change prices from a date on, have prices for up to six time-of-use registers,
  fixed, percentage and one-off bonuses, a waste water base price and months without advance
  payment.
- Price units: the meter unit is converted to the unit of the price (kWh via the energy factor, then
  MWh, MJ or therm; m³ to gallons or ccf). "Per meter unit" bills the meter value directly, e.g. gas
  per m³ or Smc.
- Tiered prices: the tier limits per year or month are spread evenly over the days, so every day
  is billed on its own; above the last tier the unit price applies. Tiers apply to single-rate
  consumption and cannot change within a contract (enter a new contract instead).
- Standing charge and power charge (price per kW × contracted kW) are billed per day, per month or
  per n months, spread over the days; a recurring credit (e.g. the Dutch energy tax reduction) is
  spread over the year.
- Waste water is billed on the water volume times a share (e.g. 95 %), as a fixed amount per year,
  or not at all when it is included in the water price.
- Net metering: a feed-in contract can credit exported kWh at the unit price of the electricity
  contract in force instead of a fixed rate. Surpluses beyond consumption are not valued separately.
- Not modelled: dynamic (hourly) prices and levies outside the unit and standing charge (e.g. an
  electricity tax on the total); include these in the prices.
- Submeters can either have their own contracts (e.g. a separate heat pump tariff) or use the unit
  price of the parent meter's contracts without base price. In the second case their costs are
  already part of the parent's costs.
- Virtual meters use a formula over other meters. Sums and differences get a daily series with
  forecast and costs; ratios are evaluated on period totals.
- Garden water meters are deducted from the main meter's waste water volume.
- Advance payments: first due on the contract start (or a given date), then on the payment day every
  n months. A contract without a term pays on its payment day as well and is billed in calendar
  years. Balance = advances − projected costs (positive = refund).
- Before the first reading: a contract usually ran before the first reading in Meterbook. The days
  of its billing period before that reading are estimated, so advances and costs cover the same
  time. The yearly figure comes from the supplier's yearly consumption (meter settings, setup
  wizard or contract form), else from the advance (what the supplier assumed), else from the
  household details; once 30 days are measured it is scaled to them. Temperature-dependent meters
  follow the weather, or a typical year when the property has no location. A reading from the last
  bill (setup wizard, or the start reading in the contract form) replaces the estimate with
  measured values. A contract period counts the advances due in it, as the bill does; a
  week, month or year counts each advance only with the share of the days it pays for (until the
  next one), the same days as the costs. The recommended advance covers the projected costs over
  the exact days; weeks and months get none, since a single month says nothing about the year.

### Forecast

- **Household model (main forecast):** the household is described as consumers (base load,
  heating, hot water incl. electric boiler or instant water heater, heat pump cooling, pool, EVs,
  air conditioning, PV with battery, other consumers), each with validity dates. Every consumer
  computes its daily consumption from weather (temperature, solar irradiation) and calendar. The
  model is calibrated per meter on the periods between readings (ridge regression with your details
  as prior; PV self-consumption fitted non-linearly). The forecast runs over the weather of all past
  years (scenarios): the mean is the forecast, the spread gives the range. See
  [docs/forecast-model.md](docs/forecast-model.md).
- **Fallbacks** without a household setup, in this order:
  1. **Weather model** for temperature-dependent meters (heat pump, gas heating, the main
     electricity meter if the heat pump runs through it): daily consumption = base load + factor ×
     heating degree days, fitted on the meter's own history (base temperature 12–18 °C by best fit,
     at least 60 days, R² ≥ 0.3).
  2. **Profile** of up to three previous years, each scaled by the ratio of the last 30 days to the
     same days in that year (range = lowest/highest year); without a full year the average of the
     last 14 days ± 20 %.
  3. **Estimate from the household details** (persons, area, heating, hot water, EV, pool) while
     there is almost no history.
- **Weather data:** in Germany DWD observations and the ~10-day forecast via
  [Bright Sky](https://brightsky.dev), elsewhere [Open-Meteo](https://open-meteo.com) (reanalysis
  back to 1940 and forecast); the service can also be chosen per property. Only the property's
  location rounded to about 1 km is sent. Beyond the forecast the past years (or the long-term
  daily normal) are used.
- **Weather-adjusted comparison:** consumption − factor × (degree days − normal degree days).

## Development

Backend (Python 3.11+, [uv](https://docs.astral.sh/uv/)):

```sh
cd backend
uv sync
uv run pytest
METERBOOK_DATA_DIR=../data uv run uvicorn --factory meterbook.main:create_app --reload --port 8000
```

Frontend (Node 22, [pnpm](https://pnpm.io/)): see [frontend/README.md](frontend/README.md).
In production the backend serves the built frontend from `frontend/dist` (`METERBOOK_STATIC_DIR`).

Data (SQLite database, archived import files) lives in `METERBOOK_DATA_DIR` (default `./data`).
`METERBOOK_SCHEDULER=0` turns off the background jobs (daily pull, weather updates).
The API is described at `/docs` (OpenAPI) while the backend runs.

Contributions are welcome, see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Copyright (C) 2026 PottiMc. Licensed under the GNU Affero General Public License v3.0 or later –
see [LICENSE](LICENSE).

Meterbook is an independent project and not affiliated with EHW+.
