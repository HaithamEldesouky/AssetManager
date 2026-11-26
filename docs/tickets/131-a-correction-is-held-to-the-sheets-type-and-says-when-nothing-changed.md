# 131 - A correction is held to the sheet's Asset Type, and says when nothing changed

**Type:** bug - **Depends on:** 130 (#307) (same function, same `docs/reference/api.md` row) - **Found by:** the 2026-10-19 audit, 3.1 item 5 - **Issue:** [#308](https://github.com/HaithamEldesouky/AssetManager/issues/308)

Sequenced after 130: both edit `_modify_transaction` in `register_transactions.py`
and the `POST /transactions/modify` row of `docs/reference/api.md`, one long line.

## Finding

**1. A type-only correction skips the lookup sheet.** `POST /transactions/modify`
with `asset_type: "Spaceship"` and unchanged identifiers is saved. The rule-6
re-check in `_modify_transaction` (`register_transactions.py` ~556-572) runs only
when an identifier changes, and it is the only place the type is set from the
sheet. `asset_type` is in `MODIFIABLE` (`server.py:5156`). Rules 2 and 6 say the
type is the sheet's.

**2. A correction the sheet reverts is reported as saved.** An identifier edit the
sheet resolves back to the row's own canonical values (one identifier still
matching, the other typed wrong) answers 200 `{"status": "modified"}`. The Remote
Admin Correct window (`RemoteCorrectionWindow`, `notifier_remote.py:2111`) closes
as saved and the console's Modify Selected (`gui_records.py:637`) reports success,
with nothing saying the row did not change.

## Scope

- `_modify_transaction`: when `asset_type` is sent and the row's asset is in the
  sheet, the type must equal the sheet's type for that asset; otherwise 400
  `bad_type` naming the sheet's type. Refused rather than silently corrected,
  because a silent correction is defect 2 again. With an empty or unreadable
  sheet the check is skipped, as creation skips it.
- The 200 answer gains `changed`: the list of column names that moved, empty when
  none did. Additive - an older client ignores it. `_modify_detail` already
  computes the changes (`register_transactions.py` ~614), so reuse it rather than
  diffing twice.
- The Correct window and Modify Selected read `changed`: empty means a line
  "Nothing changed - the lookup sheet's values are what the row already holds."
  and the window stays open. A server without `changed` (mid-rollout) keeps
  today's behaviour.

## Not in this ticket

- The Engineer and direction checks (130).

## Coverage

Server checks: a type-only modify to a type the sheet does not give that asset is
400 `bad_type`; to the sheet's own type is 200; an identifier edit the sheet
reverts answers 200 with `changed: []`; a real change lists its columns. Client
check (`remote_admin` group): the Correct window stays open and shows the
nothing-changed line on `changed: []`.

## Cascade

- `docs/reference/api.md`: the `POST /transactions/modify` row names `bad_type`
  and the `changed` key.
- `docs/reference/apps.md`: the Remote Admin bullet (line 56, one line of about
  12,500 characters) if it describes what Correct reports; 133, 136, 139 and 140
  are sequenced behind this ticket for that line.

## Verification

- `ast.parse()` every edited Python file.
- Against a running server: modify with `asset_type: "Spaceship"` is 400
  `bad_type`; a reverted identifier edit answers `changed: []`.
- `py -3.12 tools/gate.py` passes.

## Done when

A correction cannot give an asset a type the sheet does not, and a correction that
changed nothing says so.
