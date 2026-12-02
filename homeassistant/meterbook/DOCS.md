# Meterbook

Meterbook tracks meter readings, supply contracts and costs, and creates analyses and forecasts.
It opens in the Home Assistant sidebar.

German documentation: [README.de.md](https://github.com/PottiMc/meterbook/blob/main/README.de.md).

## Getting started

Start the add-on and open **Meterbook** in the sidebar. A setup assistant asks for the property,
the household and the meters. Existing data can be imported under **More → Import** (EHW+ JSON
export or CSV).

## Connection to Home Assistant

As an add-on, Meterbook needs no token: it uses the Supervisor's access automatically.
Under **More → Home Assistant** you set:

- **Daily pull** (default 20:00): for every meter with a linked sensor, the reading at that time is
  read from the history. Suspicious values (wrong unit, falling reading, unusually high consumption,
  `unknown`) go to the **review list** and only count after you confirm them. Missed days (up to
  9 days back) are caught up.
- **Send sensors**: reading, consumption and costs of the year, projection, advance payment balance
  and recommended advance appear as `sensor.meterbook_…`, plus `sensor.meterbook_<property>_review`
  with the number of values waiting for review.

The sensor of a meter is chosen in the meter's settings.

## Data

All data is stored in the add-on's `/data` folder (SQLite) and included in Home Assistant backups.

## More information

Features, calculation details and the forecast model:
[README](https://github.com/PottiMc/meterbook#readme).
