# 112 - The Mobile Notifier project builds a signed APK

**Type:** feature (tooling) · **Depends on:** none · **Issue:** [#288](https://github.com/HaithamEldesouky/AssetManager/issues/288)

Part of the Mobile Notifier. Read ADR-0025 first. Tickets 106-117.

## Finding

There is no Android code in the repo and no way to build any. Every later
Android ticket (113-116) needs a project that builds and a script that signs it.

## Scope

- A Kotlin Android project under `android/`, Gradle wrapper committed,
  `minSdk 26`, one empty launcher activity showing the app name and its
  `versionName` (`1.0.0`). Package id `com.sd.assetnotifier` unless the repo
  already names one.
- Dependencies: AndroidX core/appcompat only. No networking, JSON or UI
  libraries - `HttpsURLConnection` and `org.json` are what 113 will use. No
  Firebase, no Google Play services, no analytics.
- `build-apk.ps1` under `tools`: checks JDK 17 and the Android SDK are present
  and names what is missing; builds the release variant; signs with a keystore
  whose path and passwords come from environment variables (never a file in the
  repo, never a command-line argument that lands in history); writes
  `dist\AssetNotifier-mobile-<versionName>.apk` and prints its SHA-256. Pure
  ASCII, CRLF, Windows PowerShell 5.1 compatible, as the other `tools/*.ps1`.
- `.gitignore`: Android build outputs, `local.properties`, any `*.jks` /
  `*.keystore`.
- `tools/gate.py` `MAP`: a row for `^android/` so an Android-only change does not
  run every Python gate. Read how `MAP` treats an unrecognised path first.
- The `versionName` is the Mobile Notifier's own and is **not** one of the four
  `APP_VERSION` sources (ADR-0025). Make sure `package.ps1`'s agreement check
  and `tools/cascade-audit.py` do not pick it up.

## Coverage

`build-apk.ps1` run on this machine produces a signed APK, and
`apksigner verify` (from the SDK) accepts it. If the build machine lacks the
SDK, say so plainly rather than marking the ticket done.

## Cascade

- `tools/*.ps1` behaviour: a `build-apk.ps1` section in
  `docs/reference/tooling.md` and a short "Mobile Notifier APK" section in
  `docs/runbooks/release.md` (build, verify, hand out; keystore in the password
  manager plus an offline USB copy).
- `CLAUDE.md` files table: a row for `android/`; and
  `docs/reference/architecture.md`.

## Verification

- Run `build-apk.ps1` with a throwaway keystore; install the APK on an Android
  device or emulator; it opens and shows `1.0.0`.
- `py -3.12 tools/gate.py` passes.

## Done when

One command turns `android/` into a signed APK in `dist\`, and no secret is in
the repo.
