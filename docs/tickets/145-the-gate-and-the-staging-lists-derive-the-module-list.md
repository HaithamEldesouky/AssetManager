# 145 - The gate and the staging lists derive the module list

**Type:** refactor - structural, no behaviour change, its own commit - **Depends on:** none - **Found by:** the 2026-10-19 audit, section 4 item 5 - **Issue:** [#322](https://github.com/HaithamEldesouky/AssetManager/issues/322)

## Finding

A new module beside an app has to be added by hand to four lists that nothing
derives and no gate holds - the `CLAUDE.md` cascade row "a new module beside an
app" names them:

- **`MAP` in `tools/gate.py`** (lines 113-175): one row per server module
  (`^server\.py$`, `^server_gui\.py$`, ... `^server_mobile\.py$`, 14 rows at
  114-127) beside a single `^gui_\w+\.py$` row, and one alternation naming every
  client module (134-138).
- **`SERVER_SRC` in `tools/server_checks/stage.py:215`**: 23 file names, and
  `GUI_FILES` (~359) derived from it.
- **`SRC_FILES` in `tools/client_checks/stage.py:294`**: `APPS` plus four
  satellites. It already lacks `notifier_pending.py`, which `installer.py`'s
  `SOURCE_FILES` ships - the drift this ticket removes.

## Scope

- `MAP`: the server rows become `^(server\w*|register_\w+|gui_\w+)\.py$`; the
  client alternation becomes `^(storekeeper|notifier)_\w+\.py$` plus a row for
  `installer|applaunch|client_update`. Every file that matched before must map
  to the same suites after: write the list of top-level `*.py` and each one's
  suites, before and after, into the commit message.
- `SERVER_SRC`: built from a glob of the same three patterns at the repo root,
  `server.py` first. Check whether anything depends on the current order (the
  comment says "in the order server.py imports them"); if `stage_import` does,
  keep the order by sorting with `server.py` first and say so.
- `SRC_FILES`: `APPS` plus every `*.py` in `installer.SOURCE_FILES`' values that
  is not a launcher, `common.py`, `ui_kit.py` or `client_update.py` (whichever
  the current tuple leaves out on purpose - read its comment). Reading
  `installer.SOURCE_FILES` without importing `installer.py`'s Tk code: parse it
  with `ast` if importing is heavy.
- **Watch the shard reshuffle.** Adding `notifier_pending.py` to `SRC_FILES` and
  any reordering can move checks between client shards; a check that passes alone
  and fails in the gate is a cross-group leak, not this change's bug - find it.

## Not in this ticket

- `$SourceFiles`, `dev-run.ps1`'s staged lists and `$Payload`/`SOURCE_FILES`:
  already derived or gate-held (cascade row text).

## Coverage

`tools/gate.py` gains one self-check: every
top-level `*.py` maps to at least one suite or to `()` on purpose, so a new file
can never fall through to "run everything" unnoticed. `py -3.12 tools/gate.py
--all` green before and after.

## Cascade

- `CLAUDE.md`, the Cascade table: the row "a new module beside an app" shrinks
  from four lists to what is left - a module whose name fits none of the `MAP`
  patterns needs a pattern in `tools/gate.py`. Edit the row to say exactly that,
  keeping it one line.
- `docs/reference/cascade.md` line 25: the same row's history; add what 145
  changed rather than rewriting the history.
- `docs/reference/tooling.md`: the sections for `gate.py` and the two `stage.py`
  files, wherever they list modules by hand.
- `docs/CODING_STANDARDS.md` if it tells a reader to add a module to these lists.

## Verification

- `ast.parse()` every edited Python file.
- `py -3.12 tools/gate.py --all` passes, and `py -3.12 tools/cascade-audit.py`
  passes on its own (it reads `CLAUDE.md`'s table).

## Done when

Adding a module named like its neighbours needs no list edited by hand.
