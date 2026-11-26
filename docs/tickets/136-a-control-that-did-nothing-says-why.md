# 136 - A control that did nothing says why

**Type:** bug - **Depends on:** 133 (#310) (cascade line only: the Remote Admin bullet of `docs/reference/apps.md`) - **Found by:** the 2026-10-19 audit, section 3.2 - **Issue:** [#313](https://github.com/HaithamEldesouky/AssetManager/issues/313)

One rule across three windows: when a control does nothing, or does something
other than what its status line says, the line says what actually happened. Each
fix is a message, not a change to what the control does.

## Finding

- **Storekeeper, Export with From after To** answers "No records match the
  selected filters." (`storekeeper_export.py:252`) and never says the range is
  backwards.
- **Server GUI, Manage Users, Rename with the name unchanged** returns at
  `do_rename`'s `if new_name == original: return True` (`gui_users.py:573-576`)
  with no line. The click-through recorded "nothing visible" in all six runs.
  Revoke all sessions is disabled in the same state, with nothing saying why;
  check whether that is deliberate before changing it.
- **Remote Admin, Connected Clients:** after a queued command,
  `self.panel._call(..., "Queued.")` (`notifier_remote.py` ~1673-1677) is
  followed at once by `self.reload()`, whose own `_call(..., "Re-read.")`
  (`notifier_remote.py:1539`) overwrites the line. Log Off and Reset Identity show
  only "Re-read.".

## Scope

- Export: a From after To is refused before the query with "From is after To -
  the range is backwards.", in the window's existing error line.
- Manage Users: Rename with the name unchanged says "Type the new name first."
  (or the window's equivalent wording) in the card's message line.
- Connected Clients: the line after a command keeps "Queued." - `reload()` after
  a command does not replace the command's line (for example a `quiet` flag on
  `_call`, or `reload` taking the line to show).

## Coverage

- Client checks: Export with From after To shows the backwards-range line
  (`storekeeper` group); Connected Clients' line reads "Queued." after Log Off
  with a stubbed `/clients/command` (`remote_admin` group).
- Server check (console group): Rename with the name unchanged sets the message
  line.

## Cascade

- `docs/reference/apps.md`: the Export to Excel bullet (line 20) and the Remote
  Admin bullet (line 56) only if they describe these lines. Sequenced after 133
  and before 139 for line 56.

## Verification

- `ast.parse()` every edited Python file.
- In each app: the three cases above show their line.
- `py -3.12 tools/gate.py` passes.

## Done when

None of the three controls leaves its user guessing whether it ran.
