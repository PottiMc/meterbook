[English](release-channels.md) | **Deutsch**

# Kanäle: stabil und Beta

Das Home-Assistant-Add-on von Meterbook gibt es in zwei Kanälen. Beide kommen aus demselben
Repository.

| | Stabil | Beta |
|---|---|---|
| Branch | `main` | `beta` |
| Repository-Adresse in Home Assistant | `https://github.com/PottiMc/meterbook` | `https://github.com/PottiMc/meterbook#beta` |
| Add-on | Meterbook | Meterbook Beta (als experimentell markiert) |
| Versionen | `0.7.0` | `0.7.0-beta.1`, `0.7.0-beta.2` … |
| Sensoren, Statistiken, Benachrichtigungen | `meterbook_…` | `meterbook_beta_…` |

## Für Beta-Tester

1. In Home Assistant *Einstellungen → Add-ons → Add-on-Store → ⋮ → Repositories* öffnen und
   `https://github.com/PottiMc/meterbook#beta` hinzufügen.
2. „Meterbook Beta“ installieren. Es läuft neben dem stabilen Add-on und hat eigene Daten.
3. Zum Testen mit den echten Daten: im stabilen Add-on unter *Mehr → Datensicherung* „JSON
   herunterladen“. Im Beta-Add-on bietet die erste Seite des Einrichtungsassistenten „Aus Sicherung
   übernehmen“: Datei wählen, und Zähler, Ablesungen, Verträge und Haushalt sind da. (Später geht
   das unter *Mehr → Datensicherung*: Datei hochladen und zurückspielen.)
4. Beta-Versionen erscheinen wie bei jedem Add-on als Update, mit Changelog.

Gut zu wissen:

- Das Beta-Add-on schreibt eigene Sensoren und Statistiken (`sensor.meterbook_beta_…`,
  `meterbook_beta:meter_…`); die des stabilen Add-ons bleiben unberührt.
- Beide Add-ons rufen Zählerstände aus Home Assistant ab und schicken Ableseerinnerungen jeweils
  selbst. Wer jede Erinnerung doppelt bekommt, schaltet sie in einem der beiden ab.
- Eine Beta kann Fehler enthalten. Ihre Datenbank ist getrennt, das stabile Add-on bleibt davon
  unberührt.

## Für den Betreuer

Der Branch `beta` unterscheidet sich von `main` nur in der Identität des Add-ons:
`repository.yaml` (Name), `homeassistant/meterbook/config.yaml` (Name, Beschreibung, Panel-Titel,
Version, `stage` und `environment: METERBOOK_INSTANCE: beta`) und die Version in
`backend/src/meterbook/__init__.py`.

**Beta-Release** (auf `beta`):

1. Version `X.Y.Z-beta.N` in `config.yaml` und `meterbook/__init__.py` setzen.
2. Einen Abschnitt dafür in `homeassistant/meterbook/CHANGELOG.md` anlegen.
3. `beta` pushen, dann taggen: `git tag vX.Y.Z-beta.N && git push origin vX.Y.Z-beta.N`. Der
   Workflow baut die Add-on-Images; eine Vorabversion wird nie zum Docker-Image `:latest`.

**Stabiles Release** (aus einer getesteten Beta):

1. Auf `main`: `git merge beta`, dann die stabile Identität zurückholen: `git checkout main --
   repository.yaml homeassistant/meterbook/config.yaml`, dort und in `meterbook/__init__.py` die
   Version `X.Y.Z` setzen und den Changelog-Abschnitt für `X.Y.Z` anlegen.
2. `main` pushen, `vX.Y.Z` taggen.
3. Zurück auf `beta`: `git merge main` und die Beta-Identität behalten
   (`git checkout beta -- repository.yaml homeassistant/meterbook/config.yaml` vor dem Commit des
   Merges), damit die nächste Beta auf dem Release aufbaut.
