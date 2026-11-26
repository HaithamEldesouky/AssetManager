# 127 - The open form of the Storekeeper routes is removed

**Type:** refactor (security) · **Depends on:** 124 (#300), 125 (#301), 126 (#302), and the store
having moved · **Issue:** [#303](https://github.com/HaithamEldesouky/AssetManager/issues/303) · **Status:** waiting - start only when the Admin
has run with Require a Storekeeper Session on for a full release

Part of closing the Storekeeper's routes (ADR-0027). Tickets 123-127.

## Finding

After 126, `POST /transactions`, `/export` and `/stats` serve a request with no
token whenever `require_storekeeper_session` is off. Once the store machine
sends a Storekeeper Session, that open form is a door nobody uses.

## Scope

- Remove `require_storekeeper_session` and its Server Settings toggle; the three
  routes always refuse a request with no token.
- `GET /transactions` refuses a request with no credential once 122 has removed
  the desktop open form too; until then it follows 122's setting alone. Say
  which state the code landed in.
- Remove the Storekeeper app's "server without `storekeeper_session`" path.

## Cascade

- `docs/reference/api.md`, `docs/reference/apps.md`,
  `docs/reference/files-on-disk.md` and `docs/runbooks/release.md` stop naming
  the setting.
- ADR-0027's rollout section gains one line saying the setting is gone.
- The `door(...)` lines drop `optional`.

## Verification

- `ast.parse()` every edited Python file.
- Against a running server: a request with no token is refused with the setting
  key still present in an old `server_config.json`.
- `py -3.12 tools/gate.py` passes.

## Done when

No Storekeeper route serves a request that carries no credential.
