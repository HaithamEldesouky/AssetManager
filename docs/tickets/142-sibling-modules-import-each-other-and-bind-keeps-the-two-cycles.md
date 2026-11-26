# 142 - Sibling modules import each other, and bind() keeps the two cycles

**Type:** refactor - structural, no behaviour change, its own commit - **Depends on:** 141 (#318) (the same import block of `server.py`) - **Found by:** the 2026-10-19 audit, section 4 item 1 - **Issue:** [#319](https://github.com/HaithamEldesouky/AssetManager/issues/319)

## Finding

`server.py` hands each lifted module what it needs through `bind()`. Counted from
the 14 `bind()` calls for this ticket: **102 names, 31 of which are not
`server.py`'s at all** - they are another sibling module's, imported into
`server.py` only to be handed on:

| `bind()` at | target | sibling names it is handed |
|---|---|---|
| `server.py:5574` | `server_log` | `notify_of` (server_mail) |
| `:5583` | `server_archive` | `log_event`, `event_phrase` (server_log) |
| `:5602` | `server_lookup` | `log_event` |
| `:5619` | `server_cert` | `client_rows`, `command_rows`, `command_status`, `queue_command` (server_clients); `iis_host` (server_iis); `log_event` |
| `:5641` | `register_assets` | `log_event` |
| `:5649` | `register_transactions` | `log_event`; `load_lookup_table` (server_lookup) |
| `:5667` | `server_mobile` | `log_event`; `member_row` (register_engineers) |
| `:5681` | `register_engineers` | `end_mobile_sessions` (server_mobile); `log_event` |
| `:5816` | `server_mail` | `log_levels`, `log_event`, `event_sentence` (server_log) |
| `:5839` | `server_sync` | `check_import_mapping`, `import_fields`, `import_labels`, `map_import_columns` (server_lookup); `load_assets`, `save_asset` (register_assets); `log_db_timeout`, `log_event` |
| `:6959` | `server_clients` | `log_event`; `member_row`, `member_row_by_id` (register_engineers) |

Only two pairs are real import cycles: **`server_log` / `server_mail`** and
**`register_engineers` / `server_mobile`**. Everything else can be a plain
`from <sibling> import <name>` at the top of the module that uses it, as
`server_lookup` already does for `register_assets` and `register_transactions`
does for `_asset_key_sql`.

## Scope

- Each sibling name in the table becomes a direct import in the module that
  uses it, and leaves that module's `bind()` signature and `server.py`'s call.
- The two cycles keep one direction on `bind()` each: `server_mail` imports
  `server_log` directly and `server_log` keeps being handed `notify_of`;
  `server_mobile` imports `register_engineers` (or the reverse - whichever
  direction leaves the smaller `bind()`), and the other keeps its one bound name.
- Names that are `server.py`'s own (`get_db`, `BASE_DIR`, the paths, the
  `db_path` lambda) stay on `bind()`. Moving those is the audit's item 11, a
  separate, larger ticket.
- `tools/server_checks/stage.py` `stage_import` (~781-806) re-registers staged
  copies so a staged `server.py` binds its own siblings. With direct imports, a
  staged sibling resolves another sibling through `sys.modules`; make sure a
  staged server still gets staged siblings, not the repo's, and say in the commit
  what changed there.
- Before removing a bound name, find every check that calls `<module>.bind(...)`
  with a stub, or patches the name on `server`, and re-point it at the module
  that now owns the import. A name with no load site in `server.py` can still be
  live through a check that patches it.

## Not in this ticket

- `get_db`, file paths and config moving to a leaf module (audit item 11).
- The five background loops (143, which depends on this one).

## Coverage

None new. Run `py -3.12 tools/gate.py --all` before and after; both green. A
staged-import check (`db_path` group) is the one most likely to catch the
`stage_import` hazard - read its result, not only the last line.

## Cascade

- `CLAUDE.md`'s file table: every row that counts what `server.py` hands a module
  through `bind()` ("hands it `get_db` and twelve more names", "and fourteen
  more", and the `server_cert.bind()` / `register_transactions.bind()` /
  `server_sync.bind()` mentions in the `server_clients`, `server_lookup` and
  `register_engineers` rows). Re-derive each count from the new `bind()` calls.
- `docs/reference/architecture.md`: the same facts in its module rows.
- Two tickets that rewrite these `CLAUDE.md` rows do not run together; 143 waits
  for this one.

## Verification

- `ast.parse()` every edited Python file.
- Against a running server: the console opens, a Transaction is created and
  confirmed, a System Log row is written, a mail rule fires (stubbed SMTP).
- `py -3.12 tools/gate.py --all` passes.

## Done when

`bind()` carries only `server.py`'s own names, plus one name each for the two
cycles.
