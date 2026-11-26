# 111 - Manage Users lists and revokes Mobile Sessions

**Type:** feature · **Depends on:** 109 · **Issue:** [#287](https://github.com/HaithamEldesouky/AssetManager/issues/287)

Part of the Mobile Notifier (ADR-0024). Tickets 106-117.

## Finding

Phones are not Clients, so the Connected Clients window never shows them
(ADR-0023). The Admin needs one place to see which phones are signed in as an
Engineer, and to end them - including before a certificate cutover, where the
Connected Clients `Certificate` column cannot say which phone would break.

## Scope

- In Manage Users (`gui_users.py`, `manage_users`), for the selected Engineer:
  their Mobile Sessions with phone model, last used, and last certificate
  fingerprint, and a "Revoke mobile sessions" control that ends all of them.
  Behind the console's existing door; no new password prompt.
- Calls the revocation function 109 wrote, through `S.<name>` as the other
  console windows do.
- Marks a session whose fingerprint is not the staged one when a certificate is
  staged (ADR-0020), in the same words Connected Clients uses for that case.

## Coverage

Server suite: revoke from the console ends every session of that Engineer and
only that Engineer, and writes `mobile.revoked`.

## Cascade

- `docs/reference/apps.md`: the Manage Users description.

## Verification

- `ast.parse()` every edited Python file.
- Open the console, sign in with `curl` as an Engineer, see the session listed,
  revoke it, and see the next `curl` call get 401.
- `py -3.12 tools/gate.py` passes.

## Done when

The Admin can see and end every Mobile Session of an Engineer from Manage
Users.
