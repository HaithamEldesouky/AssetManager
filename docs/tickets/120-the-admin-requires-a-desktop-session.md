# 120 - The Admin requires a Desktop Session

**Type:** feature (security) · **Depends on:** 118 · **Issue:** [#296](https://github.com/HaithamEldesouky/AssetManager/issues/296)

Part of closing the desktop transaction routes. Read ADR-0026 first. Tickets
118-122. Runs beside 119; they share no file.

## Finding

After 118 the three routes check a Desktop Session when one is sent, and still
serve a request that sends none. Nothing lets the Admin stop serving the open
form, or see whether the field is ready for it.

## Scope

- **`require_desktop_session`** in `server_config.json`, `false` by default, read
  on every request so a change needs no restart. While `true`, a request to
  `/confirm`, `/reject` or `/pending` with no token is `401 session_required`.
- **Server Settings** gets the toggle, behind the admin password or the Server
  Settings Capability Password, the same Door as the window's other settings,
  locally and through `POST /admin/desktop_session` remotely - a route of its own,
  since `POST /admin/server_config`'s Door is the Change Host / Port capability.
- **Switching it on asks first**, naming how many Notifiers checked in within the
  last 14 days and hold no Desktop Session (joined on `client_id`).
- **Connected Clients** shows, per Notifier, whether it holds a Desktop Session.
- **Manage Users** lists every session an Engineer holds, both origins, with one
  Revoke for each, beside the Mobile Session revoke that is there today.
- System Log event when the setting changes, naming who changed it and to what.
- The rollout steps go into `docs/runbooks/release.md`: set Temporary Own
  Passwords for Engineers who have none, publish the update, watch Connected
  Clients, switch on.

## Not in this ticket

- The Notifier side (119).
- Removing the setting (122).

## Coverage

Server suite: off serves no-token requests, on refuses them with
`session_required`, a token is checked either way; the count of Notifiers
without a session; the toggle's Door. Console suite: the toggle, the warning,
the new Connected Clients column and the Manage Users rows are measured at
their minimums.

## Cascade

- The setting: `docs/reference/files-on-disk.md` for `server_config.json`'s keys,
  and `docs/reference/api.md` for `POST /admin/desktop_session`.
- Windows: `docs/reference/apps.md`.
- The `_log_event`: `docs/system-log-events.md` and `EVENT_SENTENCES`.

## Verification

- `ast.parse()` every edited Python file.
- Against a running server: off, `curl` a Confirm with no token and see it
  served; switch on in the Server GUI, see the warning count, `curl` again and
  see `401`.
- `py -3.12 tools/gate.py` passes.

## Done when

The Admin can see which Notifiers are ready and can make the Asset Server refuse
an open Confirm, Reject or Pending read.
