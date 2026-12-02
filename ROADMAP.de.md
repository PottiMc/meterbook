[English](ROADMAP.md) | **Deutsch**

# Roadmap

Meterbook entsteht in Etappen. Diese Liste zeigt, was umgesetzt und was geplant ist; die Reihenfolge
der offenen Punkte kann sich noch ändern. Ideen und Wünsche gern als Issue.

## Umgesetzt

- **Etappe 1 – Grundgerüst und Import:** Datenmodell, EHW+-Import mit Vorschau, Zähler, Ablesungen
  und Verträge, Rechenkern mit Tageswerten, Erkennung von Zählerwechsel und Neustart.
- **Etappe 2 – Auswertungen:** Statistik für alle Zeiträume, Prognose mit Spanne, Abschläge (Saldo,
  empfohlener Abschlag), Heatmap, Tarife für Unterzähler, virtuelle Zähler, Zweitarifzähler,
  Gartenwasserzähler, Preisänderungen innerhalb eines Vertrags, mehrere Bonusarten,
  Ausnahmezeiträume.
- **Etappe 3 – Home Assistant:** täglicher Abruf mit Plausibilitätsprüfung, Prüfliste und Nachholen,
  Sensoren zurück an Home Assistant, Add-on mit Ingress und eigenständiges Docker-Image, eine
  Home-Assistant-Instanz je Objekt, CSV-Import mit Vorlage, neue Oberfläche.
- **Etappe 4 – Wetter und Haushaltsmodell:** DWD-Wetter über Bright Sky mit Vorhersage, optional
  eigener Außenfühler, Heizgradtag-Modell, wetterbereinigter Vergleich, an den Ablesungen
  kalibriertes Verbraucher-Modell, Wetter-Szenarien, Aufteilung nach Verbrauchern, gemessene
  Verbraucher aus der Home-Assistant-Statistik, Einrichtungsassistent, mehrsprachige Oberfläche.
- **Etappe 5 – Feinschliff (erster Teil):** Ableseerinnerungen für manuelle Zähler (Intervall und
  feste Stichtage je Zähler, Kalenderdatei, Benachrichtigung über Home Assistant), komplette
  Sicherung als JSON (Export und Wiederherstellung), Langzeitstatistik für das Energie-Dashboard von
  Home Assistant, Add-on-Repository mit fertigen Images (amd64, aarch64), automatische
  Datensicherung mit Integritätsprüfung, Web-App (PWA), OpenAPI-Beschreibung.

## Geplant

### Etappe 5 – Feinschliff

- Export: Ablesungen und Tageswerte als CSV/Excel, PDF-Bericht.
- Foto der Ablesung (später mit Texterkennung).
- API-Tokens für den Zugriff aus anderen Werkzeugen.
- Fixkosten ohne Zähler (Müllabfuhr, Grundsteuer).
- Direktlink oder NFC-Tag je Zähler zum schnellen Ablesen.
- Belegablage und Logbuch je Zähler.

### Tarife und Kosten

- Gestaffelte Arbeitspreise und getrennte Preisbestandteile (z. B. Netzentgelt).
- PV-Eigenstrom deckt einen Teil der Wärmepumpe: wahlweise Kosten anteilig nach Netzbezug statt
  zum vollen Tarif.

### Auswertungen

- PV-Bilanz: Eigenverbrauch, Autarkie, Ersparnis, Ertrag je kWp, Amortisation.
- Gemessene Jahresarbeitszahl der Wärmepumpe.
- Tankzähler (Öl, Pellets, Flüssiggas, Holz) mit Nachfüllungen und Reichweite.
- Auswertung für E-Auto und Wallbox.

### Später

- Mehrfamilienhaus mit gemeinsamen Zählern.
- Dynamische (stündliche) Tarife.
