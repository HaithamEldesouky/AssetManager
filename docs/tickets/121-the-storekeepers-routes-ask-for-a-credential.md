# 121 - The Storekeeper's routes ask for a credential

**Type:** feature (security) · **Depends on:** none · **Issue:** [#297](https://github.com/HaithamEldesouky/AssetManager/issues/297) ·
**Status:** designed - ADR-0027, built by 123-127

Deferred out of 117's design (ADR-0026, "What stays open, and why"). Not part of
118-120 and blocked by none of them.

## Finding

`POST /transactions`, `GET /transactions`, `/export` and `/stats` stay open after
ADR-0026, because the Storekeeper has no credential to send (`CONTEXT.md`,
Storekeeper). So anyone who reaches the port can still create a Transaction
against any Engineer, behind only the Lookup Sheet check, and can read every
Engineer's history. The Permission to see every Engineer's history is enforced
in the client alone: the server answers `GET /transactions` in full to anyone.

## Open questions

- What the Storekeeper authenticates with: a Storekeeper password, a session
  like the Desktop Session issued at install or logon, or something else. Today
  the installation is how it is known.
- Whether `GET /transactions` splits: the Storekeeper's full read behind its
  credential, and the Notifier's own-history read behind the Desktop Session
  with the history Permission checked on the server.
- The Remote Admin surface's read of `GET /transactions` (`notifier_remote.py`).
- The rollout, on the same shape as ADR-0026's setting.

## Done when

A design is agreed, an ADR records it, and the build is split into tickets.

## Outcome

Grilled 2026-10-06, recorded as ADR-0027. The Storekeeper sends a Storekeeper
Session the Admin opens once at the store machine with the admin password;
Storekeeper types nothing. Scope held to the four routes: `POST /transactions/cancel`
without a password and `POST /members` create-only stay open, as ADR-0027 says.
`GET /transactions` answers by credential. Its own switch, Require a Storekeeper
Session. Built by 123-127.
