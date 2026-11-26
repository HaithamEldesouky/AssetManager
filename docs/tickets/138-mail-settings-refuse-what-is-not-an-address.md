# 138 - Mail settings refuse what is not an address

**Type:** bug - **Depends on:** 137 (#314) (cascade lines only: the `/admin/mail` and `/admin/notify_rules` rows of `docs/reference/api.md`) - **Found by:** the 2026-10-19 audit, section 3.2 - **Issue:** [#315](https://github.com/HaithamEldesouky/AssetManager/issues/315)

## Finding

From the Remote Admin Mail panel, and through the same server functions the
console's Mail Settings and Notification Rules call (`server_mail.py`):

- "Sends as" accepts `not-an-address`.
- A Notification Rule accepts the recipient `nobody`.
- Clear Password with nothing stored reports that the stored password was
  removed.

The first two are saved and fail only when a mail is sent, which is a send that
never waits (`server_mail.py`) - so the failure is a System Log row nobody is
looking at.

## Scope

- In `server_mail.py`, where both doors save: "Sends as" and every rule recipient
  must look like an address (one `@`, something either side, no spaces). A value
  that does not is refused 400 with a `code` (`bad_address`) naming the value.
  Nothing stricter: the SMTP server is the authority on what it delivers.
- Clear Password with nothing stored answers that there was nothing to clear,
  and writes no "removed" System Log entry.
- The console windows (`gui_mail.py`) and the Remote Admin Mail panel show the
  server's sentence, which they already do for other refusals; check they do.

## Coverage

Server checks (`mail` group): `not-an-address` and `nobody` are refused at both
doors; a valid address saves; Clear with nothing stored says so and logs nothing.

## Cascade

- `docs/reference/api.md`: the `/admin/mail` and `/admin/notify_rules` rows name
  `bad_address`.
- If Clear's System Log event changes, its row in `docs/system-log-events.md` and
  its phrase in `EVENT_SENTENCES` in `server_log.py`.

## Verification

- `ast.parse()` every edited Python file.
- Against a running server: `POST /admin/mail` with `not-an-address` is 400
  `bad_address`.
- `py -3.12 tools/gate.py` passes.

## Done when

The mail settings hold only addresses, and Clear says what it did.
