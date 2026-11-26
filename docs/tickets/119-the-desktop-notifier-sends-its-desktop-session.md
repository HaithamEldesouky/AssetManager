# 119 - The desktop Notifier sends its Desktop Session

**Type:** feature (security) · **Depends on:** 118 · **Issue:** [#295](https://github.com/HaithamEldesouky/AssetManager/issues/295)

Part of closing the desktop transaction routes. Read ADR-0026 first. Tickets
118-122. Runs beside 120; they share no file.

## Finding

After 118 the Asset Server can issue a Desktop Session, but the Notifier checks
the Own Password once at logon through `POST /auth/verify` and sends nothing
after it.

## Scope

- **Logon** (`_show_setup_wizard`) asks `POST /auth/session` with the name, the
  password and this Client's `client_id`, after any Temporary Own Password has
  been replaced. A `404` means an older Asset Server: carry on with no token, as
  today.
- **The token is stored encrypted with DPAPI**, current-user scope, through
  `ctypes` and no new dependency, in a file of its own beside `config.json`.
  Never in `config.json`, never in a log line.
- **`Authorization: Bearer <token>`** on `POST /confirm/<id>`, `POST /reject/<id>`
  and `GET /pending/<member>`, and on nothing else. The header is added in
  `common.py` if the Storekeeper could ever reach the helper, otherwise in the
  Notifier; say which.
- **After an update**, a Notifier that is logged on but holds no token opens the
  logon window once, only where the Asset Server answers `POST /auth/session`.
- **On `401 session_required`**: the Confirm or Reject is kept as a held write
  (ADR-0018, `notifier_pending.py`), the logon window opens, and the write is
  replayed after logon. The popup queue waits while the window is open.
- **Log off** calls `POST /auth/logout` and deletes the token file; offline, it
  deletes the file and the session ends at the next ending the server applies.
- **Changing the Own Password** from the Notifier stores the token the reply
  carries.

## Not in this ticket

- Any server or console change (118, 120).
- The Storekeeper and its routes (121).

## Coverage

Client suite: logon stores an encrypted token and no plaintext copy exists on
disk; the three calls carry the header and no other call does; a 404 on
`/auth/session` keeps the open form; a 401 holds the write, opens logon and
replays it once; Log off removes the file.

## Cascade

- The Notifier section of `docs/reference/apps.md`.
- The new file beside the app in `docs/reference/files-on-disk.md`.
- A new module, if one is added: the four lists in `CLAUDE.md`'s Cascade table,
  and `$Payload`/`SOURCE_FILES`.

## Verification

- `ast.parse()` every edited Python file.
- Run a source-mode Notifier against a running server with 118: log on, Confirm
  a Transaction, read the System Log actor; revoke the session from the server's
  database, Reject one, see logon open and the Reject land after it.
- `py -3.12 tools/gate.py` passes.

## Done when

An updated Notifier Confirms, Rejects and reads its Pending queue with its own
Desktop Session, and still works against an Asset Server that has none.
