[English](forecast-model.md) | **Deutsch**

# Prognosemodell von Meterbook

Ziel ist eine Verbrauchs- und Kostenprognose, die für jedes Haus funktioniert: ohne Verlauf aus den
Angaben zu Haushalt und Haustechnik, mit wachsendem Verlauf zunehmend aus den eigenen Messwerten.

## Grundidee: Verbraucher-Modell, an echten Daten kalibriert

1. **Verbraucher (Komponenten):** Jeder relevante Verbraucher wird physikalisch beschrieben und
   liefert für jeden Tag einen erwarteten Verbrauch. Dieser Wert hängt ab vom Wetter
   (Außentemperatur, Sonneneinstrahlung), vom Kalender (Jahreszeit, Wochentag, Saison) und von den
   Angaben des Nutzers.
2. **Zuordnung:** Jeder Verbraucher hängt an einem Zähler: Hauptstromzähler, Wärmepumpenzähler,
   Gaszähler, Ölzähler, Wärmemengenzähler, Wasserzähler, Einspeisezähler. Ein Verbraucher kann Strom
   **und** Wasser brauchen, etwa der Pool. Unterzähler für Strom (z. B. Wallbox) haben keine eigene
   Rolle im Modell; sie prognostizieren mit ihrem Vorjahresprofil, ihr Verbrauch steckt im
   Hauptzähler. Den Ladestrom einer Wallbox kennt das Modell über den Sensor beim E-Auto (siehe
   „Gemessene weitere Verbraucher und E-Autos“).
3. **Kalibrierung:** Für jeden Zähler mit Verlauf wird ein Faktor je Verbraucher geschätzt:
   Verbrauch pro Tag ≈ Σ Faktor × Verbraucher-Tageswert. Das geschieht per Ridge-Regression mit
   Startwert 1 (= die Angaben stimmen).
   - Wenige Daten: Die Faktoren bleiben nahe 1, die Prognose folgt den Angaben.
   - Viele Daten: Die Faktoren folgen den Messwerten. Verbraucher ohne Wirkung gehen gegen 0,
     unterschätzte steigen.
   - Faktoren sind nach unten (0,2) und oben (4) begrenzt, die Heizung bis 8: Ein falsch gewählter
     Baustandard allein macht bis Faktor 7 aus (KfW 40: 30 kWh/m², unsaniert: 200).
   - Die Stütze zu den Angaben ist robust: quadratisch nahe 1, ab 0,5 Abweichung nur noch linear.
     Braucht ein Verbraucher eindeutig ein Vielfaches der Angaben, kommt er dorthin, statt die
     Differenz in einen anderen Verbraucher zu schieben. Beispiel aus den Tests: wahrer Heizfaktor 5;
     eine rein quadratische Stütze ergab Heizung 4 und Warmwasser 4 (Prognose −11,6 %), die robuste
     Stütze Heizung 4,93 und Warmwasser 1,44 (Prognose −0,3 %).
   - Ein konstanter Restterm wird bewusst klein gehalten: Abweichungen landen bei den Verbrauchern,
     nicht in „nicht zugeordnet“.
   - Die Hilfsenergie einer Wärmepumpe (Standby, Umwälzpumpe, Kurbelwannenheizung) hat einen eigenen
     Faktor. Im Sommer zeigt ein Wärmepumpenzähler nur sie; ihr Faktor darf nicht den Heizstrom im
     Winter bestimmen. In Aufteilung und Faktor-Sätzen erscheint sie bei der Heizung.
   - Warmwasser hält sich viermal stärker an die Angaben (`PRIOR_STRENGTH`). Es läuft fast jeden Tag
     gleich, deshalb können Zählerdaten es kaum von Grundlast und Standby trennen. Ohne diese Stütze
     schob die Regression es auf den Mindestfaktor, sobald ein anderer Sommerverbraucher (Kühlen)
     falsch geschätzt war.
4. **Zeitliche Gültigkeit:** Jeder Verbraucher hat „seit/ab“ und optional „bis“. Kommt ein E-Auto
   ab März dazu, steigt die Prognose ab März, auch wenn die Daten es noch nicht kennen. Ein
   ersetzter Elektroboiler fällt ab dem Datum weg.
5. **Wetter-Szenarien statt einer Zahl:** Für die Zukunft rechnet das Modell
   - die nächsten 10 Tage mit der Vorhersage des Wetterdienstes,
   - danach mit dem Wetter **jedes vergangenen Jahres** für dieselben Kalendertage (Ensemble).

   Der Mittelwert der Szenarien ist die Prognose. Die Spanne (P10–P90) verbindet die Streuung der
   Wetterjahre mit der Unsicherheit des Modells, siehe „Spanne“. So zeigt sie, wie stark ein milder
   oder ein harter Winter das Ergebnis verschiebt und wie gut die Messwerte das Haus schon kennen.
6. **Erklärbarkeit:** Jede Prognose lässt sich nach Verbrauchern aufteilen („Wofür geht der Strom
   weg?“): Grundlast, Heizung, Warmwasser, Pool, E-Auto, Klima, PV-Eigenverbrauch.

## Wetterdaten

Der Wetterdienst wird je Objekt gewählt; „Automatisch“ nimmt in Deutschland den DWD, sonst
Open-Meteo. An den Dienst geht nur der auf ca. 1 km gerundete Ort.

- **DWD über [Bright Sky](https://brightsky.dev)** (Deutschland): Messwerte der nächsten
  Stationen, 10-Tage-Vorhersage (MOSMIX).
- **[Open-Meteo](https://open-meteo.com)** (weltweit, ohne API-Key, nicht-kommerziell, CC BY 4.0):
  Reanalyse (ERA5, ERA5-Land, ECMWF IFS) ab 1940 aus der Historical Weather API, die letzten Tage
  und die Vorhersage aus der Forecast API. Rasterdaten statt Stationen; eine gleichbleibende
  Abweichung fängt die Kalibrierung auf.

Beide liefern:

- Tagesmittel, -minimum und -maximum der Temperatur,
- Sonnenstunden,
- **Globalstrahlung (kWh/m²)**,
- Vorhersage für die nächsten Tage.

Wechseln Standort oder Dienst, werden die gespeicherten Wetterdaten verworfen und neu geladen,
damit die Reihe und die Normalwerte aus einer Quelle stammen.

Optional ersetzt der eigene Außenfühler aus Home Assistant die Temperatur. Die Normalwerte bilden
die vergangenen Jahre mit Wetterdaten (abgerufen ab 2015).

- **Heizgradtage je Heizgrenze:** Der Jahreswärmebedarf (Energieausweis, Baustandard oder Baujahr)
  wird mit den Heizgradtagen zur Heizgrenze der jeweiligen Heizung auf die Tage verteilt:
  Wärme(Tag) = Bedarf / HGT(Grenze) × (Grenze − Tagesmittel). Ein Normaljahr ergibt so den
  angegebenen Bedarf, egal welche Heizgrenze eingestellt ist. Mit einer festen Basis von 15 °C kämen
  bei einer Heizgrenze von 12 °C aus 12.000 kWh Bedarf nur 8.250 kWh heraus (−31 %), bei 18 °C
  16.724 kWh (+39 %).
- **Ohne vollständiges Wetterjahr** gilt ein Referenzklima: DWD-Monatsmittel Deutschland 1991–2020
  mit ±3,5 K Tagesstreuung, ≈ 2.400 Heizgradtage bei 15 °C (1.650 bei 12 °C, 3.290 bei 18 °C).
  Ein pauschaler Wert von 3.000 Heizgradtagen hätte die Heizung um 26 % zu niedrig angesetzt.
- Mit eigenem Fühler werden Vorhersage, vergangene Wetterjahre und Normalwerte (alles vom Wetterdienst)
  um die mittlere Abweichung Fühler − Wetterdienst verschoben (ab 30 gemeinsamen Tagen). Sonst wäre das Modell auf
  den Fühler kalibriert, rechnete aber mit den kälteren oder wärmeren Werten des Dienstes weiter.
- Fehlt einem Wetterjahr ein Tag, nimmt das Jahr seinen nächsten Nachbartag. So bleibt jedes
  Szenario über alle Tage dasselbe Wetterjahr. Gibt es noch kein vollständiges Jahr, nutzt die
  Prognose die gemessenen Tage derselben Jahreszeit aus allen Jahren.
- Tage, die der Dienst nicht liefern kann (Stationsausfall, keine Strahlungswerte), werden nach
  einem vollständigen Abruf nicht bei jeder Aktualisierung erneut für alle Jahre angefragt.
- Ein neuer Standort oder Dienst verwirft die gespeicherten Wetterdaten; die nächste Aktualisierung
  lädt neu.

## Verbraucher und ihre Angaben

| Verbraucher | Angaben (Pflicht fett) | Physik / Tageswert |
|---|---|---|
| **Haushalt (Grundlast)** | **Personen**, Wohnfläche, Haushaltstyp (sparsam / durchschnittlich / viele Geräte), Homeoffice-Tage, Kochen elektrisch/Gas | Jahresbedarf nach Personen und Ausstattung; Jahresverlauf über Tageslicht (Beleuchtung ±12 %), Homeoffice-Zuschlag an Werktagen |
| **Raumheizung** | **Art** (Luft-WP, Sole-WP, Wasser-WP, Gas-Brennwert, Gas alt, Öl, Pellets, Fernwärme, Strom-Direkt, Nachtspeicher), **beheizte Fläche**, Baustandard (Altbau unsaniert … Passivhaus), Baujahr mit Sanierungen oder Wert aus dem Energieausweis (kWh/m²·a), Raumtemperatur, Heizgrenze, Vorlauftemperatur; nur bei gleichzeitig laufenden Heizungen: Anteil am Wärmebedarf | Wärmebedarf = Bedarf je Heizgradtag × HGT(Tag); WP-Strom = Wärme / COP(Außentemperatur, Vorlauftemperatur) + Hilfsenergie; Kessel: Wärme / Nutzungsgrad. Laufen mehrere Heizungen gleichzeitig (Hybrid, vergessenes Enddatum), teilen sie den Bedarf: angegebener Anteil, sonst gleichmäßig |
| **Warmwasser** | **Bereitung** (über Heizung/WP, Elektroboiler, Durchlauferhitzer, Gas-Therme, Solarthermie + Nachheizung, Fernwärme), **Personen**, Verbrauch (sparsam/normal/hoch bzw. Liter je Person und Tag), Speichergröße (Schnellwahl: kein Speicher, ≈ 120, 300, 500 l; ohne Angabe 300 l, Elektroboiler 80 l), Zirkulation ja/nein | Nutzwärme = Liter × 4,186 × (Zapftemperatur − Kaltwasser(Saison)) / 3600; dazu Speicherverlust 0,3 + 0,004 × Liter kWh/Tag (keiner ohne Speicher, z. B. Kombitherme, und beim Durchlauferhitzer) und Zirkulation; WP mit COP Warmwasser; Solarthermie deckt je nach Einstrahlung einen Anteil |
| **Pool** | Volumen m³, **Saison** (von/bis Monat), Pumpenleistung W und Laufzeit h/Tag, Heizung (keine / WP / elektrisch / solar / über Haus-WP), Zieltemperatur, Abdeckung ja/nein, Füllung/Nachfüllen | Pumpe: W × h; Wärmeverlust ∝ (Ziel − Luft) × Fläche × (Abdeckung 0,4 / offen 1); solarer Gewinn über Einstrahlung; Heizstrom = Wärme / COP; Wasser: Verdunstung + Erstbefüllung |
| **E-Auto** | Fahrzeuge, **km/Jahr** oder km/Woche, Verbrauch kWh/100 km, Anteil Laden zu Hause %, Ladeverluste, Ladetage (täglich/Werktage/Wochenende), PV-Überschussladen ja/nein, optional Wallbox-Sensor aus Home Assistant | Tagesbedarf nach Ladetagen; mehr bei Kälte: +1,5 % je Grad Tagesmittel unter 15 °C (+22 % bei 0 °C, +30 % bei −5 °C), so skaliert, dass das Jahr ungefähr zur angegebenen Fahrleistung passt; beim Überschussladen zählt die Ladung ganz als Tageslast (übrige Last zu 40 %), in Startschätzung und kalibrierter Prognose gleich; mit Wallbox-Sensor gelten die gemessenen Tageswerte (Anteil zu Hause und Ladeverluste stecken schon darin) |
| **Klimaanlage** | gekühlte Fläche, Effizienz (SEER), Kühlgrenze (z. B. 24 °C), Nutzung (selten/normal/oft) | Kühlbedarf ∝ Kühlgradtage (Tagesmaximum über Grenze) / SEER |
| **PV-Anlage** | **kWp**, Ausrichtung (Süd/Ost-West/…), Neigung, Speicher kWh, Inbetriebnahme | Ertrag = kWp × Globalstrahlung × Ausrichtungsfaktor × Performance Ratio; Eigenverbrauch aus Tageslast und Ertrag, mit Speicher höher; senkt Bezug, ergibt Einspeisung |
| **Weitere Verbraucher** | frei: Name, kWh/Jahr oder Watt × Stunden/Tag, ganzjährig/saisonal/Wochentage, Zähler | z. B. Sauna, Aquarium, Kühltruhe, Server, Werkstatt, Teichpumpe |
| **Gas-Kochen** | ja/nein | 500 kWh Gas im Jahr, 250 kWh weniger Strom |

Standardwerte (Bedarf je Person, COP-Kurven, Baustandard-Kennwerte, Speicherverluste …) stehen
zentral in `backend/src/meterbook/domain/model_defaults.py` und sind dort dokumentiert. Der Nutzer
kann jeden Wert überschreiben.

## Zähler-Zuordnung

Die Zuordnung ergibt sich automatisch aus den Angaben und ist je Verbraucher änderbar. Gibt es
mehrere Wärmepumpen nacheinander, gilt an jedem Tag die Zählerart der dann aktiven.

- Wärmepumpe „über den Hauptzähler“ → Heizung und WP-Warmwasser am Hauptstromzähler;
  „eigener Zähler“ → am Wärmepumpenzähler, der Hauptzähler enthält sie bei „Unterzähler“ trotzdem.
- PV: Eigenverbrauch senkt den Bezug, Überschuss geht an den Einspeisezähler.
- Gasheizung, Gas-Warmwasser, Gas-Kochen → Gaszähler.
- Haushalt und Pool → Wasser am Wasserzähler (der Haushaltswert enthält das Warmwasser). Ein
  Gartenzähler wird vom Abwasser abgezogen, aber nicht modelliert.
- **Mehrtarif (z. B. HT- und NT-Zähler, bis zu sechs Zählwerke):** Alle Register sehen das ganze
  Haus, nur nach Tarifzeit getrennt. Das Modell wird einmal auf die Summe aller Register kalibriert;
  jedes Register bekommt seinen gemessenen Anteil je Kalendermonat (Nachtspeicher und WP-Tarife laden im Winter nachts mehr). Würde jedes
  Register allein kalibriert, lernte es das ganze Haus mit unsinnigen Faktoren (im synthetischen
  Test mit Nachtspeicherheizung NT: „Haushalt 0,20, Heizung 0,83“).

## Ablauf je Zähler

1. Tagesverbrauch aus den Ablesungen, ohne Ausnahmezeiträume.
2. Verbraucher-Tageswerte für alle Tage mit Daten, mit dem gemessenen Wetter.
3. Kalibrierung (Ridge, Startwert 1). Gütemaße: R², mittlerer Fehler, Anzahl Tage.
4. Zukunft: Ensemble über Wetterjahre → Erwartungswert, P10, P90 je Tag.
5. Kosten aus Tagesverbrauch und Verträgen, für Erwartungswert und Spanne.

Reichen die Daten nicht für eine Kalibrierung (unter 14 Tagen), bleibt es bei den Angaben
(Faktoren = 1). Die Spanne enthält dann pauschal ±25 % Modellunsicherheit, weil noch kein
Restfehler bekannt ist.

**Zwei Ablesungen genügen:** Die Zählerstände der letzten Jahresabrechnung (zwei Ablesungen, ein
Jahr auseinander) kalibrieren das Modell als ein Zeitraum. Würden wenige lange Zeiträume gleichmäßig
auf die Tage verteilt und Tag für Tag verglichen, lernte das Modell, im Sommer werde so viel geheizt
wie im Winter. Der Einrichtungsassistent fragt deshalb optional den Stand der letzten Abrechnung mit
Datum ab. Tage mit ungültigen Werten (NaN, unendlich) bleiben bei der Kalibrierung außen vor. Zähler
ohne passende Verbraucher, zum Beispiel ein freier Zähler in km, nutzen weiter das Vorjahresprofil.

## Umsetzung im Detail

- **Kalibrierung auf Ablesezeiträumen:** Ablesungen liegen oft Tage auseinander. Deshalb wird der
  gemessene Verbrauch je Zeitraum zwischen zwei Ablesungen mit der Modellsumme verglichen,
  gewichtet mit 1/Länge. Mit täglichen Home-Assistant-Abrufen werden die Zeiträume zu Tagen. Nur
  wenn vollständige Zeiträume weniger als die Hälfte der Tage abdecken, wird tageweise verglichen.
- **Gemessene Unterzähler:** Hat eine Wärmepumpe einen eigenen Zähler hinter dem Hauptzähler, gehen
  dessen Messwerte direkt in den Hauptzähler ein. Für Tage vor seiner ersten Ablesung und für die
  Zukunft geht das kalibrierte Modell des Unterzählers ein. Die Wärmepumpe wird also nur an einer
  Stelle kalibriert: Hauptzähler und Wärmepumpenzähler zeigen für Heizung, Warmwasser und Kühlen
  dieselben Faktoren und dieselben Sätze („Heizung braucht 30 % weniger …“).
- **Gemessene weitere Verbraucher und E-Autos:** Ein weiterer Verbraucher kann einen
  Home-Assistant-Zählersensor nennen (kWh, bei Wasser m³; Gas in m³ wird mit dem Brennwert des
  Gaszählers umgerechnet), ein E-Auto den Energiezähler seiner Wallbox (kWh). Der Wallbox-Zähler
  misst nur, was zu Hause geladen wird, samt Ladeverlusten; Laden unterwegs bleibt außen vor. Ein
  Sensor darf nur an einem Verbraucher hängen, sonst zählte er doppelt.
  Meterbook holt die Tageswerte aus der Langzeitstatistik von Home Assistant (`change` je Tag,
  Tabelle `consumer_day`), beim Speichern eines neuen Sensors und danach alle sechs Stunden.
  Gemessene Tage gehen so ein, wie sie sind. Für die übrigen Tage (vor dem Einbau und in der
  Zukunft) gilt das Mittel desselben Kalendermonats, sonst das Mittel des letzten Jahres. Ab 7 Tagen
  Messung bleibt der Faktor dieses Verbrauchers in der Kalibrierung fest bei 1. Bei der Aufteilung
  der Hochrechnung wird er nicht mitskaliert. Mit weniger Tagen gilt für die übrigen Tage weiter die
  Schätzung.
- **PV zweistufig, abwechselnd:** Der Eigenverbrauch hängt nicht linear von der Last ab, der
  Speicher ist begrenzt. Deshalb läuft die Kalibrierung in zwei Stufen, dreimal abwechselnd:
  1. Verbraucher-Faktoren an **allen** Tagen kalibrieren; an PV-Tagen gilt als Last der Netzbezug
     plus der mit der aktuellen PV-Anpassung geschätzte Eigenverbrauch.
  2. Lastniveau und PV-Faktor per Rastersuche an PV-Tagen anpassen. Jeden Tag wird dabei die
     Speicherlogik neu gerechnet.

  Nutzte Stufe 1 nur Tage ohne PV, lernte das Modell bei einer Anlage, die älter ist als der
  Zählerverlauf (der Normalfall), keinen Verbraucher, nur ein Gesamt-Lastniveau. Im synthetischen
  Test (8 kWp, 8 kWh Speicher) lag das Jahr so 7 % zu niedrig, der Juli bei 0,0 statt 1,1 kWh/Tag.
  - Das Lastniveau gilt nur an Tagen mit aktiver PV-Anlage. Gemessene Last (Wärmepumpen-Unterzähler,
    Verbraucher mit eigenem Sensor) skaliert es nicht mit, sobald die Kalibrierung sie getrennt
    übergibt (`fit_pv(..., fixed=…)`).
- **Kühlen mit der Wärmepumpe:** eigener Verbraucher am Wärmepumpenzähler.
  - Kühlwärme = Wärmedurchgang des Hauses (kWh je Kelvin und Tag, aus dem Wärmebedarf) ×
    gekühlter Flächenanteil × (gedämpftes Tagesmaximum − Kühlgrenze).
  - Eine feste Kühlsaison gibt es nicht, die Temperatur entscheidet. Das gedämpfte Tagesmaximum
    ist ein gleitender Mittelwert mit Zeitkonstante 2 Tage: x = x_Vortag + (Tmax − x_Vortag) / 2.
    Ein massives Haus heizt sich erst über mehrere heiße Tage auf; die Regler von Wärmepumpen
    entscheiden ebenso nach einer gedämpften Außentemperatur.
  - Die Kühlgrenze ist einstellbar („Kühlen ab“, Standard 24 °C).
  - Geprüft an gemessenen Tageswerten der Kühlenergie eines Referenzhauses: Mit Dämpfung trifft das
    Modell die Kühltage deutlich besser als ohne; einzelne heiße Tage nach kühlen Phasen werden
    ungedämpft fälschlich als Kühltage gerechnet.
  - Strom = Kühlwärme / EER (Luft-WP mit Flächenkühlung 4,5; Sole/Wasser passiv 12).
  - Ein früherer Pauschalansatz (0,08 kWh je m² und Kelvin bei EER 3,5) überschätzte das Kühlen im
    Vergleich mit Messwerten um ein Mehrfaches.
- **Warmwasser mit Wärmepumpe:** COP 2,6 bei Luft-WP (7 °C, +0,03 je Kelvin), 3,0 bei Sole/Wasser.
  Damit sind Speicher auf 50–55 °C und Legionellenschaltung berücksichtigt.
- **Gebäude und Wärmepumpe im Detail:**
  - Wärmebedarf aus dem Energieausweis, aus dem Gebäudestandard oder aus Baujahr und
    Sanierungsmaßnahmen (Dach, Fassade, Fenster, Kellerdecke).
  - COP abhängig von der Vorlauftemperatur (35/45/55 °C), optional auf SCOP/JAZ skaliert.
  - Die Größe der Wärmepumpe wirkt dreifach:
    - Grundverbrauch: Regelung, Umwälzpumpe, Kurbelwannenheizung bei Luft-WP im Frost;
    - Takten, wenn die Wärmepumpe unter ihre Mindestmodulation fällt (Inverter ~30 %, ein/aus 100 %);
    - Heizstab, wenn die Leistung an kalten Tagen nicht reicht.
  - Ohne Angabe wird die Größe aus dem Wärmebedarf geschätzt (2000 Volllaststunden).
- **Solarthermie:** Zusatz zu jeder Warmwasserbereitung mit Kollektorfläche, Bauart
  (Flach/Röhre), Ausrichtung und optionaler Heizungsunterstützung.
  - Tagesertrag = Fläche × Einstrahlung × Systemwirkungsgrad × Ausrichtung.
  - Der Ertrag deckt bis zu 95 % des Warmwasserbedarfs.
  - Mit Heizungsunterstützung senken 70 % des Überschusses den Heizwärmebedarf.
  - Typischer solarer Deckungsanteil beim Warmwasser: 50–65 %.
- **Heizgrenze:** Standard 15 °C, je Heizung überschreibbar. Eine automatisch gelernte Heizgrenze
  hat die Rückblick-Tests verschlechtert und ist deshalb nicht aktiv.

## Spanne

Die Spanne P10–P90 verbindet drei Teile (quadratisch addiert):

1. **Wetter:** Streuung der Szenario-Summen. Weil es nur so viele Szenarien wie vergangene Jahre
   gibt (etwa 8), ist sie mindestens das t-Intervall für ein neues Jahr:
   t(n−1; 90 %) × Standardabweichung × √(1 + 1/n). Das eigene P10/P90 von 8 Werten hielt ein neues
   Jahr nur in 68 % der Fälle.
2. **Abweichungen von Tag zu Tag:** Restfehler σ je Tag. Abweichungen halten an (Urlaub, Gäste, ein
   neues Gerät); wie lange, zeigen die Restfehler über 30- und 91-Tage-Fenster (Persistenz). Die
   Varianz einer Summe über n Tage ist n σ² × Persistenz(n). Unter der Annahme unabhängiger Tage
   ergäbe sich beim Haushaltsstrom etwa ±1 % aufs Jahr, die Wirklichkeit läge dann in 80 % der
   Fälle außerhalb.
3. **Unsicherheit der Faktoren:** Kovarianz der Faktoren aus Messdaten (mit Persistenz als
   Design-Effekt) und den Angaben (±25 %). Dazu ein Zuschlag fürs Hochrechnen: Je Verbraucher bleibt
   von den ±25 % der Anteil Prognose / (Prognose + 4 × gemessen). Ein Heizfaktor aus Septembertagen
   sagt wenig über den Januar; zwei gemessene Winter lassen ±2,5 % auf den nächsten.

Rückblick-Test mit synthetischen Häusern und realistischem Wetter (Jahres-, Monats- und
Wetterlagen-Anomalien; je 40 Durchläufe, Soll 80 %):

| Fall | frühere Spanne | heutige Spanne |
|---|---|---|
| Gas, monatliche Ablesung, 3 Monate ab 01.10. | 79 % | 78 % |
| Gas, monatliche Ablesung, 12 Monate | 75 % | 80 % |
| Wärmepumpe, täglich, 1 Monat ab 01.11. | 62 % | 68 % |
| Wärmepumpe, täglich, 12 Monate | 71 % | 72 % |
| Haushaltsstrom, anhaltende Abweichungen, 12 Monate | 21 % | 68 % |
| Haushaltsstrom, anhaltende Abweichungen, 1 Monat | 38 % | 85 % |

Die einzelnen Befunde stehen mit nachrechenbaren Werten als Tests zur Prognosegenauigkeit in
`backend/tests/`.

## Prüfung

- Rückblick-Tests an echten Verläufen: Prognose ab Stichtag gegen tatsächlichen Verbrauch
  (Jahresende, Winter).
- Synthetische Haushalte: Für typische Konstellationen (Durchlauferhitzer, Elektroboiler,
  WP über Hauptzähler, Gasheizung, E-Auto, Pool) muss die Startschätzung in plausiblen Bereichen
  liegen (Vergleichswerte Stromspiegel/co2online).
- Einheitentests je Verbraucher-Formel.
