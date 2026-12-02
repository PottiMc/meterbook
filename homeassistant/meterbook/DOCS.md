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

## Data and backups

All data is stored in the add-on's `/data` folder (SQLite) and included in Home Assistant backups.
Right before Home Assistant takes a backup, Meterbook writes a consistent copy of the database to
`/data/backups`, so the backup holds a sound copy even while the add-on keeps running.

Meterbook also backs up the database by itself: every day, before an update changes the database,
before a property is deleted and before every import. Under **More → Backups** you can create,
download, restore and delete these backups. A restore keeps the state it replaces as a backup of
its own. There you can also upload a database file, e.g. from a former installation without Home
Assistant, and restore it.

At every start the database is checked. If it is damaged, Meterbook moves it aside
(`meterbook-damaged-<time>.sqlite`), restores the newest sound backup and shows a notice in the app.

## Security

- Meterbook is reached only through the Home Assistant sidebar (ingress), so only users logged in
  to Home Assistant get in. The add-on opens no port of its own and refuses requests that do not
  come from the ingress proxy, also from other add-ons.
- Requests that change data are refused when a browser sends them from another website.
- As an add-on, Meterbook talks to Home Assistant with the Supervisor's access; no token is stored.
  A token entered for a property's own Home Assistant instance is kept in the database, is never
  shown again and is never sent to another address: changing the address needs the token again.

## More information

Features, calculation details and the forecast model:
[README](https://github.com/PottiMc/meterbook#readme).
