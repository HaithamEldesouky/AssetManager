# 109 - An Engineer signs in to a Mobile Session

**Type:** feature · **Depends on:** 106 · **Issue:** [#285](https://github.com/HaithamEldesouky/AssetManager/issues/285)

Part of the Mobile Notifier. The decision is ADR-0024; read it first. Tickets
106-117.

## Finding

Every transaction route the desktop Notifier uses is open (ADR-0002); the
desktop checks the Own Password once through `POST /auth/verify` and then sends
nothing. The Mobile Notifier needs a credential checked on every request, which
the server does not have. `door()` in `server.py` knows four credential kinds:
none, admin password, Own Password, Capability Password.

## Design (from ADR-0024 - do not re-decide)

- New table `mobile_sessions`: id, token hash (never the token), Engineer id,
  phone model, created, last used, last certificate fingerprint, revoked flag or
  deletion - pick what the existing tables do.
- Token: random, at least 32 bytes, returned once at sign-in. Lifetime **one day
  from last use**; each authenticated request slides it.
- Bound to the Engineer **id**, so a Rename does not end it (ADR-0016).
- Sign-in: Engineer name + Own Password, HTTPS only (refuse plain HTTP the way
  Capability Password routes do, 403 `insecure`).
  - No Own Password: refused, with a code the phone can show ("ask the Admin to
    set an Own Password").
  - Temporary Own Password: a session is issued that may only call the change
    password route until the password is replaced (ADR-0009).
- Lock-out: five failed sign-ins for one Engineer within 15 minutes refuse that
  Engineer for 15 minutes. Per Engineer, not per address (NAT, ADR-0005).
  In-memory state is acceptable; a restart clearing it is fine.
- Ends on: logout; the Engineer's Own Password changing; the Admin setting a
  Temporary Own Password; the Engineer being removed; Admin revocation (the
  server function here, the window in 111).
- A new door kind for the token, declared at each route like the others, and
  held by the server checks the way the existing kinds are.

## Scope

- New module `server_mobile.py` holding the session logic, bound into
  `server.py` with the `bind()` pattern the other `server_*.py` modules use.
  Routes stay in `server.py` and call in, as #226 did.
- Migration `018_mobile_sessions.py` (106 takes 017 - this is why 106 is a
  dependency), plus `init_db()`'s idempotent create.
- Routes, all under `/mobile/v1/`: `POST login`, `POST logout`,
  `POST password` (change own password; the only route a Temporary session may
  call). Response shapes are part of the frozen contract (ADR-0023): choose
  field names carefully, they can never change.
- The revocation hooks in the Own Password change, Temporary set and Engineer
  removal paths (`register_engineers.py` and wherever the password is written).
- The **contract check**: a server-suite check that pins the request and
  response field names and types of every `/mobile/v1` route. 110 extends it.
- System Log events `mobile.login`, `mobile.login_failed`, `mobile.locked`,
  `mobile.logout`, `mobile.revoked`.

## Not in this ticket

- The transaction routes (110). The Manage Users window (111).

## Coverage

Server suite: sign-in success, wrong password, no Own Password, Temporary
password restricted to `password`, lock-out at the fifth failure and release
after 15 minutes (inject the clock), expiry after a day idle, slide on use,
every revocation trigger, Rename keeps the session, plain HTTP refused, token
not stored in clear.

## Cascade

- DB column/table: the migration, `init_db()`, the schema block in
  `docs/reference/database.md`.
- Endpoint shape and route credential: `door(...)` lines and the API table,
  Credential column, in `docs/reference/api.md`.
- `_log_event` calls: `docs/system-log-events.md` and `EVENT_SENTENCES`.
- New module beside an app: `MAP` in `tools/gate.py`, the two staging lists in
  `tools/server_checks/stage.py`, and the gate-held lists (`$SourceFiles`,
  `dev-run.ps1`, `$Payload`/`SOURCE_FILES`) - let `tools/gate.py` tell you which.
- `CLAUDE.md` files table: a row for `server_mobile.py`; and its row in
  `docs/reference/architecture.md`.
- `CONTEXT.md` **Door**: the definition lists the credential kinds; add the
  Mobile Session.
- `docs/reference/files-on-disk.md` only if the module writes a file.

## Verification

- `ast.parse()` every edited Python file.
- Against a running HTTPS server, with `curl --cacert ssl_cert.pem`: sign in,
  call `password` with a Temporary session, log out, and see each System Log
  entry.
- `py -3.12 tools/gate.py` passes.

## Done when

An Engineer with an Own Password can open, use and end a Mobile Session over
HTTPS, every ending in ADR-0024 ends it, and the contract check exists.
