# Contributing to Meterbook

Thanks for your interest! Issues and pull requests are welcome.

## Issues

- **Bugs:** describe what you did, what you expected and what happened. Mention how Meterbook runs
  (Home Assistant add-on or Docker) and its version. Never attach real exports, databases, meter
  numbers or access tokens; reduce the problem to made-up data.
- **Ideas:** check the [roadmap](ROADMAP.md) first; a short use case helps more than a long
  feature list.

## Pull requests

- Keep a pull request focused on one topic. For larger changes, open an issue first.
- Code, comments, commit messages and documentation are in English.
- UI texts never go into components directly. Add them to the translation files in
  `frontend/src/i18n/locales/<lang>/<namespace>.json` and use `t("namespace.key")`. German (`de`) is
  the source language; every language must have the same keys (see
  [frontend/README.md](frontend/README.md#translations)). If you cannot translate a text, use the
  English text in the other languages and say so in the pull request.
- Add or update tests for changes to the calculation, import or Home Assistant code.
- Update the documentation (README, `docs/`) if behaviour changes.

## Checks

Run these before you open a pull request:

```sh
# backend
cd backend
uv run pytest

# frontend
cd frontend
pnpm typecheck
pnpm i18n:check
```

## License

By contributing you agree that your contribution is licensed under the
[GNU Affero General Public License v3.0](LICENSE), like the rest of the project.

---

## Kurzfassung auf Deutsch

Issues und Pull Requests sind willkommen, gern auch auf Deutsch.

- **Fehler melden:** Was wurde gemacht, was war erwartet, was ist passiert? Dazu Betriebsart
  (Home-Assistant-Add-on oder Docker) und Version. Bitte keine echten Exporte, Datenbanken,
  Zählernummern oder Tokens anhängen, sondern das Problem mit ausgedachten Daten nachstellen.
- **Code, Kommentare, Commit-Nachrichten und Dokumentation** sind auf Englisch.
- **Texte der Oberfläche** gehören in die Übersetzungsdateien unter
  `frontend/src/i18n/locales/<sprache>/`, nie direkt in die Komponenten. Deutsch ist die
  Ausgangssprache; alle Sprachen brauchen dieselben Schlüssel.
- **Vor dem Pull Request prüfen:** im Ordner `backend` `uv run pytest`, im Ordner `frontend`
  `pnpm typecheck` und `pnpm i18n:check`.
- Beiträge stehen wie das ganze Projekt unter der GNU Affero General Public License v3.0.
