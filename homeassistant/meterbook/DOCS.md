# Meterbook

Meterbook tracks meter readings, supply contracts and costs, and creates analyses and forecasts.
It opens in the Home Assistant sidebar.

German documentation: [README.de.md](https://github.com/PottiMc/meterbook/blob/main/README.de.md).

## Beta channel

This is the app of the beta channel when it is called "Meterbook Beta": a test version with its
own data, whose sensors and statistics are named `meterbook_beta_…`. It can run next to the stable
app. Details: [release channels](https://github.com/PottiMc/meterbook/blob/beta/docs/release-channels.md).

## Getting started

Start the app and open **Meterbook** in the sidebar. A setup assistant asks for the property,
the household and the meters. Existing data can be imported under **More → Import** (EHW+ JSON
export or CSV).

## Connection to Home Assistant

As an app, Meterbook needs no token: it uses the Supervisor's access automatically.
Under **More → Home Assistant** you set:

- **Daily pull** (default 20:00): for every meter with a linked sensor, the reading at that time is
  read from the history. Suspicious values (wrong unit, falling reading, unusually high consumption,
  `unknown`/`unavailable`) go to the **review list** and only count after you confirm them. Missed days (up to
  9 days back) are caught up.
- **Send sensors**: reading, consumption and costs of the year, projection, advance payment balance
  and recommended advance appear as `sensor.meterbook_…`, plus `sensor.meterbook_<property>_review`
  with the number of values waiting for review.

- **Reading reminder**: once a day (default 18:00) Meterbook checks which manually read meters are
  due, either after an interval (default 30 days, or the meter's own) or on fixed reading days set
  in the meter's settings (e.g. 31 December). It sends one notification through a `notify` service
  you choose (e.g. `notify.mobile_app_<phone>`) or, without one, as a persistent notification, and
  repeats it every few days until the meters have been read. **Send a test message** shows
  what would be sent. The reading plan can also be downloaded as a calendar file (ICS).
- **Long-term statistics**: after the daily pull, daily consumption and costs of every meter are
  written as external statistics (`meterbook:meter_<id>_consumption`, `…_costs`), including the
  history from your readings. Choose them in the **energy dashboard** (*Settings → Dashboards →
  Energy*), also for meters without a sensor. Switching it off keeps the statistics; remove them
  under *Settings → Tools → Statistics* if you no longer need them. Do the same when a meter's
  history gets shorter (first readings deleted, meter replaced): days no longer sent stay in Home
  Assistant until the statistic is removed; the next run writes it anew.

The sensor of a meter is chosen in the meter's settings.

## Data and backups

All data is stored in the app's `/data` folder (SQLite) and included in Home Assistant backups.
Right before Home Assistant takes a backup, Meterbook writes a consistent copy of the database to
`/data/backups`, so the backup holds a sound copy even while the app keeps running.

Meterbook also backs up the database by itself: every day, before an update changes the database,
before a property is deleted and before every import. Under **More → Backups** you can create,
download, restore and delete these backups. A restore keeps the state it replaces as a backup of
its own. There you can also upload a database file, e.g. from a former installation without Home
Assistant, and restore it.

**Export as JSON** saves all data in one readable file (without a token entered by hand). Uploaded
under **More → Backups**, it can be restored like a database backup. In a new installation the
first page of the setup assistant takes such a file over in one step (**Take over from a
backup**), e.g. when moving from Meterbook to Meterbook Beta.

At every start the database is checked. If it is damaged, Meterbook moves it aside
(`meterbook-damaged-<time>.sqlite`), restores the newest sound backup and shows a notice in the app.

## Updates, stop and restart

New versions appear under *Settings → Updates* with this changelog. When you tick **Create
backup** in the update dialog, Home Assistant backs up the app first. Then the old version stops,
the new one starts and, before it changes the database, keeps a copy of it under **More →
Backups** ("Before update"). The app's log shows the start ("Meterbook 0.7.0 starting."), the
update and the stop.

Stopping, restarting and updating end the app cleanly: requests still running get a few seconds,
and a background job (daily pull, statistics, weather) that is still busy is dropped and runs again
after the next start. The app does not end up in the state "error" because it was stopped.

## Security

- Meterbook is reached only through the Home Assistant sidebar (ingress), so only users logged in
  to Home Assistant get in. The app opens no port of its own and refuses requests that do not
  come from the ingress proxy, also from other apps.
- Requests that change data are refused when a browser sends them from another website.
- As an app, Meterbook talks to Home Assistant with the Supervisor's access; no token is stored.
  A token entered for a property's own Home Assistant instance is kept in the database, is never
  shown again and is never sent to another address: changing the address needs the token again.

## More information

Features, calculation details and the forecast model:
[README](https://github.com/PottiMc/meterbook#readme).
