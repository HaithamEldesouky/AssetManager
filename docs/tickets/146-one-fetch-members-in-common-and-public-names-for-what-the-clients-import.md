# 146 - One fetch_members in common.py, and public names for what the clients import

**Type:** refactor - structural, no behaviour change, its own commit - **Depends on:** 144 (#321) (adjacent lines in `installer.py`: `fetch_members` sits directly above `_bundled_path`) - **Found by:** the 2026-10-19 audit, section 4 items 6 and 7 - **Issue:** [#323](https://github.com/HaithamEldesouky/AssetManager/issues/323)

One ticket for two items because both are the same rule (rule 10: shared client
code lives in `common.py`, and is used as such) applied to the same import lines
of the same three files, and both cascade into the one `common.py` row of
`docs/reference/architecture.md`.

## Finding

**1. Three copies of "read the Engineer list".** `fetch_members` in
`notifier_app.py:279-290` and in `installer.py:368-379` are the same function,
fallback to `TEAM_MEMBERS` included. `storekeeper_app.py:1606-1620`
(`_load_members`) inlines the same `GET /members` and keeps the names; its
fallback is the list it already holds.

**2. Private names imported as if public.** `storekeeper_app.py:28-34` and
`notifier_app.py:15-20` import `_ver_tuple`, `_load_update_state`,
`_save_update_state`, `_has_client_package` and `_mark` from `common.py`;
`notifier_remote.py` uses one of them too. No check under `tools/` references
these names (grepped for this ticket).

## Scope

- `common.fetch_members(server_url)` - the body both copies share. `notifier_app`
  and `installer` import it and drop their own. `storekeeper_app._load_members`
  calls it for the names and keeps its own repaint of the comboboxes; behaviour
  when the server is unreachable stays as it is in each app (the Storekeeper keeps
  the list it holds rather than falling back to `TEAM_MEMBERS` - preserve that,
  for instance by passing its fallback in).
- Rename the five names in `common.py` without the underscore (`ver_tuple`,
  `load_update_state`, `save_update_state`, `has_client_package`, `mark`), and
  every use. `mark` alone may be too short a public name; pick one that says what
  it marks and use it everywhere.
- Rule 10 holds: the server imports none of it.

## Not in this ticket

- One update offer for both clients (audit item 9), which would remove some of
  these imports altogether. Not filed yet; if it lands first, this ticket shrinks.
- Replacing the `TEAM_MEMBERS` fallback with an on-disk cache (audit item 15).

## Coverage

None new. Client suites green before and after. A check that stubs `api` for
`/members` in either app is re-pointed at `common.fetch_members` if it patched
the app's own copy.

## Cascade

- `docs/reference/architecture.md`, the `common.py` row (line 31, about 5,500
  characters): names `_has_client_package` and `_mark`; rename them there and add
  `fetch_members`. Another ticket that edits this row is sequenced against this
  one.
- A client module's import list changes, not its file list: `$Payload`,
  `SOURCE_FILES` and the staging lists are untouched.
- `installer.py` is CRLF; check `git diff --stat` before staging.

## Verification

- `ast.parse()` every edited Python file.
- Against a running server: the Notifier's Log on and the installer list the
  Engineers; the Storekeeper's dropdown fills; with the server stopped each falls
  back as before.
- `py -3.12 tools/gate.py` passes.

## Done when

The Engineer list is read in one place, and nothing outside `common.py` imports
a name of it that starts with an underscore.
