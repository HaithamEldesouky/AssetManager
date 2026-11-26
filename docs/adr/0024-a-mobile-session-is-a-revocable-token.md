---
status: accepted
---

# A Mobile Session is a revocable token

The desktop Notifier checks an Engineer's Own Password once, at sign-in, through
`POST /auth/verify`, and then sends no credential at all: the transaction routes
are open (ADR-0002). That is tolerable on a laptop the Engineer is signed in to
on the domain. It is not on a phone, which is easier to lose, and it would make
a Mobile Notifier sign-in cosmetic.

So every `/mobile/v1` route except sign-in asks for a token, and the Asset
Server checks on every request that the Transaction asked about belongs to the
Engineer the token was issued to. Signing in takes the Engineer's name and Own
Password over HTTPS only; the phone refuses an `http://` server address.

- **An Engineer with no Own Password cannot sign in on a phone.** The desktop
  asks such an Engineer for nothing because the installation is configured as
  them; a phone has no such binding. A Temporary Own Password is accepted once
  and must be replaced on the phone before anything else is served, as ADR-0009
  has it on the desktop.
- **The token is stored server-side as a hash** and bound to the Engineer's id,
  so it survives a Rename (ADR-0016). It lasts one day from its last use, so a phone left unused overnight signs in again.
- **It ends** when the Engineer logs out, when their Own Password changes, when
  an Admin sets a Temporary Own Password, when the Engineer is removed, or when
  an Admin revokes that Engineer's Mobile Sessions from Manage Users.
- **An Engineer may hold several**, one per phone. Each records the phone's
  model, when it was last used and which certificate it last verified against,
  for the Admin to read in Manage Users.
- **Five failed sign-ins for one Engineer within 15 minutes** refuse sign-in for
  that Engineer for 15 minutes. The count is per Engineer rather than per address
  because clients reach the server through a NAT gateway (ADR-0005), behind which
  every phone has the same address.

Sign-in, failure, lock-out, logout and revocation are each a System Log event.
The Confirm and Reject a phone makes are the existing `transaction.confirmed` and
`transaction.rejected` events, now carrying the actor and Origin `mobile`.

## Considered options

- **Store the Own Password on the phone and send it on every request.**
  Rejected: a lost phone then leaks a password the Engineer may use elsewhere,
  and the only revocation is changing it.
- **Check once and send nothing, as the desktop does.** Rejected: anyone on the
  network could then use the routes without the phone at all.

ADR-0002 is unchanged by this. The desktop routes stay open; closing them is a
separate change, because every desktop Notifier in the field would have to move
with it. ADR-0026 is that change, and it reuses this one's session.
