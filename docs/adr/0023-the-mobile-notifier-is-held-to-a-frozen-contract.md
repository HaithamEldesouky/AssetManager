---
status: accepted
---

# The Mobile Notifier is held to a frozen contract

The Mobile Notifier is an Android app an Engineer installs once and is never
updated by the Asset Server. Every desktop Client follows the server release by
release - it Checks in, collects Commands and applies updates through
`client_update.py` - and so may be changed in step with the server. A phone
cannot: there is no update channel to it (ADR-0025), and asking every Engineer
to reinstall an APK whenever the server changes is the failure this decision is
standing in front of.

So the Mobile Notifier talks only to its own routes, under `/mobile/v1/`, and
those routes are a contract rather than an implementation:

- A `/mobile/v1` route may gain a response field. It may never rename or remove
  one, change a field's type, or start requiring a request field it did not
  require before.
- A check in `tools/server_checks` pins the request and response shape of every
  `/mobile/v1` route. A server change that breaks the shape fails the gate, which
  is what makes the promise more than a comment.
- A change that genuinely cannot be additive goes under `/mobile/v2`, and v1 goes
  on being served until no phone is using it.
- The app ignores fields it does not know, and shows a Transaction state it does
  not know as the raw value rather than failing.

The Mobile Notifier is **not a Client**. It never Checks in and never collects a
Command, so `/clients/checkin`, the Command queue and the update path are not
reachable from it, and the Connected Clients window does not list phones. What
an Admin sees of a phone is its Mobile Sessions in Manage Users (ADR-0024) and
its acts in the System Log, each carrying Origin `mobile`.

Certificate rotation (ADR-0020) reaches desktops by queueing `trust_cert` to
every Client. A phone gets no Command, so it asks for itself: each poll fetches
`GET /mobile/v1/cert/next` through its pinned connection and appends what it
gets to its trust bundle, exactly as a desktop does once told to. The phone has
its own `/mobile/v1/cert` and `/mobile/v1/cert/next` rather than the desktop's
`GET /cert` and `GET /cert/next`, so that they fall under the frozen contract
too; they serve the same files. First contact pins on use
and a person compares the fingerprint, as ADR-0010 has it for desktops. A phone
that was switched off for the whole rotation window re-pairs from its sign-in
screen. Manage Users shows the certificate fingerprint each Mobile Session last
used, because the Connected Clients `Certificate` column cannot answer "which
phone would break at cutover".

## Considered options

- **Reuse the desktop routes** (`/pending`, `/confirm`, `/reject`,
  `/transactions`). Rejected: they are open (ADR-0002) and free to change with
  the desktop Notifier, which is the opposite of what a phone that never updates
  needs.
- **Make the phone a Client.** Rejected: it would expose check-in and the
  Command queue to a device that can collect no Command it could act on, and
  would tie the phone to a lifecycle built around in-place updates.
- **A web page served by the Asset Server.** Rejected: it adds a UI surface to
  the server and still needs certificate trust on the phone.
