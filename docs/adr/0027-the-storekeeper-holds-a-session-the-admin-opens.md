---
status: accepted
---

# The Storekeeper holds a session the Admin opens

`POST /transactions`, `GET /transactions`, `/export` and `/stats` stop being
open. The Storekeeper's client sends a **Storekeeper Session** - a token the
Admin opens once, at the store machine, with the admin password - and the Asset
Server answers the four routes only to it, or to the credentials named below.
Storekeeper types nothing: the Storekeeper still has no password and no logon, and
day-to-day use of the app does not change. ADR-0026 left these four routes open
because the Storekeeper had nothing to send. This ADR gives it something to send.

## What is decided

- **The Admin opens it with the admin password.** No Storekeeper password is
  created. ADR-0007 already puts the admin password in front of a Storekeeper
  install, so the Admin is at the store machine anyway, and a second password
  for one person to forget would buy nothing the token does not. A Capability
  Password does not open it.
- **It is opened in the Storekeeper app, not by the installer.** The installer
  runs elevated (`--uac-admin`). When an Admin elevates it with their own
  account, a DPAPI current-user file written there belongs to the Admin's
  Windows account and the Storekeeper's account cannot read it. So the app does
  it: on a run with no token, against an Asset Server that answers
  `POST /auth/session`, it shows "Admin required" and takes the admin password
  there. The same path serves a new install and an updated one.
- **On the store machine the token is encrypted with DPAPI**, current-user scope,
  in a file of its own beside `config.json`, as ADR-0026 has it on the laptop.
  Whoever sits at the Storekeeper's unlocked Windows session holds it. That is
  the boundary the store already had, and it is the price of no logon.
- **One at a time.** Opening a Storekeeper Session ends the one before it, so a
  reinstall or a new store PC replaces it rather than adding to it.
- **It never expires from disuse.** It ends when the Admin revokes it from
  Connected Clients, and when a new one is opened. **Changing the admin password
  does not end it**: that would take the store offline on every change, and
  whoever holds the admin password already opens everything.
- **One table.** It is a row in `mobile_sessions` with `origin = 'storekeeper'`
  and no Engineer, beside the Mobile and Desktop Sessions, checked by the same
  hash lookup. The Storekeeper is not a `team_members` row (`CONTEXT.md`,
  Storekeeper), so the row carries no Engineer id, and the Engineer endings in
  ADR-0024 never reach it.
- **Issued by `POST /auth/session`**, ADR-0026's endpoint, with
  `{"storekeeper": true, "password": <admin password>, "client_id": ...}` in
  place of an Engineer name. On the wire it is `Authorization: Bearer`.
- **A refused write is held, never dropped.** A `POST /transactions` refused
  `401 session_required` stays in the Storekeeper's offline buffer (ADR-0018),
  the app shows "Admin required", and the write is replayed once a session is
  open. The movement has already happened, and Storekeeper cannot fix this himself.

## `GET /transactions` answers by credential

The route has three callers, and they stop getting the same answer:

- **A Storekeeper Session** reads every row.
- **A Desktop Session** reads its own Engineer's rows. It reads every row only
  when that Engineer's Access Profile grants the history Permission, checked on
  the server, and a `member=` naming someone else without it is `403`. The
  Permission stops being enforced in the client alone.
- **Remote Admin** reads every row with the `manage_records` Capability Password
  or the admin password, the credential it already cancels and deletes with.

The Mobile Notifier is unchanged: it reads through `/mobile/v1`.

## The rollout

ADR-0026's shape, with a switch of its own:

- **Require a Storekeeper Session**, off by default, set in Server Settings
  behind the admin password or the Server Settings Capability Password. Off, a
  request with no token is served as before; a request with a token is checked,
  and a bad one is refused rather than served as open.
- It has its own switch rather than sharing **Require a Desktop Session**,
  because one store machine moves on a different day from four laptops, and one
  switch would make each population wait on the other.
- On, `POST /transactions`, `/export` and `/stats` refuse a request with no
  token. `GET /transactions` refuses one only once **both** switches are on,
  because a request with no token cannot be told apart as a Storekeeper's or a
  Notifier's.
- Switching on asks first, naming any Storekeeper Client that checked in within
  the last 14 days without a Storekeeper Session. Connected Clients shows, per
  Storekeeper Client, whether it holds one, with a Revoke beside it.
- The server never issues a token to a request carrying no credential, for
  ADR-0026's reason.
- Once the store has moved, a later change removes the setting and the open
  form.
- #303 removed it: the three routes always refuse a request with no token, and
  `GET /transactions` follows **Require a Desktop Session** alone until #298.
  #298 removed that switch too, and `GET /transactions` now refuses a request
  with no credential at all.

## What stays open, and why

`POST /transactions/cancel` without a password, and `POST /members` without a
`password` key (ADR-0017), stay open. So anyone who reaches the port can still
cancel a Pending Transaction inside the Storekeeper's cancel window, and create
an Engineer while `storekeeper_can_add_engineer` is on. The scope was held to
the four routes ADR-0026 named. Closing these two is the same token on two more
routes, and is a change of its own when it is wanted. `POST /assets/propose`
stays open: it writes nothing into the register, and the Admin decides each
proposal.

## Considered options

- **No credential at all, kept by decision.** Rejected: with no Storekeeper
  credential, the server cannot tell a Storekeeper's request from anyone
  else's, so a request with no token must still get every row. A server-side
  Permission check on the Desktop Session then protects nothing, because a
  caller leaves the token off.
- **A Storekeeper password sent on every request.** Rejected for ADR-0024's
  reason: the secret sits on the machine, and the only revocation is changing it.
- **A Storekeeper password that opens a session at logon.** Rejected: a second
  password and a daily logon for one person, against the same Windows-session
  boundary the Admin-opened token already has.
- **Issued by the installer.** Rejected: see the DPAPI account above.
- **A table of its own.** Rejected: one hash lookup and one revoke path already
  exist.
