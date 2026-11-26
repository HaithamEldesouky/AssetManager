# 125 - The Notifier and Remote Admin authenticate their history read

**Type:** feature (security) · **Depends on:** 123 (#299), 119 (#295) · **Issue:** [#301](https://github.com/HaithamEldesouky/AssetManager/issues/301)

Part of closing the Storekeeper's routes. Read ADR-0027 first. Tickets 123-127.
Runs beside 124; they share no file.

## Finding

After 123, `GET /transactions` answers by credential, but its two Notifier-side
callers send none: the Dashboard and the left-pending notice in
`notifier_app.py`, and Remote Admin's history panel in `notifier_remote.py`.
119 sends the Desktop Session on `/confirm`, `/reject` and `/pending` "and on
nothing else". Once both switches are on, both readers would be refused.

## Scope

- **`notifier_app.py`**: the Desktop Session on both `GET /transactions` calls.
  A Notifier with the history Permission still asks without `member=`; the
  server now decides.
- **`notifier_remote.py`**: the history panel's read sends the credential its
  `manage_records` actions already send (the admin password or the Capability
  Password), in the JSON body as `GET /admin/server_config` takes it. Its
  docstring stops saying the list needs no password.
- An older server ignores both, so no version check is needed.

## Not in this ticket

- Any server change (123), the Storekeeper (124), the setting (126).

## Coverage

Client suite: both Notifier reads carry the Desktop Session header; the Remote
Admin read carries the credential; 119's assertion that only three calls carry
the header is widened to five.

## Cascade

- The Notifier and Remote Admin sections of `docs/reference/apps.md`.

## Verification

- `ast.parse()` every edited Python file.
- Against a running server with 123: open the Dashboard as an Engineer without
  the Permission and see only their rows; open Remote Admin's history with the
  `manage_records` Capability Password.
- `py -3.12 tools/gate.py` passes.

## Done when

Every client caller of `GET /transactions` sends the credential the route now
answers by.
