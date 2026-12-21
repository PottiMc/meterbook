# Changelog

## 0.8.4-beta.2

- New: take over a meter's history from Home Assistant. The daily pull only reaches back as far as
  the recorder keeps its history (10 days by default), but Home Assistant keeps the long-term
  statistics of meter sensors forever. "Import history" (meter → Readings → Home Assistant) reads
  the meter reading at the end of every day, week or month, optionally for a chosen period, shows a
  preview and writes the readings when you confirm. Periods that already have a reading stay as
  they are, the unit is converted to the meter's unit, and suspicious values (meter replacement,
  spikes) go to the review list with the same checks as the daily pull. A backup is made first.
  The setup assistant offers this for all linked meters at once, right after the sensors are
  linked.
- Docker without Home Assistant: Meterbook now answers only when it is opened by `localhost` or
  an IP address. A web page you visit can no longer reach it through a made-up host name (DNS
  rebinding) and read your data. **If you open Meterbook by a name** (reverse proxy, NAS name,
  `.local`), add that name to `METERBOOK_ALLOWED_HOSTS`, e.g.
  `METERBOOK_ALLOWED_HOSTS=meterbook.example.com`; the error page says so too. The Home Assistant
  app is not affected.
- Feed-in contracts: base price and meter costs are deducted from the remuneration, bonuses are
  added to it. Before, it was the other way round: a 20 € meter fee made the payout 40 € too high.
  The analysis shows the fees as deductions. The price cap does not apply to feed-in and is hidden
  for it.
- A contract without an end date is split into contract years from its start, as it is billed.
  Before, it was one period from its start until today.
- Periods without any contract show "no tariff" with a link to add one, instead of "0 €".
- Energy meters in MWh, GJ, MJ or Wh get the factor to kWh of their unit (1000 for MWh, 277.78
  for GJ). A meter saved earlier keeps its factor; if a meter in MWh or GJ is still on factor 1,
  its settings say so and set the right factor with one click. The household model and the first
  yearly estimate now convert these units correctly, so their figures change for such meters.
- Oil meters in litres or m³ get the right kWh conversion in the household model.
- Readings below zero (balance meters) are no longer taken for a meter reset. A refill of a tank
  entered at one time counts the same in any order. The forecast range of a meter running
  backwards stays ordered. A contract with only an end date renews by years.
- Household page and contract form ask "Discard changes?" before you leave them with unsaved
  changes. Esc in the contract form asks too.
- Create forms are guarded against double clicks: no more duplicate meters, readings, contracts or
  bills. Saving the contract form again after an error no longer duplicates it.
- Reminders are sent only through `notify` services. Any other service saved before is not called;
  the Home Assistant notification is used instead.
- Home Assistant 2026.12: the ingress path is read from the new `X-Forwarded-Prefix` header,
  older versions keep working. "Developer tools" are now called Settings → Tools in the texts.
- The app store shows the Meterbook icon and logo. Phones get PNG icons for the home screen.
- Safer input: writes from other sites of the same domain are refused, uploads without a size are
  limited, impossible dates, numbers and advance schedules are refused, damaged EHW+ files and
  JSON backups are refused instead of half stored, the reading calendar escapes line breaks.
- More robust: a pulled Home Assistant value is stored once when two pulls overlap, the newest
  backup is kept when several are made in the same second, a failing property no longer stops
  the scheduled refresh of the others, a web page instead of a JSON answer from Home Assistant or
  the weather service is reported as an error.
- Smaller fixes: "–" instead of NaN or ∞, a translated message when the server cannot be reached,
  sheets no longer close when a text selection ends outside, setup shows the unit and asks for the
  yearly feed-in of feed-in meters, the selected property follows the meter shown.
- Updated React Router to version 7 (four security advisories closed).

## 0.8.4-beta.1

- Feed-in with advances: some grid operators pay the feed-in remuneration as monthly advances
  and settle by calendar year. The payouts entered in a feed-in contract (amount, rhythm, months
  without payment) are now evaluated like advances, the other way round: the expected
  remuneration minus the payouts received. The analysis shows "payouts received" and "you still
  get ≈ X €" or "you pay back ≈ X €", with an info tip that shows the calculation; the overview
  card and the Home Assistant balance sensor say the same (+ = money still owed to you).
- The year counts every payout due in the calendar year in full, as the operator settles it;
  weeks and months count the share for their days.
- The fitting payout per instalment (the year's remuneration spread over the payouts) is shown
  only for a full year: a few summer months would suggest far too much.
- A new payout plan can be entered as a price change from its date, also for feed-in.

## 0.8.3

- New users: a contract usually ran before the first reading in Meterbook. The days of its
  billing period before that reading are now estimated, so advances and costs cover the same
  time. Before, costs started only at the first reading while the advances of the whole year
  counted, which showed a large refund that was not there. The yearly figure comes from the
  supplier's yearly consumption, else from the advance (what the supplier assumed), else from the
  household details; once 30 days are measured it is scaled to them. Heating and heat pump meters
  follow the weather, or a typical year when the property has no location. The analysis says
  which time is estimated and from what, with links to enter the reading from the last bill or
  the yearly figure.
- "Yearly consumption per supplier" (from the advance plan) can be entered in the meter settings,
  in the setup wizard and in the contract form. The contract form also takes the reading at the
  contract start.
- A contract without start and end is billed in calendar years. The estimate stays in the billing
  period of the first reading, so there is no made-up previous year to compare with.
- Advances in week, month and year count only for the days of the period: each payment pays until
  the next one, and only its share for the period's days is set against the costs of those days.
  Before, a month counted every payment due in it in full. The contract period still counts the
  payments due in it, as the bill does.
- The recommended advance is worked out over the exact days. Weeks and months get no
  recommendation: a single winter or summer month says nothing about a whole year.
- Explanations: a small (i) next to the values of the analysis and the overview says in plain
  language what the number means for you, then how it is worked out with your own numbers:
  advances payment by payment, refund or back payment, the recommended advance, measured plus
  estimated, the average unit price, the averages and the comparisons. The price cap is mentioned
  only where one applies.
- Contracts whose end has passed say so: badge "ended", "ended 121 days ago" and a note that
  Meterbook keeps using these prices until a follow-up contract is added. A contract without
  start and end reads "no start or end" and "applies to every day".
- Month tiles: four-digit values fit on small phones.

## 0.8.2

- Prices in euros everywhere: unit prices were entered and shown in cents ("32.15 ct/kWh") next to
  amounts in euros. Contracts now show every price in the currency, unit prices as
  "0.3215 €/kWh", the contract list and the EHW+ import preview too. Prices saved before show
  converted (32.15 ct becomes 0.3215 €); nothing has to be entered again.
- Amounts and prices have at least two decimals: "9.50 €" instead of "9.5 €". A field is tidied
  when it is left.

## 0.8.1

- Advance payments of a contract without a term (no start, no first due date) are counted. Before,
  they were left out for every kind of meter: a heat pump tariff with 170 € a month showed "without
  advance" on the overview. They are now due on the payment day (January as the first month); only
  payments from the first reading on are set against costs.
- A bonus for the first contract year (fixed or in %) needs the contract start, a one-off bonus its
  date or the contract start: without them it was never credited, now the form says so. An EHW+
  import names such a contract in its warnings.
- Settings show the running version at the bottom ("Meterbook · Version 0.8.1").

## 0.8.0

- Overview of new meters: when every meter with a tariff was set up this year, the cost card shows
  the estimate for a whole year ("Energy costs per year ≈ 1,011 €"), split between the meters.
  Before, a meter set up on 10 December showed "0 € energy costs so far in 2026" next to a year bar
  at 94 %. The greeting says since when the meters are recorded. With new meters among older ones,
  "so far" is now "recorded", and new meters count from their first reading.
- Meters without a tariff are named under the cost card ("No tariff, not included: …") with a
  link to add one, instead of being left out silently.
- E-car: the energy counter of the wallbox in Home Assistant (kWh) can be linked under
  Household → E-mobility. Its daily values replace the mileage estimate. A sensor can only be
  linked to one consumer, so it never counts twice.
- Setup assistant: with a PV system, its orientation has to be chosen.
- Faster start: Home Assistant shows the app as running about 3 seconds after a start instead of
  after a minute.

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
