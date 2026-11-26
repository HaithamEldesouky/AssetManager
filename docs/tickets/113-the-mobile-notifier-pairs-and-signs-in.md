# 113 - The Mobile Notifier pairs and signs in

**Type:** feature · **Depends on:** 109, 110, 112 · **Issue:** [#289](https://github.com/HaithamEldesouky/AssetManager/issues/289)

Part of the Mobile Notifier. Read ADR-0023 and ADR-0024 first. Tickets 106-117.

## Finding

After 112 the app builds but talks to nothing. Before it can show a Transaction
it has to trust the Asset Server's self-signed certificate and hold a Mobile
Session.

## Scope

- **Sign-in screen:** server address (default `https://asset-server:8081`,
  editable, remembered after the first success; `http://` refused with a plain
  message), Engineer name, Own Password.
- **Pairing, first contact:** fetch `GET /mobile/v1/cert` without verification
  **only** for this one request, show its SHA-256 fingerprint, and ask the
  Engineer to compare it with the one the Server GUI or their desktop Notifier
  shows (ADR-0010). Only on their yes is it pinned. Every later request uses a
  `TrustManager` built from the pinned bundle only - never a trust-all manager,
  never hostname verification turned off (rule 1).
- **Rotation:** after every successful poll-cycle request, fetch
  `GET /mobile/v1/cert/next`; a certificate not already in the bundle is
  appended (ADR-0020's bundle). A connection that fails verification offers
  "Re-pair" on the sign-in screen.
- **Session:** `POST /mobile/v1/login`; store the token in the app's private
  storage. A Temporary Own Password leads to a change-password screen calling
  `POST /mobile/v1/password` before anything else. Logout calls
  `POST /mobile/v1/logout` and forgets the token. A 401 anywhere returns to
  sign-in.
- **Errors** the phone shows in words: no Own Password, locked out (and for how
  long), wrong password, server unreachable.
- JSON parsing ignores unknown fields; a missing optional field is not a crash
  (ADR-0023).

## Coverage

Kotlin unit tests for: refusing `http://`, the bundle append being idempotent,
parsing a login response with an extra unknown field. Run them from
`build-apk.ps1` or note the Gradle task in the ticket's PR body.

## Cascade

- `docs/reference/apps.md`: a new "Mobile Notifier" section - sign-in and
  pairing.

## Verification

- Against a running HTTPS server on the office network: pair, compare the
  fingerprint with the Server GUI's, sign in, log out, sign in with a Temporary
  password and change it. Stage a certificate (ADR-0020) and see the phone
  append it.

## Done when

An Engineer can pair a phone and sign in to a Mobile Session, and the phone
trusts only the certificates it was shown or handed through `cert/next`.
