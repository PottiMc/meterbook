[English](README.md) | **Deutsch**

# Meterbook

Selbst gehostete App für Zählerstände und Nebenkosten, eng an Home Assistant angebunden.

Meterbook verwaltet Zählerstände, Lieferverträge und Abschläge an einem Ort, berechnet Verbrauch und
Kosten für jeden Zeitraum und rechnet das restliche Jahr mit einem Modell aus Haushalt und Wetter
hoch. Es läuft als Home-Assistant-App (früher Add-on) oder als eigenständiger Docker-Container.
Alle Daten bleiben auf dem eigenen Rechner.

> **Stand:** frühe Entwicklung. Die Etappen 1 bis 4 und der erste Teil von Etappe 5 sind umgesetzt
> (siehe [ROADMAP.de.md](ROADMAP.de.md)). Das Datenmodell kann sich noch ändern; bitte Sicherungen anlegen.

![Übersicht: Kosten des Jahres, Abschlagssaldo und letzter Stand jedes Zählers](docs/screenshots/overview.png)

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/analysis.png" alt="Auswertung eines Zählers: Monatsvergleich mit dem Vorjahr und Prognose für den laufenden Monat"></td>
    <td width="50%"><img src="docs/screenshots/household.png" alt="Haushalt und Technik: die Angaben, mit denen das Prognosemodell startet"></td>
  </tr>
  <tr>
    <td><b>Auswertung:</b> Monat für Monat gegen das Vorjahr, Prognose schraffiert, Temperatur im Detail.</td>
    <td><b>Haushalt &amp; Technik:</b> Heizung, Warmwasser, PV, E-Autos und weitere Verbraucher für die Prognose.</td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/consumers.png" alt="Aufteilung der Stromprognose nach Verbrauchern"></td>
    <td align="center"><img src="docs/screenshots/mobile-overview.png" alt="Übersicht auf dem Handy" width="260"></td>
  </tr>
  <tr>
    <td><b>Wohin geht der Strom?</b> Das Verbrauchermodell, an den Ablesungen kalibriert.</td>
    <td><b>Auf dem Handy:</b> als App auf dem Startbildschirm oder in der Home-Assistant-App.</td>
  </tr>
</table>

<sub>Screenshots auf Englisch, mit echten Zählerständen eines Haushalts; Namen, Haushaltsangaben und
Vertragsdaten sind ersetzt. Die Oberfläche gibt es auch auf Deutsch.</sub>

## Funktionen

- **Zähler:** Strom, Einspeisung (PV), Wärmepumpe, Kalt- und Warmwasser, Gas (m³ werden mit
  Brennwert und Zustandszahl in kWh umgerechnet), Wärme, Öl und freie Zähler mit beliebiger
  Einheit. Steigende Zähler, fallende Füllstände mit Nachfüllen und Zähler mit Einzelwerten.
- **Besondere Zähler:** Unterzähler (z. B. eine Wärmepumpe hinter dem Hauptzähler),
  Mehrtarifzähler (bis zu sechs Zählwerke: HT/NT, HP/HC, F1–F3, P1–P6 …), Gartenwasserzähler mit Abzug beim Abwasser, virtuelle
  Zähler mit Formel über andere Zähler (`[2] - [5]`, `[7] / [5]`). Getauschte Zähler werden
  verkettet, die Statistik läuft ohne Lücke über den Wechsel.
- **Ablesungen:** alle Zähler in einem Durchgang erfassen, täglich aus Home Assistant abrufen (samt
  jahrelanger Vorgeschichte aus der Langzeitstatistik) oder importieren. Auffällige Werte landen zuerst in der Prüfliste.
- **Verträge:** Grundpreis pro Jahr, Monat oder Tag, Arbeitspreis (brutto oder netto plus Steuer)
  je kWh, MWh, Therm, MJ oder je Zählereinheit (m³, Gallonen, ccf), Zählerkosten, Preisänderungen
  innerhalb eines Vertrags, bis zu sechs Zeittarife, Staffelpreise, Leistungspreis je kW,
  wiederkehrende Gutschrift, fester, prozentualer und Neukundenbonus, Preisbremse mit
  Entlastungskontingent, Abwasser nach Menge (mit anrechenbarem Anteil), als fester Betrag oder im
  Wasserpreis enthalten, Abschlagsplan (z. B. 11 Raten), Saldierung bei Einspeisung, Erinnerung an
  die Kündigungsfrist.
- **Land des Objekts:** Das Land bestimmt Steuersätze, Einheiten, Zahlen- und Datumsformat, °C oder
  °F, die Bezeichnung der Zählpunkt-ID (Marktlokation, EAN, MPAN, POD, CUPS …) und welche
  Vertragsfelder erscheinen. Profile gibt es für DE, AT, CH, FR, BE, NL, LU, GB, IE, IT, ES, PT,
  PL, CZ, DK, SE, NO, FI, US, CA und AU; andere Länder starten ohne Vorgaben und zeigen alle Felder.
  Das Profil schlägt nur vor: Steuersätze sind Vorgaben zum Prüfen, und „Alle Felder zeigen“ macht
  in jedem Land alles sichtbar.
- **Auswertung:** Tag, Woche, Monat, Jahr, Vertragslaufzeit oder freier Zeitraum; Monatsvergleich
  mit den Vorjahren, Verbrauchs-Heatmap, Kostenaufteilung, Abschlagssaldo (Rückerstattung oder
  Nachzahlung) und empfohlener Abschlag, wetterbereinigter Vergleich.
- **Prognose:** ein Haushaltsmodell aus Verbrauchern (Grundlast, Heizung, Warmwasser, Wärmepumpe,
  Pool, E-Auto, Klimaanlage, PV mit Speicher, weitere Verbraucher), an den eigenen Ablesungen
  kalibriert und mit dem Wetter aller vergangenen Jahre gerechnet. Jede Prognose hat eine Spanne
  und lässt sich nach Verbrauchern aufteilen. Details:
  [docs/forecast-model.de.md](docs/forecast-model.de.md).
- **Ausnahmezeiträume:** Urlaub, Leerstand oder ein Rohrbruch bleiben aus Modell und Vergleich
  heraus.
- **Ableseerinnerungen** für Zähler, die von Hand abgelesen werden: alle n Tage und/oder zu festen
  Stichtagen (z. B. 31. Dezember), als Benachrichtigung über Home Assistant oder als Kalenderdatei
  (ICS) für jede Kalender-App.
- **Mehrere Objekte**, bei Bedarf jedes mit eigener Home-Assistant-Verbindung.
- **Datensicherung:** automatische Sicherungen der Datenbank mit Integritätsprüfung bei jedem Start,
  dazu ein kompletter Export als JSON, der sich wieder einspielen lässt.
- **Einrichtungsassistent** beim ersten Start; als Web-App (PWA) installierbar, helles und dunkles
  Design, fürs Handy gebaut.
- **Sprachen:** Deutsch und Englisch; Französisch, Italienisch, Spanisch, Portugiesisch, Polnisch,
  Schwedisch, Dänisch, Norwegisch und Niederländisch sind maschinell übersetzt (in der App
  gekennzeichnet).

## Installation

### Home-Assistant-App (empfohlen)

Die App läuft in Home Assistant, öffnet sich in der Seitenleiste (Ingress) und nutzt den Zugang
des Supervisors; ein Token ist nicht nötig. Hinein kommt nur, wer in Home Assistant angemeldet
ist; die App öffnet keinen eigenen Port. Die Daten sind Teil der Home-Assistant-Backups, und
Meterbook sichert seine Datenbank zusätzlich selbst (täglich, vor Updates und Importen;
*Mehr → Datensicherung*).

1. In Home Assistant *Einstellungen → Apps → App installieren → ⋮ → Repositories* öffnen und
   `https://github.com/PottiMc/meterbook` hinzufügen.
2. „Meterbook“ installieren (fertig gebaut für amd64 und aarch64, z. B. Raspberry Pi 4/5), starten
   und über die Seitenleiste öffnen.

Updates erscheinen in Home Assistant wie bei jeder anderen App, mit Änderungsprotokoll; Meterbook
sichert seine Datenbank, bevor eine neue Version sie ändert.

**Beta-Kanal:** Testversionen laufen als eigene App „Meterbook Beta“ neben dem stabilen, mit
eigenen Daten und Sensoren. Repository: `https://github.com/PottiMc/meterbook#beta`. Details:
[docs/release-channels.de.md](docs/release-channels.de.md).

**Lokale App** (um Änderungen aus den Quellen auszuprobieren): `python scripts/build_addon.py`
erzeugt `build/addon/meterbook`; diesen Ordner in die Freigabe `addons` von Home Assistant kopieren
(Samba- oder SSH-App), dann *App installieren → ⋮ → Nach Updates suchen* und „Meterbook“ bei den
lokalen Apps installieren. Home Assistant baut es dann auf dem Gerät, das dauert einige Minuten.

### Docker (eigenständig)

```sh
docker compose up -d
```

Dann http://localhost:8099 öffnen. Die Daten liegen im Volume `meterbook-data` (eingehängt unter
`/data`). `TZ` in `docker-compose.yml` auf die eigene Zeitzone setzen. Ohne Docker Compose, mit dem
fertigen Image (amd64 und arm64):

```sh
docker run -d -p 127.0.0.1:8099:8099 -v meterbook-data:/data -e TZ=Europe/Berlin ghcr.io/pottimc/meterbook:latest
```

`docker build -t meterbook .` baut das Image stattdessen aus den Quellen.

Meterbook hat keine eigene Anmeldung, deshalb ist es in beiden Beispielen nur von diesem Rechner aus
erreichbar. Für andere Geräte einen Reverse Proxy mit Anmeldung davorschalten.

## Home Assistant verbinden

Als App ist Meterbook automatisch verbunden. Als eigenständiger Container unter
*Mehr → Home Assistant* die Adresse von Home Assistant und ein langlebiges Zugangstoken eintragen
(in Home Assistant: eigenes Profil → *Sicherheit*, ganz unten bei den langlebigen Tokens). Das
Token wird nur gespeichert, nie wieder angezeigt.

Jedes Objekt kann die gemeinsame Verbindung nutzen, eine eigene Home-Assistant-Instanz (Adresse und
Token) oder keine. In den Einstellungen eines Zählers wählst du den Sensor, der seinen Stand liefert.

- **Täglicher Abruf** (standardmäßig an, 20:00): Der Wert des Sensors zu dieser Uhrzeit wird aus dem
  Verlauf gelesen und ausdrücklich in die Einheit des Zählers umgerechnet. Auffällige Werte (falsche
  Einheit, fallender Stand, ungewöhnlich hoher Verbrauch, `unknown`/`unavailable`) landen in der
  Prüfliste und zählen erst nach deiner Bestätigung. Verpasste Tage werden bis 9 Tage zurück
  nachgeholt (Home Assistant hält den Verlauf standardmäßig 10 Tage). Ein Abruf ändert nie die
  Einstellungen eines Zählers.
- **Vorgeschichte übernehmen** (je Zähler unter *Ablesungen → Home Assistant*): Ältere Stände kommen
  aus der Langzeitstatistik, die Home Assistant für Zählersensoren (state_class
  `total`/`total_increasing`) dauerhaft aufbewahrt. Meterbook übernimmt den Zählerstand am Ende
  jedes Tages, jeder Woche oder jedes Monats, auf Wunsch nur für einen Zeitraum, und zeigt vorher
  eine Vorschau. Zeiträume mit vorhandener Ablesung bleiben unverändert, die Werte werden in die
  Einheit des Zählers umgerechnet, und auffällige Werte (Zählerwechsel, Ausreißer) landen mit
  denselben Prüfungen wie beim täglichen Abruf in der Prüfliste. Vor dem Import wird eine
  Sicherung angelegt. Der Einrichtungsassistent bietet das gleich nach dem Zuordnen der Sensoren
  für alle Zähler auf einmal an.
- **Sensoren an Home Assistant senden** (standardmäßig aus): je Zähler Stand, Verbrauch und Kosten
  des laufenden Jahres, Hochrechnung fürs Jahr, Abschlagssaldo und empfohlener Abschlag als
  `sensor.meterbook_…`, dazu `sensor.meterbook_<objekt>_review` mit der Zahl der Werte in der
  Prüfliste.
- **Gemessene Verbraucher:** Ein Verbraucher im Haushaltsmodell (z. B. die Wallbox beim E-Auto oder die Sauna) kann
  einen Energiesensor nennen. Meterbook liest dann alle sechs Stunden dessen Tageswerte aus der
  Langzeitstatistik von Home Assistant und nutzt sie statt der Schätzung.
- **Außentemperatur:** Optional ersetzt der eigene Außenfühler aus der Langzeitstatistik die
  Temperatur des Wetterdienstes.
- **Ableseerinnerung** (standardmäßig aus): Einmal am Tag zur gewählten Uhrzeit prüft Meterbook,
  welche manuellen Zähler fällig sind (Standard-Intervall für alle Zähler, eigenes Intervall oder
  feste Stichtage je Zähler), und schickt eine Benachrichtigung über einen `notify`-Dienst deiner
  Wahl (z. B. die Companion-App) oder als dauerhafte Benachrichtigung. Solange ein Zähler fällig
  bleibt, wird nach einigen Tagen erneut erinnert; sind alle abgelesen, verschwindet die Meldung.
  Den Ableseplan gibt es auch als Kalenderdatei (ICS).
- **Langzeitstatistik** (standardmäßig aus): Nach dem täglichen Abruf schreibt Meterbook Verbrauch
  und Kosten jedes Zählers je Tag als externe Statistik (`meterbook:meter_<id>_consumption`,
  `…_costs`) in Home Assistant, samt der ganzen Vorgeschichte aus den Ablesungen. Sie lassen sich im
  Energie-Dashboard auswählen, auch für Zähler ohne Sensor. Dafür braucht die Verbindung
  Administratorrechte (als App hat sie die).

## Import

Unter *Mehr → Import*:

- **EHW+-Objektexport (JSON)** mit Vorschau auf Zähler, Ablesungen, Verträge und Warnungen, bevor
  etwas gespeichert wird. Ein neuerer Export desselben Objekts ergänzt beim erneuten Import nur das
  Neue. Die Originaldatei wird archiviert.
- **CSV.** Die englische Vorlage ([docs/meterbook-template.csv](docs/meterbook-template.csv)) hat
  die Spalten `meter;kind;unit;timestamp;value;comment`. Deutsche Spaltennamen werden ebenso
  erkannt; die deutsche Vorlage ([docs/meterbook-template.de.csv](docs/meterbook-template.de.csv))
  beginnt mit

  ```text
  zaehler;art;einheit;zeitpunkt;stand;kommentar
  ```

  Mehrere Zähler können in einer Datei stehen; sie werden über den Namen (oder die Zählernummer in
  einer optionalen Spalte `zaehlernummer`) zugeordnet, unbekannte Namen legen neue Zähler an.
  Datumsangaben deutsch (`31.01.2026 08:00`) oder ISO (`2026-01-31 08:00`), Dezimalkomma und
  Dezimalpunkt gehen beide. Eine Spalte `verbrauch` statt `stand` summiert Verbrauchswerte auf.
  Eine Datei mit nur zwei Spalten (Zeitpunkt; Stand) lässt sich in einen gewählten Zähler
  importieren. Als Zählerart gehen deutsche Namen (`Strom`, `Kaltwasser`, `Gas`, …) und die
  englischen Schlüssel (`electricity`, `water_cold`, …).

  Die App bietet die Vorlage zum Herunterladen an (`GET /api/import/csv/template`, mit `?lang=de`
  auf Deutsch).

## So rechnet Meterbook Verbrauch und Kosten

- Der Verbrauch zwischen zwei Ablesungen wird linear über die Zeit verteilt und auf Kalendertage
  aufgeteilt. Jede Statistik (Tag, Woche, Monat, Jahr, Vertragslaufzeit, freier Zeitraum) summiert
  diese Tageswerte.
- Getauschte Zähler werden verkettet (Vorgänger → Nachfolger), die Statistik läuft über den Wechsel.
- Ein kleiner Rücksprung des Zählerstands gilt als Korrektur (kein negativer Verbrauch), ein großer
  als Neustart, zwei Ablesungen zur selben Zeit mit großem Rücksprung als Zählerwechsel.
- Die Tageskosten nutzen den an diesem Tag gültigen Vertrag: Arbeitspreis (brutto oder netto plus
  Steuer), Preisbremse mit Tagesanteil des Entlastungskontingents, Grundpreis und Zählerkosten
  anteilig, Neukundenbonus verteilt auf die ersten 365 Vertragstage. Der neueste Vertrag läuft nach
  seinem Ende weiter, bis ein Nachfolger eingetragen ist.
- Verträge können Preise ab einem Datum ändern und haben Preise für bis zu sechs Zählwerke, dazu
  feste, prozentuale und einmalige Boni, einen Grundpreis fürs Abwasser und Monate ohne Abschlag.
- Preiseinheiten: Die Zählereinheit wird in die Einheit des Preises umgerechnet (über den
  Energiefaktor in kWh, dann MWh, MJ oder Therm; m³ in Gallonen oder ccf). „Je Zählereinheit“
  rechnet den Zählerwert direkt ab, z. B. Gas je m³ oder Smc.
- Staffelpreise: Die Grenzen der Stufen je Jahr oder Monat werden gleichmäßig auf die Tage
  verteilt, so wird jeder Tag für sich abgerechnet; über der letzten Stufe gilt der Arbeitspreis.
  Stufen gelten für Eintarif-Verbrauch und ändern sich nicht innerhalb eines Vertrags (dafür einen
  neuen Vertrag anlegen).
- Grundpreis und Leistungspreis (Preis je kW × Vertragsleistung) gelten pro Tag, pro Monat oder pro
  n Monate und werden auf die Tage verteilt; eine wiederkehrende Gutschrift (z. B. die
  niederländische Energiesteuer-Ermäßigung) verteilt sich übers Jahr.
- Abwasser wird nach Wassermenge mal Anteil (z. B. 95 %), als fester Jahresbetrag oder gar nicht
  berechnet, wenn es im Wasserpreis steckt.
- Saldierung: Ein Einspeisevertrag kann eingespeiste kWh statt mit fester Vergütung zum
  Arbeitspreis des gültigen Stromvertrags gutschreiben. Überschüsse über den Verbrauch hinaus
  bewertet Meterbook nicht gesondert.
- Nicht abgebildet: dynamische (stündliche) Preise und Abgaben außerhalb von Arbeits- und
  Grundpreis (z. B. eine Stromsteuer auf den Gesamtbetrag); diese in die Preise einrechnen.
- Unterzähler haben entweder eigene Verträge (z. B. einen eigenen Wärmepumpentarif) oder nutzen den
  Arbeitspreis der Verträge des Hauptzählers ohne Grundpreis. Im zweiten Fall stecken ihre Kosten
  schon in den Kosten des Hauptzählers.
- Virtuelle Zähler rechnen mit einer Formel über andere Zähler. Summen und Differenzen bekommen eine
  Tagesreihe mit Prognose und Kosten; Verhältnisse werden auf den Summen je Zeitraum berechnet.
- Gartenwasserzähler werden von der Abwassermenge des Hauptzählers abgezogen.
- Abschläge: erste Fälligkeit zum Vertragsbeginn (oder an einem angegebenen Tag), dann alle n Monate
  am Fälligkeitstag. Ein Vertrag ohne Laufzeit zahlt ebenso am Fälligkeitstag und wird in
  Kalenderjahren abgerechnet. Saldo = Abschläge − hochgerechnete Kosten (positiv = Rückerstattung).
- Vor dem ersten Zählerstand: Meist lief ein Vertrag schon, bevor der erste Stand in Meterbook
  steht. Die Tage seines Abrechnungszeitraums davor werden geschätzt, damit Abschläge und Kosten
  dieselbe Zeit abdecken. Der Jahreswert kommt aus dem Jahresverbrauch laut Versorger
  (Zählereinstellungen, Einrichtung oder Vertragsformular), sonst aus dem Abschlag (so viel, wie der
  Versorger angenommen hat), sonst aus den Haushaltsangaben; ab 30 gemessenen Tagen wird er daran
  angeglichen. Temperaturabhängige Zähler folgen dem Wetter, ohne Standort einem typischen Jahr.
  Ein Stand von der letzten Abrechnung (Einrichtung, oder Stand zum Vertragsbeginn im
  Vertragsformular) ersetzt die Schätzung durch Messwerte. Im Vertragszeitraum zählen die darin fälligen
  Abschläge wie in der Abrechnung; in Woche, Monat und Jahr zählt jeder Abschlag nur anteilig mit
  den Tagen, für die er gilt (bis zum nächsten), also für dieselben Tage wie die Kosten. Der
  empfohlene Abschlag deckt die hochgerechneten Kosten, auf die genauen Tage gerechnet; für Woche
  und Monat gibt es keine Empfehlung, weil ein einzelner Monat nichts über das Jahr sagt.

### Prognose

- **Haushaltsmodell (Hauptprognose):** Der Haushalt wird als Verbraucher beschrieben (Grundlast,
  Heizung, Warmwasser samt Elektroboiler oder Durchlauferhitzer, Kühlen mit der Wärmepumpe, Pool,
  E-Autos, Klimaanlage, PV mit Speicher, weitere Verbraucher), jeder mit Gültigkeitszeitraum. Jeder
  Verbraucher rechnet seinen Tagesverbrauch aus Wetter (Temperatur, Sonneneinstrahlung) und
  Kalender. Das Modell wird je Zähler auf den Zeiträumen zwischen den Ablesungen kalibriert
  (Ridge-Regression mit deinen Angaben als Startwert; PV-Eigenverbrauch nichtlinear angepasst). Die
  Prognose läuft über das Wetter aller vergangenen Jahre (Szenarien): Der Mittelwert ist die
  Prognose, die Streuung ergibt die Spanne. Siehe
  [docs/forecast-model.de.md](docs/forecast-model.de.md).
- **Ersatzverfahren** ohne Angaben zum Haushalt, in dieser Reihenfolge:
  1. **Wettermodell** für temperaturabhängige Zähler (Wärmepumpe, Gasheizung, Hauptstromzähler,
     wenn die Wärmepumpe darüber läuft): Tagesverbrauch = Grundlast + Faktor × Heizgradtage, aus
     dem eigenen Verlauf geschätzt (Heizgrenze 12–18 °C nach bester Anpassung, mindestens 60 Tage,
     R² ≥ 0,3).
  2. **Profil** aus bis zu drei Vorjahren, jedes skaliert mit dem Verhältnis der letzten 30 Tage zu
     denselben Tagen jenes Jahres (Spanne = niedrigstes/höchstes Jahr); ohne volles Jahr der
     Durchschnitt der letzten 14 Tage ± 20 %.
  3. **Schätzung aus den Haushaltsangaben** (Personen, Fläche, Heizung, Warmwasser, E-Auto, Pool),
     solange es kaum Verlauf gibt.
- **Wetterdaten:** in Deutschland DWD-Messwerte und die Vorhersage für etwa 10 Tage über
  [Bright Sky](https://brightsky.dev), sonst [Open-Meteo](https://open-meteo.com) (Reanalyse bis
  1940 zurück und Vorhersage); der Dienst lässt sich auch je Objekt wählen. Gesendet wird nur der
  auf etwa 1 km gerundete Ort des Objekts. Nach der Vorhersage gelten die vergangenen Jahre (oder
  das langjährige Tagesmittel).
- **Wetterbereinigter Vergleich:** Verbrauch − Faktor × (Heizgradtage − normale Heizgradtage).

## Entwicklung

Backend (Python 3.11+, [uv](https://docs.astral.sh/uv/)):

```sh
cd backend
uv sync
uv run pytest
METERBOOK_DATA_DIR=../data uv run uvicorn --factory meterbook.main:create_app --reload --port 8000
```

Frontend (Node 22, [pnpm](https://pnpm.io/)): siehe [frontend/README.md](frontend/README.md)
(Englisch). Im Betrieb liefert das Backend das gebaute Frontend aus `frontend/dist` aus
(`METERBOOK_STATIC_DIR`).

Die Daten (SQLite-Datenbank, archivierte Importdateien) liegen in `METERBOOK_DATA_DIR` (Standard
`./data`). `METERBOOK_SCHEDULER=0` schaltet die Hintergrundaufgaben ab (täglicher Abruf,
Wetterdaten). Die API ist bei laufendem Backend unter `/docs` beschrieben (OpenAPI).

Beiträge sind willkommen, siehe [CONTRIBUTING.md](CONTRIBUTING.md).

## Lizenz

Copyright (C) 2026 PottiMc. Lizenziert unter der GNU Affero General Public License v3.0 oder
neuer – siehe [LICENSE](LICENSE).

Meterbook ist ein unabhängiges Projekt und steht in keiner Verbindung zu EHW+.
