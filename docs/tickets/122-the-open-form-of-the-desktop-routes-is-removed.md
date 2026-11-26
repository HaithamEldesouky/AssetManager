# 122 - The open form of the desktop routes is removed

**Type:** refactor (security) · **Depends on:** 119, 120, and the field having
moved · **Issue:** [#298](https://github.com/HaithamEldesouky/AssetManager/issues/298) · **Status:** waiting - start only when the Admin has
run with Require a Desktop Session on for a full release

Part of closing the desktop transaction routes (ADR-0026). Tickets 118-122.

## Finding

After 120 the three routes serve a request with no token whenever
`require_desktop_session` is off. Once every Notifier in the field sends a
Desktop Session and the setting has been on for a release, that path is code
nobody should reach.

## Scope

- `/confirm`, `/reject` and `/pending` refuse a request with no token, always.
  `DOOR_DESKTOP` stops being optional, and `door()` goes back to refusing
  `optional` on every fixed Door.
- `require_desktop_session` is removed: the key is ignored where it is found in
  `server_config.json`, the Server Settings toggle and its warning go.
- The Notifier's open-form fallback for an Asset Server with no
  `POST /auth/session` goes, and its client-suite case with it.

## Cascade

- `door(...)` lines and `docs/reference/api.md`.
- `docs/reference/files-on-disk.md`, `docs/reference/apps.md`,
  `docs/runbooks/release.md`.
- ADR-0026's rollout section gains one line saying the setting is gone.

## Verification

- `ast.parse()` every edited Python file.
- `curl` a Confirm with no token against a running server: `401`.
- `py -3.12 tools/gate.py` passes.

## Done when

The three routes have one Door and no open form.
