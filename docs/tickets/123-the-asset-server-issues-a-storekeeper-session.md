# 123 - The Asset Server issues a Storekeeper Session

**Type:** feature (security) · **Depends on:** 118 (#294) · **Issue:** [#299](https://github.com/HaithamEldesouky/AssetManager/issues/299)

Part of closing the Storekeeper's routes. Read ADR-0027 first, and ADR-0026 for
the endpoint and table it extends. Tickets 123-127.

## Finding

`POST /transactions`, `GET /transactions`, `/export` and `/stats` accept any
request that reaches the port, and `GET /transactions` answers every row to
anyone, so the history Permission is enforced in the client alone. 118 gave the
desktop Notifier a token; the Storekeeper still has nothing to send.

## Scope

- **`POST /auth/session` takes a Storekeeper branch**: body
  `{"storekeeper": true, "password": <admin password>, "client_id": ...}`.
  Only the admin password opens it; an Own Password or a Capability Password is
  `401 bad_password`. Returns `{token}`. Opening one deletes any other
  `origin = 'storekeeper'` row first: one at a time. Never issued to a body with
  no password. Check that the route's `door(...)` line still states what it
  takes once the branch is in, and change it if not.
- **The row**: `mobile_sessions` with `origin = 'storekeeper'`, `client_id` set,
  and `member_id = 0`. The column is `NOT NULL` and SQLite cannot drop that
  without rebuilding the table; no `team_members.id` is 0. No migration is
  needed, since `origin` is free text. Never ended by disuse.
- **Audit every reader of `mobile_sessions`** that joins or filters on
  `member_id` or lists sessions (`server_mobile.py`, Manage Users, `end_sessions`,
  the idle sweep) so that a Storekeeper row is neither listed as an Engineer's
  session nor swept as an idle Mobile Session. A Storekeeper token opens only
  the Storekeeper's routes, as a token of each origin opens only its own.
- **`GET /health` carries `storekeeper_session: true`**, so the Storekeeper app
  (124) knows this server issues one and an older server's silence means "send
  nothing".
- **On `POST /transactions`, `/export` and `/stats`**: a request with a token is
  checked, and an unknown, ended or wrong-origin token is `401 session_required`.
  A request with no token is served as today; 126 adds the setting that refuses it.
- **`GET /transactions` answers by credential** (ADR-0027):
  - a Storekeeper Session: every row;
  - a Desktop Session: its own Engineer's rows, or every row when that
    Engineer's Access Profile grants the history Permission; a `member=` naming
    someone else without it is `403`;
  - the admin password or the `manage_records` Capability Password over HTTPS,
    read from a JSON body as `GET /admin/server_config` does through
    `_remote_authorise`: every row;
  - nothing: every row, as today. 126 refuses it once both switches are on.
- **Revoke**: a server function that ends the Storekeeper Session, for 126's
  Connected Clients button to call. No route in this ticket.
- System Log events: `storekeeper_session.opened` (always by the admin password,
  naming the Client) and `storekeeper_session.revoked`.

## Not in this ticket

- The Storekeeper app sending the token (124).
- The Notifier and Remote Admin sending a credential on their read (125).
- The setting, the console column and the Revoke button (126).

## Coverage

Server suite: issue with the admin password, refused with an Own Password and a
Capability Password; a second issue ends the first; a Storekeeper token on the
four routes, a revoked one, a Desktop token on `POST /transactions`; no token
still served; `GET /transactions` with each credential returns the rows above,
and `403` for another Engineer's `member=` without the Permission; an Engineer's
endings do not touch the Storekeeper row; Manage Users does not list it.

## Cascade

- Endpoint shape and credential: `door(...)` lines and `docs/reference/api.md`
  for `/auth/session`, the four routes and `GET /health`.
- The `mobile_sessions` block in `docs/reference/database.md`: the third origin
  and `member_id = 0`.
- The Door entry in `CONTEXT.md` names the Storekeeper Session.
- Each `_log_event`: `docs/system-log-events.md` and `EVENT_SENTENCES`.
- `CODING_STANDARDS.md` where it describes the session origins.

## Verification

- `ast.parse()` every edited Python file.
- Against a running HTTPS server with `curl`: issue a Storekeeper Session,
  submit with and without it, issue a second and see the first refused; read
  `GET /transactions` with a Desktop token, with and without the Permission.
- `py -3.12 tools/gate.py` passes.

## Done when

A Storekeeper can hold a Storekeeper Session and the four routes check it when
it is sent, `GET /transactions` answers by credential, and an older Storekeeper
or Notifier sending nothing works exactly as before.
