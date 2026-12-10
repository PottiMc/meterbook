# Changelog

## 0.7.0

Home Assistant now calls add-ons "apps"; Meterbook does so too.

- Stopping, restarting and updating the app end cleanly with exit code 0: the app no longer shows
  the state "error" after a normal stop, and the Supervisor no longer warns that it does not handle
  SIGTERM. Requests still running get a few seconds; a background job still busy (daily pull,
  statistics, weather) is dropped and runs again after the next start. The Supervisor waits up to
  30 seconds before it ends the app.
- The app log shows the start with the version, an update from one version to the next, the backup
  taken before the update and the stop.
- Description of the app on its page in Home Assistant.
- Moving to another installation: the setup assistant and the welcome page offer "Take over from a
  backup". Download the JSON backup in the old installation (More → Backups → Download JSON), pick
  the file here, and meters, readings, contracts and household are all there.
- New meters without older readings: "≈ … a year" on the overview is now an estimate for a whole
  year (the next 12 months). Before, it was only the time from the first reading to 31 December, so
  a meter set up on 10 December showed just the rest of December as its yearly consumption. That
  part is now named as such: "≈ 769 kWh from 10.12. to year end".
- Detail page: periods that begin with the first reading show their real span ("2026 · from
  10.12.", "December 2026 · from 10.12.", "10.12.2026 – 31.12.2026"), and the costs card names the
  estimate for a whole year with its range.
- Household model on the meter page: instead of "the model explains 90 % of the variation" it now
  says "Forecast accuracy 80 % · about 1.8 kWh difference per day". The accuracy is 100 % minus the
  mean deviation per day relative to the mean day. With a PV system it is measured against the
  grid draw, not the household load.
- Beta channel: "Meterbook Beta" can be installed next to Meterbook from
  `https://github.com/PottiMc/meterbook#beta`, with its own data; its sensors, statistics and
  notifications are named `meterbook_beta_…`.
- The first start of this version backs up the database.

## 0.6.1

- Fix: the add-on did not start on older x86-64 CPUs and in virtual machines with a basic CPU
  type (such as qemu64 or kvm64) and stopped with "NumPy was built with baseline optimizations".

## 0.6.0

- Country of a property: sets tax rate defaults, units, number and date formats, °C or °F and the
  name of the supply point ID (market location, EAN, MPAN, POD, CUPS …). Profiles for DE, AT, CH,
  FR, BE, NL, LU, GB, IE, IT, ES, PT, PL, CZ, DK, SE, NO, FI, US, CA and AU.
- Contract form shows the fields that are usual in the country; "show all fields" reveals the rest.
- New in contracts: price units (MWh, MJ, therm, per meter unit, gallons, ccf), standing charge per
  day, power charge per kW, recurring yearly credit, tiered prices, up to six time-of-use rates,
  waste water by share, as a fixed amount or included, net metering for feed-in.
- Reading reminders in all interface languages.
- New interface language: Dutch.
- Fix: new gas meters start with a sensible energy factor instead of 1.
- The first start of this version backs up the database and adds new columns.

## 0.5.1

- Water contracts can have a separate waste water advance with its own schedule.
- Consumption per person in the meter analysis.
- Water contract form regrouped into drinking water, waste water and advances.

## 0.5.0

- Reading reminders per meter, as Home Assistant notification or calendar file (ICS).
- Full backup as JSON (export and restore).
- Daily consumption and costs as long-term statistics for the Home Assistant energy dashboard.
- Prebuilt add-on images (amd64, aarch64).
