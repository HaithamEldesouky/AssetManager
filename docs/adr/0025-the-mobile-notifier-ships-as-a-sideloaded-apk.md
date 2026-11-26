---
status: accepted
---

# The Mobile Notifier ships as a sideloaded APK

Rule 12 says we ship one executable and it is the installer. The Mobile Notifier
is a second artefact by necessity: an Android app is not something the Windows
installer can carry or start. It is built by a `build-apk.ps1` script under `tools` into
`dist/AssetNotifier-mobile-<version>.apk`, signed, and handed to Engineers by
the Admin; it is not on the Play Store and not in `AssetManager_Setup.exe`. Its
version is its own `versionName` and is not one of the four `APP_VERSION`
sources, because it does not move with the server (ADR-0023).

The signing keystore never enters the repository. It is kept in the team's
password manager with a copy on an offline USB drive. Android refuses to update
an installed app with an APK signed by a different key, so losing the keystore
means every phone must uninstall and install again.

There is no update channel today, on purpose: the frozen contract of ADR-0023 is
what lets a phone go without one. **An in-app update feature for Android is
planned for later, if it proves needed** - for instance if the contract ever has
to move to `/mobile/v2` faster than Engineers reinstall. It would be a new
decision recorded beside this one, not a change to the contract.

## Considered options

- **Company MDM.** Not chosen for now; the Admin pushes the APK directly.
- **Google Play, private track.** Rejected: it takes the build outside the
  internal network for a team of four Engineers.
