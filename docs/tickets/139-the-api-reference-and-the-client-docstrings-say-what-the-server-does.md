# 139 - The API reference and the client docstrings say what the server does

**Type:** docs - **Depends on:** 130 (#307) (the `POST /transactions` row of `docs/reference/api.md`), 136 (#313) (the Remote Admin bullet of `docs/reference/apps.md`), 137 (#314) (the `/admin/verify` and `/auth/verify` rows) - all three cascade lines only - **Found by:** the 2026-10-19 audit, section 3.2 - **Issue:** [#316](https://github.com/HaithamEldesouky/AssetManager/issues/316)

Docs and docstrings only: no route, no wire shape and no window behaviour
changes. Every behaviour below was exercised against a staged server by the audit
and is coherent; the text is what is wrong. Where the decision went to the text,
the reason is given.

## Finding and scope

**`docs/reference/api.md`:**

1. **`GET /transactions`** contradicts itself: "`member=` is then their name
   whatever was sent" and "a `member=` naming another Engineer is
   `not_permitted` (403)". Behaviour is the second; no `member=`, or the
   Engineer's own name, answers 200. Delete the first clause.
2. **`POST /transactions` and `POST /clients/command`** answer **201** on
   success; neither row names a success status. Add it.
3. **`POST /admin/verify` and `POST /auth/verify`** answer **401**
   `{"valid": false}` on a wrong password; the rows say only "Returns
   `{valid: bool}`". Say which status goes with which value.
4. **The admin password over plain HTTP on `POST /members`,
   `POST /members/rename` and `POST /members/delete`.** `_remote_admit`'s
   `admin_is_native` (`server.py:3179-3222`, ADR-0015) accepts it there over
   HTTP; only a capability password is refused `insecure` (403). The
   Credential-column paragraph says capability passwords are HTTPS-only and
   never says the admin password is exempt on these routes, and the
   `/members/rename` row lists `insecure (403)` without saying for which
   credential. Say both.
5. **`GET /health` `port`** is documented as "the port actually being served".
   Under IIS the process listens on `HTTP_PLATFORM_PORT` (62340 in the audit) and
   `port` answers the configured port (62339). The configured port is the right
   answer - it is the one IIS binds publicly, and the one `resolve_server_url`
   must follow - so the text changes, not the code.
6. **`POST /clients/log`** with more than 50 entries answers 200
   `{accepted: 50, dropped: 1}` (`_LOG_BATCH_MAX`, `server_log.py:137`); the row
   says "at most 50 entries" without saying the rest are dropped, not refused.
7. **`POST /clients/clear`** with `days: 0` is 400; the row states no floor.
   Name `CLEAR_AGE_MIN_DAYS` and its value.

**Client docstrings and window text:**

8. **`probe_remote_admin`** (`notifier_remote.py:125-140`) says over `http://`
   "every one of them is 403 `insecure` before the password is examined". Item
   4 is why that is false for the admin password on the Engineers door: the probe
   over HTTP opens `users` for it. Correct the docstring.
9. **The Remote Admin Unlock window** says "The admin password is never typed
   into a client." (`notifier_remote.py:336-337`), and the class docstring says
   the same (~242). The window accepts it, and ADR-0015's `admin_is_native` is
   why. Rule 7 says the admin password is changed only at the Server GUI and is
   never delegable; it does not say it is never typed into a client, and the
   Storekeeper's Admin Login is a client that asks for it. The text goes. If the
   decision should instead be that Remote Admin refuses the admin password, that
   is a behaviour change and a ticket of its own, not this one.
10. **`DashboardWindow`'s docstring** (`notifier_app.py:1056`) says the History
    table sorts by column. No heading has a command; the table is fixed newest
    first. Remove the claim, and the same claim anywhere it is made for the Remote
    Admin History or Connected Clients tables.

## Not in this ticket

- The Own Password window's stale copy (133 - same window as its fix).
- The `auth.refused` burst on a wrong Unlock (140).
- Any behaviour change for the items above.

## Coverage

None new: no behaviour changes. `tools/cascade-audit.py` holds the Credential
column against the `door(...)` lines; it must still pass.

## Cascade

- `docs/reference/apps.md`: the Remote Admin bullet (line 56) if it repeats
  items 8-10. Sequenced after 136 and before 140 for that line.
- ADR-0015 is the authority for item 4 and is not edited.

## Verification

- `ast.parse()` every edited Python file (the docstring edits).
- `py -3.12 tools/gate.py` passes; `tools/cascade-audit.py` in particular.

## Done when

Every item above reads as the server behaves.
