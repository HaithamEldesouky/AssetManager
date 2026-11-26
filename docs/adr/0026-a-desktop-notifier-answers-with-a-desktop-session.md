---
status: accepted
supersedes: 0002
---

# A desktop Notifier answers with a Desktop Session

`POST /confirm/<id>`, `POST /reject/<id>` and `GET /pending/<member>` stop being
open. A desktop Notifier sends a **Desktop Session** - a token issued to one
Engineer at logon, the mechanism ADR-0024 built for the phone - and the Asset
Server takes the actor from the token and refuses a Transaction that belongs to
another Engineer. ADR-0002 said no such credential could exist on a laptop; that
was true of a shared secret shipped in every package, and is not true of a token
one Engineer's logon earns on one machine. Someone else on the network holds
nothing that opens these three routes.

## What is decided

- **The credential is a session, not the Client identity.** A Client's
  `client_id` names an installation, travels in plaintext on the open Check-in
  and can be registered by anyone (ADR-0005); it cannot carry authority. It is
  recorded on the session only so the Admin can see which Client holds one.
- **One table.** `mobile_sessions` gains `origin` (`mobile` or `desktop`) and
  `client_id`, so ADR-0024's endings - the Engineer's Own Password changing, an
  Admin setting a Temporary Own Password, the Engineer being removed, the Admin
  revoking - end both kinds through the one function that already does it.
- **A Desktop Session does not expire from disuse.** Desktop logon already lasts
  until Log off, and a laptop shut for a fortnight must not come back signed out.
  It ends on Log off and on every ending above. An Engineer who changes their own
  password from the desktop gets a new token in the same reply and is not logged
  off by their own act.
- **Issued by `POST /auth/session`**, from the Engineer's name and Own Password or
  the admin password, with the Client's `client_id`; ended by `POST /auth/logout`.
  Not by `POST /auth/verify`, which unlocks Settings and stays that. A Temporary
  Own Password is replaced first, as ADR-0009 has it; the session is issued for
  the new one. The admin password still logs a laptop on as any Engineer - it is
  how an Engineer with no Own Password is logged on at all - and the System Log
  records that it was the admin password that opened the session. The Engineer
  is still the actor on every Confirm and Reject it makes.
- **On the laptop the token is encrypted with DPAPI**, current-user scope, in a
  file of its own beside `config.json`. `config.json` sits in the install folder
  where another local account may read it; that is the weakness ADR-0002 named,
  and it is not repeated.
- **On the wire** it is `Authorization: Bearer`, as on the phone. Origin stays
  `desktop`.

## The rollout

Every desktop Notifier in the field must move, and an older one must keep
working while it does (`CLAUDE.md`, Cascade). So the three routes accept both
forms until the Admin says otherwise:

- A server setting, **Require a Desktop Session**, off by default, set in Server
  Settings behind the admin password or the Server Settings Capability Password.
  Off, a request with no token is served as before; a request with a token is
  checked, and a bad one is refused rather than served as open.
- The Admin switches it on when Connected Clients shows every Notifier holding a
  Desktop Session. Switching on names how many Notifiers checked in within the
  last 14 days without one, and asks first.
- The server never issues a token to a request that carries no credential, even
  with the setting off. A token handed out for nothing would let anyone collect
  one per Engineer before the switch, and keep using them after.
- An updated Notifier asks the Engineer to log on once, and only where
  `POST /auth/session` exists; an older server answers 404 and the Notifier sends
  the open form, as today. An Engineer with no Own Password needs the Admin at
  the laptop for that logon, so the Admin sets Temporary Own Passwords before the
  update is published.
- A refused Confirm or Reject (`401`, `session_required`) is kept as a held write
  (ADR-0018), the logon window opens, and the write is replayed after it.
- Once the field has moved, a later change removes the setting and the open form.
- #298 removed it: the three routes always refuse a request with no token, and
  so does `GET /transactions` with neither a token nor a password.

## What stays open, and why

The Storekeeper has no credential (`CONTEXT.md`, Storekeeper), so the routes it
shares stay open: `POST /transactions`, `GET /transactions`, `/export` and
`/stats`. The Lookup Sheet still stands in front of the create. The cost is that
anyone who reaches the port can still read every Engineer's history; the
Permission to see every Engineer's history is enforced in the client alone.
Closing those needs a Storekeeper credential, which is a design of its own.
ADR-0027 is that design: a Storekeeper Session the Admin opens at the store
machine.

## Considered options

- **The Client identity as the credential.** Rejected above: it identifies a
  machine to anyone who asks and proves nothing.
- **Refuse below a version number.** Rejected: the version is what the caller
  says about itself, and a laptop that updated late would stop working with no
  one having decided it should.
- **Close the routes in one release.** Rejected: every Notifier that had not yet
  updated would fail to Confirm the moment the server did.
- **Issue a token to any Notifier that asks while the setting is off**, so no
  one logs on again. Rejected: see the rollout.
