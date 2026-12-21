**English** | [Deutsch](ROADMAP.de.md)

# Roadmap

Meterbook is built in stages. This list shows what is done and what is planned; the order of the
open items can still change. Ideas and requests are welcome as issues.

## Done

- **Stage 1 – foundation and import:** data model, EHW+ import with preview, meters, readings and
  contracts, calculation core with daily values, meter replacement and reset detection.
- **Stage 2 – analysis:** statistics for every period, forecast with range, advance payments
  (balance, recommended advance), heatmap, submeter tariffs, virtual meters, two-rate meters,
  garden water meters, price changes within a contract, several bonus types, exception periods.
- **Stage 3 – Home Assistant:** daily pull with plausibility check, review list and catch-up,
  sensors pushed back to Home Assistant, Home Assistant app (then called add-on) with ingress and
  standalone Docker image, one Home
  Assistant instance per property, CSV import with template, new user interface.
- **Stage 4 – weather and household model:** DWD weather via Bright Sky with forecast, optional own
  outdoor sensor, heating degree day model, weather-adjusted comparison, consumer-based household
  model calibrated on the readings, weather scenarios, breakdown by consumer, measured consumers
  from Home Assistant statistics, setup assistant, interface in several languages.
- **Stage 5 – polish (first part):** reading reminders for manual meters (interval and fixed
  reading days per meter, calendar file, notification via Home Assistant), full backup as JSON
  (export and restore), long-term statistics for the Home Assistant energy dashboard, app
  repository with prebuilt images (amd64, aarch64), automatic backups with integrity check, web app
  (PWA), OpenAPI description.
- **Country profiles:** country of a property with defaults for tax rates, units, number and date
  formats and °C/°F; contract fields shown per country; up to six time-of-use rates, tiered prices,
  power charge, standing charge per day, price units (MWh, therm, MJ, per m³, gallons, ccf), waste
  water share or fixed amount, recurring credit, net metering; reminders in all languages; Dutch
  interface.
- **Advances and new users (0.8):** estimate of the time before the first reading, advances
  counted pro rata for weeks and months, recommended advance over the exact days, feed-in payouts
  settled like advances, plain-language explanations (i) next to the figures, beta channel as a
  separate app.

## Planned

### Stage 5 – polish

- Export: readings and daily values as CSV/Excel, PDF report.
- Photo of a reading (later with text recognition).
- API tokens for access from other tools.
- Fixed costs without a meter (waste collection, property tax).
- Direct link or NFC tag per meter for quick reading.
- Document storage and logbook per meter.

### Tariffs and costs

- Separate price components (e.g. grid fees) and levies on the total (e.g. an electricity tax).
- Tiered prices that change within a contract; tiers for time-of-use rates.
- Net metering with a separate rate for yearly surpluses.
- PV self-consumption covering part of the heat pump: optional cost share by grid consumption
  instead of the full tariff.

### Evaluations

- PV balance: self-consumption, self-sufficiency, savings, yield per kWp, payback time.
- Measured seasonal performance factor of the heat pump.
- Tank meters (oil, pellets, LPG, wood) with refills and expected range.
- EV and wallbox evaluation.

### Later

- Multi-family houses with shared meters.
- Dynamic (hourly) tariffs.
