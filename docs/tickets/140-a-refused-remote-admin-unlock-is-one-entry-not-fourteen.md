# 140 - A refused Remote Admin Unlock is one entry, not fourteen

**Type:** bug - **Depends on:** 139 (#316) (cascade lines only: `probe_remote_admin`'s docstring and the Remote Admin bullet of `docs/reference/apps.md`) - **Found by:** the 2026-10-19 audit, section 3.2 - **Issue:** [#317](https://github.com/HaithamEldesouky/AssetManager/issues/317) - **Needs:** a decision (see Options)

## Finding

A wrong password at the Remote Admin Unlock writes **14** `auth.refused` rows at
`warn`; a valid capability password writes **12**, beside the `remote.action`
entries the probe already documents. With a Notification Rule on `warn`, every
Unlock click is a burst of mail.

The cause is the probe's design. `probe_remote_admin` (`notifier_remote.py:125`)
knocks on each door with a body it will refuse, because there is deliberately no
endpoint that answers "what does this password open?" - a route naming
capabilities would read the delegation map over the wire, and a server check
asserts that no route does. Its docstring states the `remote.action` cost per
door and says nothing about the refusals.

## Options

The probe's rule is a decision already made; which of these fits it is for the
Admin to choose, hence `ready-for-human`:

1. **Coalesce on the server.** Repeated `auth.refused` from one address with one
   credential kind inside a short window becomes one row with a count, and one
   mail. Fixes every burst, not just this one; touches `server_log.py`'s one
   writer.
2. **Stop the probe early.** A wrong password is refused by the first door; if
   every door's refusal is `bad_password`, the remaining knocks tell the client
   nothing. Knock the cheapest door first and stop on `bad_password`. A
   capability password that opens only a later door still has to knock on each,
   so a valid Unlock still costs one refusal per door it does not open.
3. **Document it and leave it.** Add the refusals to the docstring and to
   `docs/system-log-events.md`, and advise a Notification Rule that excludes
   `auth.refused`.

## Scope

Whichever option is chosen, plus the docstring stating the real cost of an
Unlock, right and wrong.

## Coverage

The chosen option's count: a wrong Unlock against a staged server writes the
number of `auth.refused` rows the option promises, asserted in the
`remote_admin` client group or the `system_log` server group.

## Cascade

- `auth.refused`'s row in `docs/system-log-events.md`, and its phrase in
  `EVENT_SENTENCES` in `server_log.py` if option 1 changes the sentence.
- `docs/reference/apps.md`: the Remote Admin bullet (line 56) if it states the
  Unlock's cost. Sequenced after 139 for that line.

## Verification

- `ast.parse()` every edited Python file.
- Against a running server: a wrong Unlock, then read the System Log count.
- `py -3.12 tools/gate.py` passes.

## Done when

A wrong Unlock costs the System Log, and the Admin's mailbox, what the chosen
option says it costs, and the docstring says the same.
