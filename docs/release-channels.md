**English** | [Deutsch](release-channels.de.md)

# Release channels: stable and beta

Meterbook has two channels for the Home Assistant add-on. Both come from the same repository.

| | Stable | Beta |
|---|---|---|
| Branch | `main` | `beta` |
| Repository URL in Home Assistant | `https://github.com/PottiMc/meterbook` | `https://github.com/PottiMc/meterbook#beta` |
| Add-on | Meterbook | Meterbook Beta (marked experimental) |
| Versions | `0.7.0` | `0.7.0-beta.1`, `0.7.0-beta.2` … |
| Sensors, statistics, notifications | `meterbook_…` | `meterbook_beta_…` |

## For beta testers

1. In Home Assistant open *Settings → Add-ons → Add-on Store → ⋮ → Repositories* and add
   `https://github.com/PottiMc/meterbook#beta`.
2. Install "Meterbook Beta". It runs next to the stable add-on and has its own data.
3. To test with your real data: in the stable add-on choose *More → Backups → Download JSON*. In
   the beta add-on, the first page of the setup assistant offers *Take over from a backup*: pick
   the file, and meters, readings, contracts and household are all there. (Later, the same works
   under *More → Backups* by uploading the file and restoring it.)
4. Beta versions appear as updates like any other add-on, with their changelog.

Things to know:

- The beta add-on writes its own sensors and statistics (`sensor.meterbook_beta_…`,
  `meterbook_beta:meter_…`); those of the stable add-on stay untouched.
- Both add-ons pull readings from Home Assistant and send reading reminders on their own. Turn off
  the reminders in one of them if you get each one twice.
- A beta can contain errors. Its database is separate, so the stable add-on is never affected.

## For the maintainer

The beta branch differs from `main` only in the add-on's identity: `repository.yaml` (name),
`homeassistant/meterbook/config.yaml` (name, description, panel title, version, `stage` and
`environment: METERBOOK_INSTANCE: beta`) and the version in `backend/src/meterbook/__init__.py`.

**Beta release** (on `beta`):

1. Set the version `X.Y.Z-beta.N` in `config.yaml` and `meterbook/__init__.py`.
2. Add a section for it to `homeassistant/meterbook/CHANGELOG.md`.
3. Push `beta`, then tag: `git tag vX.Y.Z-beta.N && git push origin vX.Y.Z-beta.N`. The workflow
   builds the add-on images; a pre-release never becomes the `:latest` Docker image.

**Stable release** (from a tested beta):

1. On `main`: `git merge beta`, then restore the stable identity: `git checkout main --
   repository.yaml homeassistant/meterbook/config.yaml`, set the version `X.Y.Z` there and in
   `meterbook/__init__.py`, and add the changelog section for `X.Y.Z`.
2. Push `main`, tag `vX.Y.Z`.
3. Back on `beta`: `git merge main` and keep the beta identity
   (`git checkout beta -- repository.yaml homeassistant/meterbook/config.yaml` before committing
   the merge), so the next beta starts from the release.
