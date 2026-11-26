# 128 - The Notifier keeps the session a Log on just opened

**Type:** bug - **Depends on:** none - **Found by:** the 2026-10-19 audit, 3.1 item 1 - **Issue:** [#305](https://github.com/HaithamEldesouky/AssetManager/issues/305)

## Finding

Log on succeeds, then the Log on window comes back; in 3 of 12 runs the session
the Log on had just obtained is erased as well (`desktop_session.dat` gone,
`/pending` answering 401). Reproduced 12 of 12 with real threads and the real Tk
mainloop.

The order in `finish()` inside `_show_setup_wizard` (`notifier_app.py` ~2722-2749)
is the cause:

1. `self._apply_cfg(new_cfg)` (`notifier_app.py:2735`) ends by starting a
   `_poll_once` thread (`notifier_app.py:2479`).
2. Only afterwards does `self._open_session(server, member, pw)`
   (`notifier_app.py:2749`) ask `POST /auth/session` and `_session_save` the token.

The poll that step 1 started runs with no token, gets 401, and calls
`_logon_again` (`notifier_app.py:2422`), which runs `_session_forget()` and puts
the Log on window back up. When that `_session_forget()` lands after
`_session_save`, the new session is deleted too.

The forced-change path has the same shape and a wider window: with
`must_change_password`, the poll starts at 2735 and the session is not asked for
until `OwnPasswordWindow`'s `on_done` runs, which waits on the engineer.

## Scope

- A Log on starts no poll before its Desktop Session is stored. Either open the
  session before `_apply_cfg` starts the poll, or have `finish()` apply the config
  without the poll and start it once `_open_session` has returned (on both the
  plain path and the `OwnPasswordWindow` `on_done` path).
- `_apply_cfg`'s other caller (`notifier_app.py:2378`, Settings) keeps its poll:
  a running session is already stored there.
- A poll's 401 that arrives while a Log on is in flight must not forget a session
  the Log on stored. If the reorder alone cannot guarantee that, guard
  `_logon_again` so it does nothing while a Log on is in progress.

## Not in this ticket

- Any change to when or why `_logon_again` fires for a session the server really
  revoked (ADR-0026).

## Coverage

A client check in `tools/client_checks/` (the `notifier` group) that drives
`finish()` with a stubbed `/auth/session` and a stubbed poll that answers 401 if
it runs before the token is saved, and asserts: no Log on window is asked for
again, and the token file is present afterwards. Run it with the poll on a real
thread, as the audit's repro did; a single-threaded stub hides the race.

## Cascade

None expected. If `docs/reference/apps.md` describes the Log on sequence, check
the sentence still holds.

## Verification

- `ast.parse()` every edited Python file.
- Against a running server: Log on from a fresh Notifier ten times; the Log on
  window never returns and `desktop_session.dat` exists after each.
- `py -3.12 tools/gate.py` passes.

## Done when

A successful Log on leaves the Notifier logged on, every time.
