# 134 - The desktop Reject refuses a blank reason

**Type:** bug - **Depends on:** 133 (#310), and a release with 133 (#310)'s Notifier in the field - **Found by:** the 2026-10-19 audit, section 3.2 - **Issue:** [#311](https://github.com/HaithamEldesouky/AssetManager/issues/311) - **Status:** waiting - start only when the Notifiers in the field require a reason (133)

## Finding

`POST /reject/<id>` (`server.py:4605`) accepts a blank `reason` and records
"(no reason given)" through `_decide_transaction` (`server.py:4521`, `:4572`).
`POST /mobile/v1/reject/<id>` refuses one with 400 `reason_required`
(`server.py:6585`), and `POST /transactions/cancel` refuses one too. One verdict,
two rules, decided by which device the Engineer held.

## Scope

- The blank-reason refusal moves into `_decide_transaction`, the one function
  both reject routes call, so desktop and mobile answer it the same way: 400
  `reason_required` with the mobile route's sentence. The mobile route's own
  check is then removed rather than kept as a second copy; its answer must stay
  byte-identical (ADR-0023 freezes the mobile contract).
- A Confirm carries no reason and is unaffected.

## Not in this ticket

- The client half (133), which must be in the field first: a Notifier from before
  133 sends blank reasons, and `notifier_pending` treats any 4xx as permanent, so
  refusing them early would discard Engineers' rejections without a word.

## Coverage

Server checks: `POST /reject/<id>` with `reason: ""` and with `reason: "  "` is
400 `reason_required` and the row stays Pending; the mobile route's answer is
unchanged.

## Cascade

- `docs/reference/api.md`: the `POST /reject/<id>` row names `reason_required`;
  the `/mobile/v1/reject/<id>` row is unchanged.

## Verification

- `ast.parse()` every edited Python file.
- Against a running server: a blank desktop reject is 400 and the row is still
  Pending; a reject with a reason is 200.
- `py -3.12 tools/gate.py` passes.

## Done when

A rejection carries a reason whichever door it came through.
