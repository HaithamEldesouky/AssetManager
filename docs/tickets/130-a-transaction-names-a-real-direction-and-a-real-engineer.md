# 130 - A Transaction names a real direction and a real Engineer

**Type:** bug - **Depends on:** none - **Found by:** the 2026-10-19 audit, 3.1 items 3 and 4 - **Issue:** [#307](https://github.com/HaithamEldesouky/AssetManager/issues/307)

One ticket for two refusals because both land in the same two functions of
`register_transactions.py`, the one door for creation (rule 6) and the one for a
correction, and both cascade into the same two rows of `docs/reference/api.md`.

## Finding

**1. `POST /transactions` accepts any `direction`.** A body with
`"direction": "Sideways"` answers 201. `_create_transaction`
(`register_transactions.py:107`) checks only that the field is present
(`:133`). `_modify_transaction` already refuses the same value
(`register_transactions.py:525`, `bad_direction`). `/stats` counts on
`'Out Store'`, so such a row is pending forever and counted nowhere.

**2. `POST /transactions` and `/transactions/modify` accept a `team_member` who
is not an Engineer.** The only `team_members` lookup in `_create_transaction` is
the auto-approve one (`register_transactions.py:200-205`), whose comment says an
Engineer not on the list "keeps what was sent". Reached three ways in the audit:
the API directly; a Storekeeper offline buffer naming an Engineer removed
meanwhile (flushed into Pending #25 for "Nobody Here"); and the Remote Admin
Correct window through `/transactions/modify`. No Notifier polls for that name, so
the row is never answered.

## Scope

- `_create_transaction`: `direction` must be `Out Store` or `In Store`, refused
  400 `bad_direction` with the sentence `_modify_transaction` already uses.
- `_create_transaction`: `team_member` must match a row of `team_members`
  (NOCASE, as the auto-approve lookup already matches), refused 400 `bad_member`
  naming the name sent. Reuse the existing lookup at `:200` rather than adding a
  second query; the spelling correction it makes stays.
- `_modify_transaction`: the same Engineer check, **only when `team_member`
  changes** - the reason the identifier re-check runs only on a change
  (`register_transactions.py` ~556-562) applies here too: an Engineer removed
  after the row was written must not block correcting the row's notes.
- No new refusal codes: `bad_direction` and `bad_member` are the codes
  `/transactions/modify` already answers.
- Mid-rollout: an older Storekeeper flushing a buffered row gets a 4xx, which its
  flush already treats as permanent and reports (`storekeeper_app.py` ~1912). Say
  so in the commit; no client change is needed.
- Update the comment at `register_transactions.py:191-198` that says an unknown
  Engineer keeps what was sent.

## Not in this ticket

- Moving `_decide_transaction`, `_modify_detail` and the rest of the
  `transactions` writers out of `server.py` (audit section 4, item 8). That
  restructure is a ticket of its own.
- The Asset Type and "nothing changed" defects in `/transactions/modify` (131).

## Coverage

Server checks: `POST /transactions` with `Sideways` is 400 `bad_direction`; with an
unknown Engineer is 400 `bad_member`; with an Engineer's name in another case is
201 and stored in the Engineer's spelling; `/transactions/modify` changing
`team_member` to an unknown name is 400 `bad_member`; a modify that leaves
`team_member` unchanged on a row whose Engineer was since removed still succeeds.

## Cascade

- `docs/reference/api.md`: the `POST /transactions` row and the
  `POST /transactions/modify` row name the two refusals. Both rows are long single
  lines; 131 and 138 edit them after this ticket.
- `docs/reference/apps.md`: if the Storekeeper's offline buffer bullet describes
  what a flushed row can be refused for, add the Engineer case.

## Verification

- `ast.parse()` every edited Python file.
- Against a running server: `POST /transactions` with `Sideways` and with
  `Nobody Here` both answer 400 with the codes above; a valid body still 201.
- `py -3.12 tools/gate.py` passes.

## Done when

No door creates or corrects a Transaction whose direction is not one of the two,
or whose Engineer does not exist.
