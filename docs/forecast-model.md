**English** | [Deutsch](forecast-model.de.md)

# Meterbook forecast model

The goal is a consumption and cost forecast that works for every house: without history from the
details about the household and its systems, and increasingly from the house's own readings as
history grows.

## Core idea: a consumer model, calibrated on real data

1. **Consumers (components):** every relevant consumer is described physically and yields an
   expected consumption for each day. That value depends on the weather (outdoor temperature, solar
   irradiation), the calendar (season, weekday, operating season) and the user's details.
2. **Assignment:** every consumer is attached to a meter: main electricity meter, heat pump meter,
   gas meter, oil meter, heat meter, water meter, feed-in meter. One consumer can use electricity
   **and** water, e.g. the pool. Electricity submeters (e.g. a wallbox) have no role of their own in
   the model; they forecast with their previous-year profile, and their consumption is part of the
   main meter. The model learns the charging energy of a wallbox from the sensor of the EV (see
   "Measured other consumers and EVs").
3. **Calibration:** for every meter with history, one factor per consumer is estimated:
   consumption per day ≈ Σ factor × consumer daily value. This is a ridge regression with prior 1
   (= the details are right).
   - Little data: the factors stay close to 1, the forecast follows the details.
   - Plenty of data: the factors follow the measurements. Consumers without effect go towards 0,
     underestimated ones rise.
   - Factors are bounded below (0.2) and above (4), heating up to 8: a wrongly chosen building
     standard alone accounts for up to a factor of 7 (KfW 40: 30 kWh/m², unrenovated: 200).
   - The pull towards the details is robust: quadratic close to 1, only linear beyond a deviation of
     0.5. If a consumer clearly needs a multiple of the details, it gets there instead of pushing the
     difference into another consumer. Example from the tests: true heating factor 5; a purely
     quadratic prior gave heating 4 and hot water 4 (forecast −11.6 %), the robust prior gives
     heating 4.93 and hot water 1.44 (forecast −0.3 %).
   - A constant residual term is deliberately kept small: deviations end up with the consumers, not
     in "unassigned".
   - The auxiliary energy of a heat pump (standby, circulation pump, crankcase heater) has a factor
     of its own. In summer a heat pump meter shows only this; its factor must not determine the
     heating electricity in winter. In the breakdown and the factor sentences it appears under
     heating.
   - Hot water sticks four times more closely to the details (`PRIOR_STRENGTH`). It runs almost the
     same every day, so meter data can hardly separate it from base load and standby. Without this
     support the regression pushed it to the minimum factor as soon as another summer consumer
     (cooling) was misestimated.
4. **Validity over time:** every consumer has a "since/from" and an optional "until" date. If an EV
   arrives in March, the forecast rises from March on, even though the data does not know it yet.
   A replaced electric boiler drops out from its end date.
5. **Weather scenarios instead of a single number:** for the future the model uses
   - the weather service's forecast for the next 10 days,
   - after that the weather of **every past year** for the same calendar days (ensemble).

   The mean of the scenarios is the forecast. The range (P10–P90) combines the spread of the weather
   years with the uncertainty of the model, see "Range". It shows how much a mild or a hard winter
   shifts the result and how well the readings already know the house.
6. **Explainability:** every forecast can be split by consumer ("where does the electricity go?"):
   base load, heating, hot water, pool, EV, air conditioning, PV self-consumption.

## Weather data

The weather service is chosen per property; "automatic" takes the DWD in Germany and Open-Meteo
everywhere else. Only the location rounded to about 1 km is sent to the service.

- **DWD (German Weather Service) via [Bright Sky](https://brightsky.dev)** (Germany): observations
  of the nearest stations, 10-day forecast (MOSMIX).
- **[Open-Meteo](https://open-meteo.com)** (worldwide, no API key, non-commercial use, CC BY 4.0):
  reanalysis (ERA5, ERA5-Land, ECMWF IFS) back to 1940 from the Historical Weather API, the last
  days and the forecast from the Forecast API. Grid data instead of stations; a constant offset is
  absorbed by the calibration.

Both deliver:

- daily mean, minimum and maximum temperature,
- sunshine hours,
- **global irradiation (kWh/m²)**,
- a forecast for the next days.

If the location or the service changes, the stored weather data is discarded and loaded again, so
the series and the normals come from one source.

Optionally the user's own outdoor sensor from Home Assistant replaces the temperature. The normals
are built from the past years with weather data (fetched back to 2015).

- **Heating degree days per heating limit:** the yearly heat demand (energy certificate, building
  standard or year of construction) is spread over the days with the heating degree days for the
  heating limit of each heating system: heat(day) = demand / HDD(limit) × (limit − daily mean).
  A normal year thus yields the stated demand, whatever heating limit is set. With a fixed base of
  15 °C, a heating limit of 12 °C would turn a demand of 12,000 kWh into only 8,250 kWh (−31 %),
  18 °C into 16,724 kWh (+39 %).
- **Without a complete weather year** a reference climate applies: DWD monthly means for Germany
  1991–2020 with ±3.5 K daily spread, ≈ 2,400 heating degree days at 15 °C (1,650 at 12 °C, 3,290
  at 18 °C). A flat 3,000 heating degree days would put heating 26 % too low.
- With an own sensor, forecast, past weather years and normals (all from the weather service) are
  shifted by the mean difference sensor − weather service (from 30 common days on). Otherwise the model would be calibrated on the
  sensor but keep computing with the colder or warmer values of the service.
- If a weather year lacks a day, the year uses its nearest neighbouring day. This keeps every
  scenario the same weather year across all days. Without any complete year, the forecast uses the
  measured days of the same season from all years.
- Days the service cannot deliver (station outage, no irradiation values) are not requested again
  for all years on every update once a full fetch has been done.
- A new location or service discards the stored weather data; the next update fetches again.

## Consumers and their details

| Consumer | Details (required in bold) | Physics / daily value |
|---|---|---|
| **Household (base load)** | **Persons**, living area, household type (low / average / many appliances), home office days, cooking electric/gas | Yearly demand by persons and equipment; seasonal curve via daylight (lighting ±12 %), home office surcharge on workdays |
| **Space heating** | **Type** (air-source HP, ground-source HP, water-source HP, gas condensing, old gas boiler, oil, pellets, district heating, direct electric, night storage), **heated area**, building standard (unrenovated … passive house), year of construction with renovations or value from the energy certificate (kWh/m²·a), room temperature, heating limit, flow temperature; only with heating systems running at the same time: share of the heat demand | Heat demand = demand per heating degree day × HDD(day); HP electricity = heat / COP(outdoor temperature, flow temperature) + auxiliary energy; boiler: heat / efficiency. Several heating systems at the same time (hybrid, forgotten end date) share the demand: the given share, otherwise evenly |
| **Hot water** | **Source** (via heating/HP, electric boiler, instant water heater, gas boiler, solar thermal + backup, district heating), **persons**, usage (low/normal/high or litres per person and day), tank size (quick choice: no tank, ≈ 120, 300, 500 l; default 300 l, electric boiler 80 l), circulation yes/no | Useful heat = litres × 4.186 × (tap temperature − cold water(season)) / 3600; plus tank loss 0.3 + 0.004 × litres kWh/day (none without tank, e.g. combi boiler, and with an instant water heater) and circulation; HP with hot water COP; solar thermal covers a share depending on irradiation |
| **Pool** | Volume m³, **season** (from/to month), pump power W and runtime h/day, heating (none / HP / electric / solar / via the house HP), target temperature, cover yes/no, filling/refilling | Pump: W × h; heat loss ∝ (target − air) × area × (cover 0.4 / open 1); solar gain via irradiation; heating electricity = heat / COP; water: evaporation + initial filling |
| **EV** | Vehicles, **km/year** or km/week, consumption kWh/100 km, share charged at home %, charging losses, charging days (daily/weekdays/weekends), PV surplus charging yes/no, optional wallbox sensor from Home Assistant | Daily demand by charging days; more in the cold: +1.5 % per degree below 15 °C daily mean (+22 % at 0 °C, +30 % at −5 °C), scaled so the year roughly matches the given mileage; with surplus charging the charge counts fully as daytime load (other load at 40 %), the same in the initial estimate and the calibrated forecast; with a wallbox sensor the measured daily values apply (share at home and charging losses are already in them) |
| **Air conditioning** | Cooled area, efficiency (SEER), cooling limit (e.g. 24 °C), usage (rarely/normal/often) | Cooling demand ∝ cooling degree days (daily maximum above the limit) / SEER |
| **PV system** | **kWp**, orientation (south/east-west/…), tilt, battery kWh, commissioning date | Yield = kWp × global irradiation × orientation factor × performance ratio; self-consumption from daily load and yield, higher with a battery; lowers grid consumption, produces feed-in |
| **Other consumers** | free: name, kWh/year or watts × hours/day, all year/seasonal/weekdays, meter | e.g. sauna, aquarium, chest freezer, server, workshop, pond pump |
| **Gas cooking** | yes/no | 500 kWh of gas per year, 250 kWh less electricity |

Default values (demand per person, COP curves, building standard figures, tank losses …) are kept in
one place, `backend/src/meterbook/domain/model_defaults.py`, and documented there. The user can
override every value.

## Meter assignment

The assignment follows automatically from the details and can be changed per consumer. If there are
several heat pumps one after another, each day uses the meter kind of the one active then.

- Heat pump "via the main meter" → heating and HP hot water on the main electricity meter;
  "own meter" → on the heat pump meter; as a "submeter" the main meter still contains it.
- PV: self-consumption lowers grid consumption, the surplus goes to the feed-in meter.
- Gas heating, gas hot water, gas cooking → gas meter.
- Household and pool → water on the water meter (the household value includes hot water). A garden
  meter is deducted from waste water but not modelled.
- **Multi-rate meters (e.g. day and night register, up to six registers):** all registers see the
  whole house, only split by time of use. The model is calibrated once on the sum of all registers;
  each register gets its measured share per calendar month (night storage heating and HP tariffs charge more at night in winter). Fitted
  separately, each register would learn the whole house with meaningless factors (in the synthetic
  night-storage test the night register learnt "household 0.20, heating 0.83").

## Steps per meter

1. Daily consumption from the readings, without exception periods.
2. Consumer daily values for all days with data, using the measured weather.
3. Calibration (ridge, prior 1). Quality measures: R², mean error, number of days.
4. Future: ensemble over weather years → expectation, P10, P90 per day.
5. Costs from daily consumption and contracts, for the expectation and the range.

If the data is not enough for a calibration (under 14 days), the details are used as they are
(factors = 1). The range then includes a flat ±25 % model uncertainty, because no residual error is
known yet.

**Two readings are enough:** the readings of the last yearly bill (two readings, one year apart)
calibrate the model as one period. If a few long periods were spread evenly over the days and
compared day by day, the model would learn that heating runs as much in summer as in winter. The
setup assistant therefore optionally asks for the reading and date of the last bill. Days with
invalid values (NaN, infinite) are left out of the calibration. Meters without matching consumers,
for example a free meter in km, keep using the previous-year profile.

## Implementation details

- **Calibration on reading periods:** readings are often days apart. So the measured consumption of
  each period between two readings is compared with the model sum, weighted by 1/length. With daily
  pulls from Home Assistant the periods become days. Only if complete periods cover less than half
  of the days is the comparison done day by day.
- **Measured submeters:** if a heat pump has its own meter behind the main meter, its measurements
  go directly into the main meter. For days before its first reading and for the future, the
  submeter's calibrated model is used. The heat pump is therefore calibrated in one place only: the
  main meter and the heat pump meter show the same factors and the same sentences for heating, hot
  water and cooling ("Heating needs 30 % less …").
- **Measured other consumers and EVs:** an other consumer can name a Home Assistant meter sensor
  (kWh, m³ for water; gas in m³ is converted with the gas meter's calorific value), an EV the energy
  counter of its wallbox (kWh). The wallbox counter measures only what is charged at home, losses
  included; charging on the road stays out. A sensor may belong to one consumer only, otherwise it
  would count twice. Meterbook fetches the
  daily values from Home Assistant's long-term statistics (`change` per day, table `consumer_day`)
  when a new sensor is saved and every six hours afterwards. Measured days are used as they are. For
  the remaining days (before installation and in the future) the mean of the same calendar month
  applies, otherwise the mean of the last year. From 7 measured days on, the factor of this consumer
  stays fixed at 1 in the calibration, and it is not scaled in the breakdown of the projection. With
  fewer days the estimate still applies to the remaining days.
- **PV in two alternating stages:** self-consumption does not depend linearly on the load, and the
  battery is limited. So the calibration runs in two stages, alternating three times:
  1. Calibrate the consumer factors on **all** days; on PV days the load is grid consumption plus the
     self-consumption estimated with the current PV adjustment.
  2. Adjust the load level and the PV factor by grid search on PV days, recomputing the battery logic
     for each day.

  If stage 1 used only days without PV, a system older than the meter history (the normal case)
  would teach the model no consumer, only an overall load level. In the synthetic test (8 kWp, 8 kWh
  battery) the year then came out 7 % too low, July at 0.0 instead of 1.1 kWh/day.
  - The load level applies only on days with an active PV system. It does not scale measured load
    (heat pump submeter, consumers with their own sensor) once the calibration passes it separately
    (`fit_pv(..., fixed=…)`).
- **Cooling with the heat pump:** a consumer of its own on the heat pump meter.
  - Cooling heat = heat transfer of the house (kWh per kelvin and day, from the heat demand) ×
    cooled share of the area × (damped daily maximum − cooling limit).
  - There is no fixed cooling season; the temperature decides. The damped daily maximum is a moving
    average with a time constant of 2 days: x = x_previous + (Tmax − x_previous) / 2. A solid house
    only heats up over several hot days; heat pump controllers likewise decide on a damped outdoor
    temperature.
  - The cooling limit is adjustable ("cool from", default 24 °C).
  - Validated against measured daily cooling energy of a reference house: with damping the model
    matches the cooling days clearly better than without; undamped, single hot days after cool
    spells are wrongly counted as cooling days.
  - Electricity = cooling heat / EER (air-source HP with surface cooling 4.5; ground/water passive 12).
  - An earlier flat approach (0.08 kWh per m² and kelvin at EER 3.5) overestimated cooling several
    times over compared with measured data.
- **Hot water with a heat pump:** COP 2.6 for air-source HP (at 7 °C, +0.03 per kelvin), 3.0 for
  ground/water. This accounts for tanks at 50–55 °C and the legionella cycle.
- **Building and heat pump in detail:**
  - Heat demand from the energy certificate, the building standard or the year of construction and
    renovations (roof, facade, windows, basement ceiling).
  - COP depending on the flow temperature (35/45/55 °C), optionally scaled to SCOP/SPF.
  - The size of the heat pump has three effects:
    - base consumption: controls, circulation pump, crankcase heater of air-source HPs in frost;
    - cycling when the heat pump drops below its minimum modulation (inverter ~30 %, on/off 100 %);
    - backup heater when the output is not enough on cold days.
  - Without details the size is estimated from the heat demand (2000 full-load hours).
- **Solar thermal:** an addition to any hot water source with collector area, type (flat/tube),
  orientation and optional heating support.
  - Daily yield = area × irradiation × system efficiency × orientation.
  - The yield covers up to 95 % of the hot water demand.
  - With heating support, 70 % of the surplus lowers the space heating demand.
  - Typical solar fraction for hot water: 50–65 %.
- **Heating limit:** default 15 °C, can be overridden per heating system. An automatically learnt
  heating limit made the backtests worse and is therefore not active.

## Range

The P10–P90 range combines three parts (added in quadrature):

1. **Weather:** spread of the scenario totals. As there are only as many scenarios as past years
   (about 8), it is at least the t-interval for a new year:
   t(n−1; 90 %) × standard deviation × √(1 + 1/n). The plain P10/P90 of 8 values contained a new
   year in only 68 % of the cases.
2. **Day-to-day deviations:** residual error σ per day. Deviations persist (holidays, guests, a new
   appliance); how long is shown by the residuals over 30- and 91-day windows (persistence). The
   variance of a sum over n days is n σ² × persistence(n). Assuming independent days would give
   about ±1 % on a year of household electricity, and reality would fall outside in 80 % of the
   cases.
3. **Uncertainty of the factors:** covariance of the factors from measured data (with persistence as
   design effect) and from the details (±25 %). Plus a surcharge for extrapolation: per consumer the
   share forecast / (forecast + 4 × measured) of the ±25 % remains. A heating factor learnt from
   September days says little about January; two measured winters leave ±2.5 % for the next one.

Backtest with synthetic houses and realistic weather (yearly, monthly and weather-pattern anomalies;
40 runs each, target 80 %):

| Case | earlier range method | current range method |
|---|---|---|
| Gas, monthly readings, 3 months from 1 Oct | 79 % | 78 % |
| Gas, monthly readings, 12 months | 75 % | 80 % |
| Heat pump, daily, 1 month from 1 Nov | 62 % | 68 % |
| Heat pump, daily, 12 months | 71 % | 72 % |
| Household electricity, lasting deviations, 12 months | 21 % | 68 % |
| Household electricity, lasting deviations, 1 month | 38 % | 85 % |

The individual findings are recorded with reproducible values as forecast accuracy tests in
`backend/tests/`.

## Verification

- Backtests on real histories: forecast from a cut-off date against actual consumption (year end,
  winter).
- Synthetic households: for typical setups (instant water heater, electric boiler, HP via the main
  meter, gas heating, EV, pool) the initial estimate must lie in plausible ranges (reference values
  from the German Stromspiegel and co2online).
- Unit tests for every consumer formula.
