# 124 - The Storekeeper sends its Storekeeper Session

**Type:** feature (security) · **Depends on:** 123 (#299), 119 (#295) · **Issue:** [#300](https://github.com/HaithamEldesouky/AssetManager/issues/300)

Part of closing the Storekeeper's routes. Read ADR-0027 first. Tickets 123-127.
Runs beside 125; they share no file.

## Finding

After 123 the Asset Server issues a Storekeeper Session, but the Storekeeper app
sends nothing on `POST /transactions`, `GET /transactions`, `/export` and
`/stats`.

## Scope

- **"Admin required"**: on a run with no token, against an Asset Server whose
  `GET /health` carries `storekeeper_session: true`, the app shows a dialog that
  takes the admin password and asks `POST /auth/session` with
  `{"storekeeper": true, "password", "client_id"}`. Opened in the app, never by
  the installer (ADR-0027: the installer runs elevated, possibly as the Admin's
  account). A server without the key: send nothing, as today.
- **The token is stored encrypted with DPAPI**, current-user scope, in a file of
  its own beside `config.json`, through 119's helper. If 119 put that helper in
  `notifier_app.py`, move it to `common.py` (rule 10) rather than copying it.
  Never in `config.json`, never in a log line.
- **`Authorization: Bearer <token>`** on the four routes, from
  `storekeeper_app.py`, `storekeeper_bulk.py` and `storekeeper_export.py`, and on
  nothing else.
- **On `401 session_required`**: a `POST /transactions` stays in the offline
  buffer (ADR-0018), "Admin required" opens, and the buffer is replayed once a
  session is open. A refused read shows the same dialog. Storekeeper is told an
  Admin is needed, not asked for a password he does not have.

## Not in this ticket

- Any server or console change (123, 126).
- `POST /transactions/cancel` and `POST /members` stay open (ADR-0027).

## Coverage

Client suite: the dialog stores an encrypted token and no plaintext copy exists
on disk; the four calls carry the header and no other call does; a server
without `storekeeper_session` gets no dialog and no header; a 401 holds the
submission, opens the dialog and replays it once.

## Cascade

- The Storekeeper section of `docs/reference/apps.md`.
- The new file beside the app in `docs/reference/files-on-disk.md`.
- A helper moved into `common.py`: the `common.py` row in
  `docs/reference/architecture.md`.
- A new module, if one is added: the four lists in `CLAUDE.md`'s Cascade table,
  and `$Payload`/`SOURCE_FILES`.

## Verification

- `ast.parse()` every edited Python file.
- Run a source-mode Storekeeper against a running server with 123: open the
  session with the admin password, submit, export; revoke the session on the
  server, submit, see "Admin required" and the submission land after it.
- `py -3.12 tools/gate.py` passes.

## Done when

An updated Storekeeper holds a Storekeeper Session and sends it on its four
routes, and loses no movement when the session is refused.
