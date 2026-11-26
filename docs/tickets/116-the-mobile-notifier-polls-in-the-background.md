# 116 - The Mobile Notifier polls in the background

**Type:** feature · **Depends on:** 115 · **Issue:** [#292](https://github.com/HaithamEldesouky/AssetManager/issues/292)

Part of the Mobile Notifier (ADR-0023). Tickets 106-117.

115 is a dependency only to keep the app tickets in one line on
`docs/reference/apps.md`; the code is independent of history.

## Scope

- A foreground service with its persistent notification ("Asset Notifier is
  checking for Transactions"), started after sign-in, stopped at logout or on a
  401.
- Polls `GET /mobile/v1/pending` every 60 s; the interval is a setting on the
  phone, 30 to 300 s. The same cycle fetches `cert/next` (113).
- A new Pending Transaction - one not seen before by this install - raises a
  local notification; tapping it opens the Pending screen. No Firebase, no push
  service (ADR-0023).
- Asks for the notification permission (Android 13+) and for exemption from
  battery optimisation, each with one sentence of why; works, less reliably, if
  refused.
- Restarts after the phone reboots if a session is held.
- An unreachable server is silent: no notification, no error, try again next
  cycle.

## Coverage

Kotlin unit tests: the seen-set raises once per Transaction; the interval
clamps to 30-300.

## Cascade

- `docs/reference/apps.md` Mobile Notifier section: background polling and the
  two permissions.

## Verification

- On a real phone on the office network: sign in, lock the phone, have the
  Storekeeper log a movement; a notification arrives within one interval.
  Leave Wi-Fi; no errors appear. Reboot; polling resumes.

## Done when

A signed-in phone tells the Engineer about a new Pending Transaction without
the app being open.
