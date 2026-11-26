# 110 - The mobile routes answer and read a Transaction

**Type:** feature · **Depends on:** 106, 109 · **Issue:** [#286](https://github.com/HaithamEldesouky/AssetManager/issues/286)

Part of the Mobile Notifier. Read ADR-0023 (frozen contract) and ADR-0024
(session) first. Tickets 106-117.

## Finding

After 109 a phone can hold a Mobile Session but has nothing to do with it. The
desktop routes (`/pending`, `/confirm`, `/reject`, `/transactions`) are open and
free to change; the phone must not use them (ADR-0023).

## Scope

All under `/mobile/v1/`, all behind the Mobile Session door from 109 except the
two certificate routes:

- `GET pending` - the session Engineer's Pending Transactions.
- `POST confirm/<id>` and `POST reject/<id>` (body `{reason}`, required, same
  limits as the desktop's reject). 404 if the Transaction belongs to another
  Engineer - do not reveal that it exists. 409 `not_pending` as the desktop.
  Writes Origin `mobile` (106) and the System Log actor.
- `GET history` - the session Engineer's own Transactions, last 90 days, newest
  first, 50 per page, filter by state. Asset Number and Serial Number first in
  each row (rules 3-4). Ignore the "every Engineer's history" Permission here.
- `GET cert` and `GET cert/next` - open, serving the same files as `GET /cert`
  and `GET /cert/next`, so the phone's pairing and rotation are inside the
  contract.
- Every response is built from an explicit field list, never by dumping a row:
  a column added to `transactions` later must not appear on the mobile wire by
  accident.
- Each authenticated request records the session's last-used time and the
  certificate fingerprint the server is serving (for 111).
- Reuse `_create_transaction`'s siblings: confirm and reject go through the same
  functions the desktop routes call, with the Origin passed in.
- Extend 109's contract check to every route here.

## Not in this ticket

- Closing the desktop routes (117).

## Coverage

Server suite: own Pending only; confirm/reject of another Engineer's row is 404;
Origin `mobile` written; paging and the 90-day bound; a new column on
`transactions` does not leak (add one in the check and assert it is absent);
contract check covers all six routes; expired or revoked token is 401.

## Cascade

- Endpoint shape and credential: `door(...)` lines and `docs/reference/api.md`.
- `_log_event` data change: `docs/system-log-events.md` rows if the documented
  data changes.

## Verification

- `ast.parse()` every edited Python file.
- Against a running HTTPS server with `curl`: sign in, list, confirm, reject,
  page history; then read the Transaction in a desktop Notifier with 107 and see
  the label.
- `py -3.12 tools/gate.py` passes.

## Done when

A phone holding a Mobile Session can do everything the Mobile Notifier needs
through six frozen routes, and nothing else.
