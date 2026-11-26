# 141 - The dead code the audit found is removed

**Type:** refactor - structural, no behaviour change, its own commit - **Depends on:** none - **Found by:** the 2026-10-19 audit, 3.1 item 7 and section 4 item 2 - **Issue:** [#318](https://github.com/HaithamEldesouky/AssetManager/issues/318)

Lands before 142, which rewrites the same import block of `server.py`.

## Finding

Code nothing calls, each checked for references by name across `*.py` and
`tools/` for this ticket:

- **`server._asset_identity_clashes`** (`server.py:3521`) - no reference anywhere.
- **`NotificationPopup._tick`** (`notifier_app.py:984-991`) re-arms itself every
  two seconds and nothing has started it since commit 8658d12. The only
  reference is `tools/client_checks/notifier.py:1245-1246`, which saves it and
  patches it to a no-op - which is why a search by name counted it as covered.
- **`ui_kit.Pill.grid_forget`** (`ui_kit.py:1460-1461`) - no Pill caller.
- **`ui_kit.ROW_H`** (`ui_kit.py:1649`) - referenced nowhere in code.
- **14 dead re-imports in `server.py`'s import block (lines 40-283):**
  `CERT_NEXT_DAYS`, `_cert_to_pem` (from `server_cert`); `_sync_keys`,
  `_sync_names`, `_sync_rows` (`server_sync`); `CLEAR_AGE_MIN_DAYS`,
  `_CHECKIN_MEMBER_AT` (`server_clients`); `_DIFF_HEAD`, `_DIFF_PART`,
  `_DIFF_TAIL` (`server_log`); `_migration_files` (`server_archive`);
  `_IMPORT_ALIASES`, `_PROPOSAL_PENDING`, `_import_key` (`server_lookup`). Each
  appears in `server.py` only on its import line (`CLEAR_AGE_MIN_DAYS` once more,
  in a docstring at ~5541), and no `tools/` check or `gui_*.py` reaches it as
  `M.<name>` or `S.<name>`. `gui_settings.py` imports `_cert_to_pem` from
  `server_cert` itself, not through `server.py`.

## Scope

- Delete each item above. For `_tick`, delete the save-and-patch in
  `tools/client_checks/notifier.py` and its restore with it.
- Before deleting each re-import, grep once more for `getattr(M`, `setattr(M`
  and string uses of the name in `tools/`: a name with no load site can still be
  live through a check that patches it.
- `CLEAR_AGE_MIN_DAYS` in the docstring at ~5541 stays as prose; the constant
  still exists in `server_clients.py`.

## Not in this ticket

- Any other import trimming: 142 removes names that move to direct sibling
  imports.

## Coverage

None new. The full server and client suites are the regression check: run
`py -3.12 tools/gate.py` before the change and after; both green.

## Cascade

- `docs/reference/architecture.md`: the `ui_kit.py` row (line 32, about 25,600
  characters) names `ROW_H`; drop it there.

## Verification

- `ast.parse()` every edited Python file.
- `git diff --stat`: `server.py` shows only the removed lines (it is CRLF; see
  `docs/CODING_STANDARDS.md`, Editing these files).
- `py -3.12 tools/gate.py` passes.

## Done when

None of the names above exists, and the suites are as green as before.
