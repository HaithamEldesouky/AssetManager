# 126 - The Admin requires a Storekeeper Session

**Type:** feature (security) · **Depends on:** 123 (#299), 120 (#296) · **Issue:** [#302](https://github.com/HaithamEldesouky/AssetManager/issues/302)

Part of closing the Storekeeper's routes. Read ADR-0027 first. Tickets 123-127.
Sequenced after 120 rather than beside it: both add a toggle to the same Server
Settings block and a column to Connected Clients.

## Finding

After 123 the Storekeeper's routes check a Storekeeper Session when one is sent,
and still serve a request that sends none. Nothing lets the Admin stop serving
the open form, see whether the store is ready, or revoke the session.

## Scope

- **`require_storekeeper_session`** in `server_config.json`, `false` by default,
  read on every request. While `true`, `POST /transactions`, `/export` and
  `/stats` with no token are `401 session_required`. `GET /transactions` with no
  credential is refused only while **both** this and `require_desktop_session`
  are `true`.
- **Server Settings** gets the toggle beside 120's, behind the admin password or
  the Server Settings Capability Password, locally and through
  `POST /admin/storekeeper_session` remotely - a route of its own, as 120's is,
  since `POST /admin/server_config`'s Door is the Change Host / Port capability.
- **Switching it on asks first**, naming any Storekeeper Client that checked in
  within the last 14 days and holds no Storekeeper Session (joined on
  `client_id`).
- **Connected Clients** shows, per Storekeeper Client, whether it holds a
  Storekeeper Session, with a Revoke that calls 123's function.
- System Log event when the setting changes, naming who changed it and to what.
- The rollout steps go into `docs/runbooks/release.md`: publish the update, open
  the Storekeeper Session at the store machine with the admin password, watch
  Connected Clients, switch on.

## Not in this ticket

- The Storekeeper side (124), the Notifier reads (125).
- Removing the setting (127).

## Coverage

Server suite: off serves no token as before; on refuses it on the three
Storekeeper routes; `GET /transactions` with no credential is refused only with
both switches on; the switch-on count; Revoke ends the row. Console checks for
the toggle and the column, as 120's are held.

## Cascade

- `server_config.json` keys in `docs/reference/files-on-disk.md`.
- The Server Settings and Connected Clients bullets in `docs/reference/apps.md`.
- `docs/reference/api.md` for the refusals and `POST /admin/storekeeper_session`.
- Each `_log_event`: `docs/system-log-events.md` and `EVENT_SENTENCES`.
- `docs/runbooks/release.md`.

## Verification

- `ast.parse()` every edited Python file.
- Against a running server: switch on with a Storekeeper holding no session and
  read the count; submit with no token and see `401`; revoke from Connected
  Clients and see the Storekeeper's next submission refused.
- `py -3.12 tools/gate.py` passes.

## Done when

The Admin can require a Storekeeper Session, see first whether the store has one,
and revoke it.
