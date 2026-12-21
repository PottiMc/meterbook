[English](release-channels.md) | **Deutsch**

# Kanäle: stabil und Beta

Die Home-Assistant-App (früher Add-on) von Meterbook gibt es in zwei Kanälen. Beide kommen aus
demselben Repository.

| | Stabil | Beta |
|---|---|---|
| Branch | `main` | `beta` |
| Repository-Adresse in Home Assistant | `https://github.com/PottiMc/meterbook` | `https://github.com/PottiMc/meterbook#beta` |
| App | Meterbook | Meterbook Beta (als experimentell markiert) |
| Versionen | `X.Y.Z`, z. B. `0.8.3` | `X.Y.Z-beta.N`, z. B. `0.8.4-beta.1`; nach einem Release das Release selbst |
| Sensoren, Statistiken, Benachrichtigungen | `meterbook_…` | `meterbook_beta_…` |

## Für Beta-Tester

[![Meterbook-Beta-Repository zu Home Assistant hinzufügen](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FPottiMc%2Fmeterbook%23beta)

1. Oben auf den Knopf klicken oder in Home Assistant *Einstellungen → Apps → App installieren → ⋮ →
   Repositories* öffnen und `https://github.com/PottiMc/meterbook#beta` hinzufügen.
2. „Meterbook Beta“ installieren. Es läuft neben der stabilen App und hat eigene Daten.
3. Zum Testen mit den echten Daten: in Meterbook unter *Mehr → Datensicherung* „JSON
   herunterladen“. In Meterbook Beta bietet die erste Seite des Einrichtungsassistenten „Aus
   Sicherung übernehmen“: Datei wählen, und Zähler, Ablesungen, Verträge und Haushalt sind da.
   (Später geht das unter *Mehr → Datensicherung*: Datei hochladen und zurückspielen.)
4. Beta-Versionen erscheinen wie bei jeder App als Update, mit Änderungsprotokoll. Wird eine Beta
   freigegeben, bekommt auch Meterbook Beta die Release-Version; beide Apps sind dann auf demselben
   Stand.

Gut zu wissen:

- Meterbook Beta schreibt eigene Sensoren und Statistiken (`sensor.meterbook_beta_…`,
  `meterbook_beta:meter_…`); die von Meterbook bleiben unberührt.
- Beide Apps rufen Zählerstände aus Home Assistant ab und schicken Ableseerinnerungen jeweils
  selbst. Wer jede Erinnerung doppelt bekommt, schaltet sie in einer der beiden ab.
- Eine Beta kann Fehler enthalten. Ihre Datenbank ist getrennt, die stabile App bleibt davon
  unberührt.

## Für den Betreuer

Der Branch `beta` unterscheidet sich von `main` nur in der Identität der App:
`repository.yaml` (Name), `homeassistant/meterbook/config.yaml` (Name, Beschreibung, Panel-Titel,
Version, `stage` und `environment: METERBOOK_INSTANCE: beta`) und die Version in
`backend/src/meterbook/__init__.py`. Beide Apps nutzen dieselben Images
(`ghcr.io/pottimc/meterbook-<arch>:<version>`).

**Beta-Release** (auf `beta`):

1. Version `X.Y.Z-beta.N` in `config.yaml` und `meterbook/__init__.py` setzen.
2. Einen Abschnitt dafür in `homeassistant/meterbook/CHANGELOG.md` anlegen.
3. Committen, taggen und **zuerst den Tag** pushen: `git tag vX.Y.Z-beta.N && git push origin
   vX.Y.Z-beta.N`. Der Workflow baut die Images; eine Vorabversion wird nie zum Docker-Image
   `:latest`. `beta` erst pushen, wenn die Images veröffentlicht sind: Home Assistant bietet das
   Update an, sobald der Branch die neue Version trägt, und die Installation scheitert, solange
   das Image fehlt.

**Stabiles Release** (aus einer getesteten Beta):

1. Auf `main`: `git merge beta`, dann die stabile Identität zurückholen: `git checkout main --
   repository.yaml homeassistant/meterbook/config.yaml`, dort und in `meterbook/__init__.py` die
   Version `X.Y.Z` setzen und den Changelog-Abschnitt für `X.Y.Z` anlegen. Dann
   `git diff beta -- homeassistant/meterbook/config.yaml` prüfen: Bis auf die Identitätszeilen muss
   es leer sein, sonst ist ein auf `beta` ergänzter Schlüssel (z. B. `homeassistant:`) verloren
   gegangen und muss übernommen werden.
2. `vX.Y.Z` taggen und den Tag pushen; `main` erst pushen, wenn die Images veröffentlicht sind.
   Der CI-Job `metadata` lehnt einen Tag ab, dessen Versionen, Changelog oder Kanal-Identität nicht
   zusammenpassen.
3. Zurück auf `beta`: `git merge main`, die Beta-Identität behalten (`git checkout beta --
   repository.yaml homeassistant/meterbook/config.yaml` vor dem Commit des Merges) und in
   `config.yaml` die Version `X.Y.Z` setzen (in `__init__.py` steht sie schon). `beta` pushen:
   Meterbook Beta bietet das Release dann ebenfalls als Update an, mit demselben Image; ein
   eigener Tag ist nicht nötig. Die nächste Beta ist `X.Y.(Z+1)-beta.1` oder `X.(Y+1).0-beta.1`.
