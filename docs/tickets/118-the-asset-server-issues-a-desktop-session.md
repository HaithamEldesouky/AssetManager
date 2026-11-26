# 118 - The Asset Server issues a Desktop Session

**Type:** feature (security) · **Depends on:** none · **Issue:** [#294](https://github.com/HaithamEldesouky/AssetManager/issues/294)

Part of closing the desktop transaction routes. Read ADR-0026 first, and
ADR-0024 for the session it reuses. Tickets 118-122.

## Finding

`POST /confirm/<id>`, `POST /reject/<id>` and `GET /pending/<member>` accept any
request that reaches the port. The Mobile Session (`server_mobile.py`) already
holds a hashed, revocable, Engineer-bound token; the desktop has nothing to send.

## Scope

- **Migration 019** adds `origin` (`mobile`/`desktop`, default `mobile`) and
  `client_id` (default `''`) to `mobile_sessions`, with the same idempotent
  `ALTER TABLE` in `init_db()`. Existing rows read as `mobile`.
- **`POST /auth/session`** - body `{name, password, client_id}`. The Engineer's Own
  Password or the admin password. Returns `{token, member, member_id}`. A
  Temporary Own Password is refused with `403 must_change_password`: the Notifier
  replaces it first (ADR-0009) and asks again with the new one. Shares the
  Mobile Session's per-Engineer failure count and lock-out; the admin password
  neither counts nor is locked. No expiry from disuse for `origin = desktop`.
- **`POST /auth/logout`** - ends the Desktop Session whose token is presented.
- **`POST /auth/change_password`** - when the caller presents a valid Desktop
  Session, the reply carries a fresh token for that Client; every other session
  of that Engineer ends as ADR-0024 has it.
- **A new Door, `DOOR_DESKTOP`**, declared on the three routes with
  `optional=True`. Relax `door()`'s refusal of `optional` on fixed doors for this
  Door alone, and update `tools/server-checks.py` to hold it.
- **On the three routes**: a request with a token is checked - unknown, ended or
  wrong-Engineer is `401 session_required`, and a Transaction of another Engineer
  is `404` as on `/mobile/v1` - and the actor is the token's Engineer. A request
  with no token is served as today. 120 adds the setting that refuses it.
- `end_sessions` keeps ending every session of an Engineer, both origins.
- System Log events: `desktop.login` (naming whether the admin password opened
  it), `desktop.login_failed`, `desktop.logout`. `mobile.revoked`'s wording
  covers both origins or a `desktop.revoked` sits beside it - pick one and say
  which.

## Not in this ticket

- The setting that refuses the open form, and every console change (120).
- The Notifier sending the token (119).

## Coverage

Server suite: issue with Own Password, admin password, Temporary refused;
lock-out shared with the phone; confirm/reject/pending with a good token, a
revoked token, another Engineer's Transaction; no token still served; password
change hands back a new token and ends the others; Rename keeps the session.

## Cascade

- DB column: the migration, `init_db()`, the schema block in
  `docs/reference/database.md`.
- Endpoint shape and credential: `door(...)` lines and `docs/reference/api.md`,
  including the `/confirm`, `/reject`, `/pending` rows that today say "No auth".
- The Door entry in `CONTEXT.md` names the Desktop Session.
- Each `_log_event`: `docs/system-log-events.md` and `EVENT_SENTENCES`.

## Verification

- `ast.parse()` every edited Python file.
- Against a running HTTPS server with `curl`: issue, confirm with and without the
  token, log out, confirm again with the ended token.
- `py -3.12 tools/gate.py` passes.

## Done when

A desktop Notifier can hold a Desktop Session and the three routes check it when
it is sent, while an older Notifier sending nothing works exactly as before.
