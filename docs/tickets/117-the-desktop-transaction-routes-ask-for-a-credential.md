# 117 - The desktop transaction routes ask for a credential

**Type:** feature (security) · **Depends on:** none · **Issue:** [#293](https://github.com/HaithamEldesouky/AssetManager/issues/293) ·
**Status:** designed - ADR-0026, built by 118-122

Filed beside the Mobile Notifier (106-116), not part of it, and blocking none
of it (ADR-0024's last paragraph).

## Finding

`POST /confirm/<id>`, `POST /reject/<id>`, `GET /pending/<member>`,
`GET /transactions` and `POST /transactions` accept any request that reaches the
port (ADR-0002). The desktop Notifier checks the Own Password once at sign-in
through `POST /auth/verify` and then sends nothing. Anyone on the network can
Confirm any Engineer's Transaction. The Mobile Notifier's routes (110) close
this for the phone only.

## Open questions

- Which credential the desktop sends: a session like ADR-0024's, or the
  installation's Client identity, or both.
- Engineers with no Own Password, whom the desktop asks for nothing today.
- The rollout: every desktop Notifier in the field must move, and an older one
  must keep working mid-rollout (`CLAUDE.md` Cascade) - so the server likely
  accepts both for a release before refusing the open form.
- ADR-0002 is superseded by whatever is decided.

## Done when

A design is agreed (grill it), ADR-0002 is superseded by a new ADR, and the
build is split into its own tickets.

## Outcome

Grilled 2026-10-06. ADR-0026 supersedes ADR-0002: the desktop Notifier sends a
Desktop Session on `/confirm`, `/reject` and `/pending`, and the Admin switches
off the open form once the field has moved. The build is 118 (server), 119
(Notifier), 120 (the setting and the console) and 122 (removing the open form).
The Storekeeper's routes stay open and are 121, which needs its own design.
