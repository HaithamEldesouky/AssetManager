# 114 - The Mobile Notifier Confirms and Rejects

**Type:** feature · **Depends on:** 113 · **Issue:** [#290](https://github.com/HaithamEldesouky/AssetManager/issues/290)

Part of the Mobile Notifier (ADR-0023). Tickets 106-117.

## Scope

- Pending screen after sign-in: the Engineer's Pending Transactions from
  `GET /mobile/v1/pending`, each row Asset Number and Serial Number first
  (rules 3-4), then type, Direction, time, Storekeeper, notes. No "Asset Name"
  anywhere.
- Pull-to-refresh, and refresh on returning to the app.
- Confirm: one tap plus a confirmation. Reject: a reason is required before the
  button enables (CONTEXT.md **Rejected**). Calls `confirm/<id>` or
  `reject/<id>`.
- 409 `not_pending`: remove the row and say "already answered". 404: remove the
  row silently. Unreachable: say so and keep the row; there is no offline hold
  (online only).
- Glossary wording in the UI: Confirm and Reject, never Accept, Approve or
  Decline.

## Coverage

Kotlin unit tests: reject reason required; 409 removes the row; a Transaction
with an unknown extra field still renders.

## Cascade

- `docs/reference/apps.md` Mobile Notifier section: the Pending screen.

## Verification

- Against a running server: the Storekeeper logs a movement; it appears on the
  phone after a refresh; Confirm it; the desktop Notifier shows it as
  `Confirmed (mobile)` (107) and closes its popup (108).

## Done when

An Engineer can Confirm or Reject their own Pending Transactions from the phone.
