**English** | [Deutsch](release-channels.de.md)

# Release channels: stable and beta

Meterbook has two channels for the Home Assistant app (formerly add-on). Both come from the same
repository.

| | Stable | Beta |
|---|---|---|
| Branch | `main` | `beta` |
| Repository URL in Home Assistant | `https://github.com/PottiMc/meterbook` | `https://github.com/PottiMc/meterbook#beta` |
| App | Meterbook | Meterbook Beta (marked experimental) |
| Versions | `X.Y.Z`, e.g. `0.8.3` | `X.Y.Z-beta.N`, e.g. `0.8.4-beta.1`; after a release the release itself |
| Sensors, statistics, notifications | `meterbook_…` | `meterbook_beta_…` |

## For beta testers

[![Add the Meterbook beta repository to your Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FPottiMc%2Fmeterbook%23beta)

1. Click the button above, or in Home Assistant open *Settings → Apps → Install app → ⋮ →
   Repositories* and add `https://github.com/PottiMc/meterbook#beta`.
2. Install "Meterbook Beta". It runs next to the stable app and has its own data.
3. To test with your real data: in Meterbook choose *More → Backups → Download JSON*. In
   Meterbook Beta, the first page of the setup assistant offers *Take over from a backup*: pick
   the file, and meters, readings, contracts and household are all there. (Later, the same works
   under *More → Backups* by uploading the file and restoring it.)
4. Beta versions appear as updates like those of any other app, with their changelog. When a beta
   is released, Meterbook Beta gets the release version too, so both apps are on the same state.

Things to know:

- Meterbook Beta writes its own sensors and statistics (`sensor.meterbook_beta_…`,
  `meterbook_beta:meter_…`); those of Meterbook stay untouched.
- Both apps pull readings from Home Assistant and send reading reminders on their own. Turn off
  the reminders in one of them if you get each one twice.
- A beta can contain errors. Its database is separate, so the stable app is never affected.

## For the maintainer

The beta branch differs from `main` only in the app's identity: `repository.yaml` (name),
`homeassistant/meterbook/config.yaml` (name, description, panel title, version, `stage` and
`environment: METERBOOK_INSTANCE: beta`) and the version in `backend/src/meterbook/__init__.py`.
Both apps use the same images (`ghcr.io/pottimc/meterbook-<arch>:<version>`).

**Beta release** (on `beta`):

1. Set the version `X.Y.Z-beta.N` in `config.yaml` and `meterbook/__init__.py`.
2. Add a section for it to `homeassistant/meterbook/CHANGELOG.md`.
3. Commit, tag and push **the tag first**: `git tag vX.Y.Z-beta.N && git push origin
   vX.Y.Z-beta.N`. The workflow builds the images; a pre-release never becomes the `:latest` Docker
   image. Push `beta` only once the images are published: Home Assistant offers the update as soon
   as the branch carries the new version, and installing it fails until the image exists.

**Stable release** (from a tested beta):

1. On `main`: `git merge beta`, then restore the stable identity: `git checkout main --
   repository.yaml homeassistant/meterbook/config.yaml`, set the version `X.Y.Z` there and in
   `meterbook/__init__.py`, and add the changelog section for `X.Y.Z`. Check `git diff beta --
   homeassistant/meterbook/config.yaml`: apart from the identity lines it must be empty, otherwise
   a key added on beta (e.g. `homeassistant:`) was lost and has to be carried over.
2. Tag `vX.Y.Z` and push the tag; push `main` once the images are published. The CI job
   `metadata` refuses a tag whose versions, changelog or channel identity do not match.
3. Back on `beta`: `git merge main`, keep the beta identity (`git checkout beta --
   repository.yaml homeassistant/meterbook/config.yaml` before committing the merge) and set the
   version `X.Y.Z` in `config.yaml` (it is already in `__init__.py`). Push `beta`: Meterbook Beta
   then offers the release as an update too, with the same image; no tag of its own is needed.
   The next beta is `X.Y.(Z+1)-beta.1` or `X.(Y+1).0-beta.1`.
