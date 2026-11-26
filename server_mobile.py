"""
Asset Manager - the Mobile Session.

What an Engineer's phone holds in place of a password: a token the Asset
Server issued at sign-in and checks on every request after it (ADR-0024). The
sign-in (`login`), the check (`authenticate`), the replacement of an Own
Password from the phone (`change_password`), the end of one session
(`logout`) and the end of every session an Engineer holds (`end_sessions`),
over the one table `mobile_sessions`; and what a signed-in phone reads of the
`transactions` table (`pending`, `history`, `owns`, #286).

**The `/mobile/v1/*` routes are not here.** They stay in `server.py` and call
in, the shape #226 gave the `/clients*` routes, which is what keeps `@app`,
`@door` and `jsonify` out of this file. What a route owns is the transport
rule (HTTPS only) and the wording of the header it reads the token from; what
this module owns is what that credential means. Every function below returns
`(payload, status)` the way `_set_member_password` does, so a route renders a
refusal it did not have to word itself.

**The token is never stored.** It is 32 random bytes, handed back once at
sign-in, and the table holds its SHA-256. A plain hash is enough here where
ADR-0008's salted PBKDF2 is not: that is for a password a person chose, which
can be guessed; this is 256 bits a machine chose, which cannot, and it is
looked up by its hash on every request.

**A session is bound to the Engineer's id**, not their name, so a Rename does
not end it (ADR-0016). It lasts one day from its last use and every
authenticated request slides that. It ends by being deleted: the System Log is
the record that it existed, and a revoked flag would be a second copy of what
the absence of the row already says.

**A Transaction crosses the wire by an explicit field list** (`ROW_FIELDS`),
never as the row: a column added to `transactions` later must not appear on a
route a phone in the field cannot be updated for (ADR-0023). The reads are an
Engineer's **own** - their name, matched the way the desktop matches it - and
a row that is another Engineer's is answered as one that does not exist.

**The lock-out is in memory.** Five failed sign-ins for one Engineer within 15
minutes refuse that Engineer for 15 minutes - per Engineer and not per
address, every phone sharing the NAT gateway's (ADR-0005). A restart clearing
it is accepted by ADR-0024: it is a brake on guessing, not a record.

**A Desktop Session is the same row with `origin = 'desktop'`** (ADR-0026):
issued by `desktop_login` to an Engineer logging on at a desktop Notifier,
from their Own Password or the admin password, and recording the Client's
`client_id` for the Admin to read and nothing more - the id proves nothing.
It shares the lock-out and every ending above, and differs in one thing: it
never expires from disuse, desktop logon lasting until Log off. A token opens
only routes of its own origin, so a phone's cannot answer for a laptop and a
laptop's cannot be slid into a phone's day.

**A Storekeeper Session is the same row with `origin = 'storekeeper'`**
(ADR-0027): issued by `storekeeper_login` to the store machine, from the admin
password alone, and belonging to no Engineer - the Storekeeper is not a
`team_members` row, so `member_id` is 0, which no Engineer's id is. That is
what keeps every Engineer ending away from it: each one deletes by
`member_id`. One is held at a time, opening another ends the one before, and
it never expires from disuse; `end_storekeeper_session` is the Admin's
revocation.

`clock` is the one source of time here and is a plain attribute so a check
can hold it still and move it.

Headless-safe and flask-free: `server.py` imports this at module level. It
opens no database of its own - `get_db`, `_log_event`, the Engineer reader,
the two password functions and the admin password check come over `bind()`,
for the reason `server_cert.py`'s docstring gives. Since #319 `_log_event`
and the Engineer reader are imported from `server_log` and
`register_engineers` instead, siblings rather than the program.
"""

import hashlib
import math
import secrets
import threading
from datetime import datetime, timedelta

# Siblings' names, imported from the modules that define them since #319
# rather than handed over by server.py, which only imported them to pass them
# on. This is the direction of the register_engineers/server_mobile pair that
# is a plain import; `register_engineers` keeps being handed `end_sessions`
# through its bind(), so neither imports the other at load.
from register_engineers import _member_row
from server_log import _log_event

# Handed over by server.py's bind() below, before anything here is called.
get_db = None
hash_password = None
password_matches = None
admin_password_ok = None
PASSWORD_MIN = None

#: One day from last use, slid by every authenticated request (ADR-0024).
SESSION_TTL = timedelta(days=1)
#: Five failures inside the window lock the Engineer out for the lock period.
LOCK_FAILURES = 5
LOCK_WINDOW = timedelta(minutes=15)
LOCK_PERIOD = timedelta(minutes=15)

#: The one clock. A check replaces it; nothing else should.
clock = datetime.now

_state_lock = threading.Lock()
_failures = {}          # Engineer id -> [datetime of each recent failure]
_locked_until = {}      # Engineer id -> datetime the lock ends


def bind(*, get_db, hash_password, password_matches, admin_password_ok,
         password_min):
    """Give this module everything it reads out of server.py. Called once.

    Keyword-only and exhaustive, the contract every `bind()` here carries.
    """
    globals()["get_db"] = get_db
    global PASSWORD_MIN
    globals()["hash_password"] = hash_password
    globals()["password_matches"] = password_matches
    globals()["admin_password_ok"] = admin_password_ok
    PASSWORD_MIN = password_min


#: What one Transaction is on the mobile wire, in this order: Asset Number and
#: Serial Number first (rules 3-4). Every key is always present and a string
#: or int, so a phone never has to ask whether one is there.
ROW_FIELDS = ("asset_number", "serial_number", "id", "asset_type",
              "asset_model", "direction", "timestamp", "state", "decided_at",
              "reason", "origin", "notes", "storekeeper")
#: The values `state` takes, and what `GET history?state=` accepts.
STATES = ("pending", "confirmed", "rejected", "cancelled")
HISTORY_DAYS = 90
PAGE_SIZE = 50

_STATE_SQL = {
    "pending": "confirmed=0 AND rejected=0 AND cancelled=0",
    "confirmed": "confirmed=1 AND cancelled=0",
    "rejected": "rejected=1 AND cancelled=0",
    "cancelled": "cancelled=1",
}


def _hash_token(token):
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def _refuse(error, code, status, **extra):
    out = {"error": error, "code": code}
    out.update(extra)
    return out, status


def _locked_for(member_id):
    """Seconds left of this Engineer's lock-out, or 0."""
    with _state_lock:
        until = _locked_until.get(member_id)
        if until is None:
            return 0
        left = (until - clock()).total_seconds()
        if left <= 0:
            del _locked_until[member_id]
            return 0
        return int(math.ceil(left))


def _count_failure(row, address):
    """One failed password for this Engineer. Locks them on the fifth.

    Returns True where this failure is the one that locked them.
    """
    now = clock()
    with _state_lock:
        recent = [t for t in _failures.get(row["id"], [])
                  if now - t < LOCK_WINDOW]
        recent.append(now)
        locked = len(recent) >= LOCK_FAILURES
        if locked:
            _locked_until[row["id"]] = now + LOCK_PERIOD
            recent = []
        _failures[row["id"]] = recent
    if locked:
        _log_event("mobile.locked",
                   "%s, for %d minutes" % (row["name"],
                                           LOCK_PERIOD.total_seconds() // 60),
                   actor=row["name"], level="warn", address=address)
    return locked


def _clear_failures(member_id):
    with _state_lock:
        _failures.pop(member_id, None)


def _locked(row, left):
    return _refuse("Too many wrong passwords for %s. Try again in %d "
                   "minutes." % (row["name"], (left + 59) // 60),
                   "locked", 429, retry_after=left)


def _check_password(row, password, address):
    """None where `password` is this Engineer's Own Password, else the refusal.

    The admin password is not accepted: an Engineer's phone is the Engineer's,
    and `/auth/verify`'s "admin over it" has no meaning where the session that
    follows is theirs.
    """
    left = _locked_for(row["id"])
    if left:
        return _locked(row, left)
    if password_matches(password or "", row["password_hash"]):
        _clear_failures(row["id"])
        return None
    if _count_failure(row, address):
        return _locked(row, _locked_for(row["id"]))
    return _refuse("Wrong password", "bad_password", 401)


def _issue(member_id, origin, client_id="", phone_model="",
           cert_fingerprint="", temporary=False):
    """Write one session and return its token, the only time it exists."""
    now = clock()
    token = secrets.token_urlsafe(32)
    conn = get_db()
    try:
        # Idle Mobile Sessions are swept as a session is issued rather than by
        # a job of their own: nothing reads one after its day, so nothing else
        # needs to. A Desktop Session is never idle (ADR-0026).
        conn.execute("DELETE FROM mobile_sessions WHERE origin='mobile'"
                     " AND last_used_at < ?",
                     ((now - SESSION_TTL).isoformat(),))
        conn.execute(
            "INSERT INTO mobile_sessions (token_hash, member_id, phone_model,"
            " created_at, last_used_at, cert_fingerprint, temporary, origin,"
            " client_id) VALUES (?,?,?,?,?,?,?,?,?)",
            (_hash_token(token), member_id, (phone_model or "")[:80],
             now.isoformat(), now.isoformat(), (cert_fingerprint or "")[:128],
             1 if temporary else 0, origin, (client_id or "")[:80]))
        conn.commit()
    finally:
        conn.close()
    return token


def login(name, password, phone_model="", cert_fingerprint="", address=""):
    """Sign an Engineer in and issue a Mobile Session. (payload, status).

    An unknown name and a wrong password read the same, and only a known
    Engineer is counted against, so a caller guessing names cannot grow the
    lock-out table. An Engineer with no Own Password is refused before any
    password is looked at, with a code the phone turns into "ask the Admin to
    set an Own Password" (ADR-0024); that refusal is not a failed sign-in.
    """
    name = (name or "").strip()
    row = _member_row(name) if name else None
    if row is None:
        _log_event("mobile.login_failed",
                   "no Engineer named %s" % (name or "(no name)"),
                   level="warn", address=address)
        return _refuse("Wrong password", "bad_password", 401)
    if not row["password_hash"]:
        return _refuse("%s has no Own Password, so cannot sign in on a phone. "
                       "Ask the Admin to set an Own Password." % row["name"],
                       "no_password", 409)
    refusal = _check_password(row, password, address)
    if refusal:
        if refusal[1] == 401:
            _log_event("mobile.login_failed",
                       "an Own Password was wrong for %s" % row["name"],
                       actor=row["name"], level="warn", address=address)
        return refusal
    temporary = bool(row["must_change_password"])
    token = _issue(row["id"], "mobile", phone_model=phone_model,
                   cert_fingerprint=cert_fingerprint, temporary=temporary)
    _log_event("mobile.login",
               "%s%s%s" % (row["name"],
                           "  on %s" % phone_model if phone_model else "",
                           "  (temporary Own Password)" if temporary else ""),
               actor=row["name"], address=address)
    return {"token": token, "member_id": row["id"], "name": row["name"],
            "must_change_password": temporary,
            "expires_in": int(SESSION_TTL.total_seconds())}, 200


def desktop_login(name, password, client_id="", address=""):
    """Log an Engineer on at a desktop Notifier and issue a Desktop Session.
    (payload, status). ADR-0026.

    Their Own Password, or the admin password - which is how an Engineer with
    no Own Password is logged on at all. The Own Password is held to the
    phone's lock-out, one count per Engineer whichever device was guessing;
    the admin password neither counts nor is locked, so an Admin can always
    log a laptop on. A Temporary Own Password is refused with
    `must_change_password` and no session: the Notifier replaces it first
    (ADR-0009) and asks again with the new one, so a Desktop Session is never
    Temporary. Whichever password opened it, the session is the Engineer's.
    """
    name = (name or "").strip()
    row = _member_row(name) if name else None
    if row is None:
        _log_event("desktop.login_failed",
                   "no Engineer named %s" % (name or "(no name)"),
                   level="warn", address=address)
        return _refuse("Wrong password", "bad_password", 401)
    pw = password or ""
    locked = _locked_for(row["id"])
    # The Own Password first, being the ordinary case; a wrong one is counted
    # only after the admin password has been ruled out, so an Admin typing
    # theirs is never a failure against the Engineer.
    own = (bool(row["password_hash"]) and not locked
           and password_matches(pw, row["password_hash"]))
    if own:
        _clear_failures(row["id"])
        if row["must_change_password"]:
            return _refuse("Replace your temporary Own Password first, then "
                           "log on with the new one.",
                           "must_change_password", 403)
    elif not admin_password_ok(pw):
        _log_event("desktop.login_failed",
                   "a password was wrong for %s" % row["name"],
                   actor=row["name"], level="warn", address=address)
        if row["password_hash"] and not locked:
            _count_failure(row, address)
        left = _locked_for(row["id"])
        if left:
            return _locked(row, left)
        return _refuse("Wrong password", "bad_password", 401)
    token = _issue(row["id"], "desktop", client_id=client_id)
    _log_event("desktop.login",
               "%s%s%s" % (row["name"],
                           "  on %s" % client_id if client_id else "",
                           "" if own else "  (the admin password opened it)"),
               actor=row["name"] if own else "Admin", address=address)
    return {"token": token, "member": row["name"],
            "member_id": row["id"]}, 200


#: The `member_id` a Storekeeper Session carries: the column is NOT NULL and
#: SQLite cannot drop that without rebuilding the table, and no
#: `team_members.id` is 0, AUTOINCREMENT starting at 1 (ADR-0027).
NO_MEMBER = 0


def storekeeper_login(password, client_id="", address=""):
    """Open the Storekeeper Session at a store machine. (payload, status).

    The admin password and nothing else (ADR-0027): an Own Password or a
    Capability Password is `bad_password`, and so is no password at all, which
    `admin_password_ok` refuses before anything is hashed and records where it
    is wrong. Not held to the lock-out, which is per Engineer and has no
    Engineer to count against here. One at a time: the one before is deleted
    first, so a reinstall or a new store PC replaces it rather than adding to
    it.
    """
    if not admin_password_ok(password or ""):
        return _refuse("Wrong password", "bad_password", 401)
    ended = _end_storekeeper_rows()
    token = _issue(NO_MEMBER, "storekeeper", client_id=client_id)
    _log_event("storekeeper_session.opened",
               "at %s%s" % (client_id or "(no client id)",
                            "  (ended the one before)" if ended else ""),
               actor="Admin", address=address)
    return {"token": token}, 200


def _end_storekeeper_rows():
    conn = get_db()
    try:
        n = conn.execute("DELETE FROM mobile_sessions"
                         " WHERE origin='storekeeper'").rowcount
        conn.commit()
    finally:
        conn.close()
    return n


def end_storekeeper_session(actor="Admin", address=""):
    """End the Storekeeper Session, the Admin's Revoke. Returns how many
    rows it ended, 0 or 1.

    Writes `storekeeper_session.revoked` only where there was one, so a Revoke
    on a store with none says nothing.
    """
    n = _end_storekeeper_rows()
    if n:
        _log_event("storekeeper_session.revoked", "revoked by %s" % actor,
                   actor=actor, level="warn", address=address)
    return n


def renew(session):
    """A fresh Desktop Session at the Client `session` was held at. The token.

    For the Engineer who has just replaced their own Own Password from the
    desktop: that ends every session they hold, this one with it, and the
    reply hands this one back new - they are not logged off by their own act
    (ADR-0026).
    """
    return _issue(session["member_id"], "desktop",
                  client_id=session["client_id"])


def authenticate(token, temporary_ok=False, cert_fingerprint="",
                 origin="mobile"):
    """The session a token opens, or the refusal. (session, payload, status).

    `session` is a dict - `id`, `member_id`, `name` (the Engineer's name now,
    not at sign-in, and "" for a Storekeeper Session), `temporary`, `origin`
    and `client_id` - or None with the refusal beside it. An unknown, expired
    or ended token is one answer, `no_session`: the phone does the same thing
    for all three, and so is a token of another `origin`. `origin` is one
    origin or a tuple of them, for the one route more than one opens. Only a
    Mobile Session expires. A session
    issued against a Temporary Own
    Password opens only the routes that pass `temporary_ok`, which is
    `password` and `logout` and nothing else (ADR-0009 on the desktop,
    ADR-0024 here).

    A call that gets through slides the day and, where the phone says which
    certificate it verified against, records it.
    """
    if not token:
        return None, *_refuse("Sign in first.", "no_session", 401)
    origins = (origin,) if isinstance(origin, str) else tuple(origin)
    now = clock()
    conn = get_db()
    try:
        # LEFT JOIN, because a Storekeeper Session has no Engineer to join to;
        # an Engineer's session whose Engineer has gone is no session at all.
        row = conn.execute(
            "SELECT s.id, s.member_id, s.last_used_at, s.temporary, s.origin,"
            " s.client_id, m.name FROM mobile_sessions s LEFT JOIN"
            " team_members m ON m.id = s.member_id WHERE s.token_hash=?",
            (_hash_token(token),)).fetchone()
        if row is not None and (row["origin"] not in origins
                                or (row["name"] is None
                                    and row["origin"] != "storekeeper")):
            return None, *_refuse("Sign in first.", "no_session", 401)
        try:
            last = datetime.fromisoformat(row["last_used_at"]) if row else None
        except (TypeError, ValueError):
            last = None
        expired = row is not None and row["origin"] == "mobile" and (
            last is None or now - last >= SESSION_TTL)
        if row is None or expired:
            if row is not None:
                conn.execute("DELETE FROM mobile_sessions WHERE id=?",
                             (row["id"],))
                conn.commit()
            return None, *_refuse("Sign in first.", "no_session", 401)
        if row["temporary"] and not temporary_ok:
            return None, *_refuse("Replace your temporary Own Password "
                                  "first.", "password_change_required", 403)
        conn.execute("UPDATE mobile_sessions SET last_used_at=?,"
                     " cert_fingerprint=CASE WHEN ?='' THEN cert_fingerprint"
                     " ELSE ? END WHERE id=?",
                     (now.isoformat(), cert_fingerprint or "",
                      (cert_fingerprint or "")[:128], row["id"]))
        conn.commit()
    finally:
        conn.close()
    return ({"id": row["id"], "member_id": row["member_id"],
             "name": row["name"] or "", "temporary": bool(row["temporary"]),
             "origin": row["origin"], "client_id": row["client_id"] or ""},
            None, 200)


def logout(session, address=""):
    """End the one session the caller holds. (payload, status).

    `mobile.logout` or `desktop.logout`, by the session's own origin.
    """
    conn = get_db()
    try:
        conn.execute("DELETE FROM mobile_sessions WHERE id=?",
                     (session["id"],))
        conn.commit()
    finally:
        conn.close()
    # Each name written out: tools/cascade-audit.py finds an event by its
    # literal at the call, and holds it against docs/system-log-events.md.
    if session["origin"] == "desktop":
        _log_event("desktop.logout", session["name"], actor=session["name"],
                   address=address)
    else:
        _log_event("mobile.logout", session["name"], actor=session["name"],
                   address=address)
    return {"status": "ok"}, 200


def end_sessions(member_id, name, why, actor="Admin", address="",
                 session_id=None):
    """End every session this Engineer holds, Mobile and Desktop. Returns
    how many.

    The one door every ending but a logout goes through: an Own Password
    changing, an Admin setting a Temporary one, the Engineer being removed and
    the Admin's revocation from Manage Users (ticket 111). Writes
    `mobile.revoked` for both origins (ADR-0026), and only where there was
    something to end, so a password set for an Engineer who never logged on
    anywhere says nothing about sessions.

    `session_id` narrows it to that one row, still only where it is this
    Engineer's: Manage Users' Revoke beside each session (#296).
    """
    where, params = "member_id=?", (member_id,)
    if session_id is not None:
        where, params = "member_id=? AND id=?", (member_id, session_id)
    conn = get_db()
    try:
        n = conn.execute("DELETE FROM mobile_sessions WHERE " + where,
                         params).rowcount
        conn.commit()
    finally:
        conn.close()
    if n:
        _log_event("mobile.revoked", "%s: %d session(s) ended - %s"
                   % (name, n, why), actor=actor, level="warn",
                   address=address)
    return n


def change_password(session, current_password, new_password, address=""):
    """An Engineer replaces their own Own Password from their phone.

    The only route a Temporary session may call. Proves the current Own
    Password through the same lock-out sign-in is held to - a stolen token must
    not be a way round it - and then ends **every** session the Engineer holds,
    this one included, as ADR-0024 has a changed Own Password do: the phone
    signs in again with the password it has just been given.
    """
    row = _member_row(session["name"])
    if row is None or not row["password_hash"]:
        return _refuse("Sign in first.", "no_session", 401)
    refusal = _check_password(row, current_password, address)
    if refusal:
        return refusal
    new = new_password or ""
    if len(new) < PASSWORD_MIN:
        return _refuse("Password too short (min %d chars)" % PASSWORD_MIN,
                       "too_short", 400)
    conn = get_db()
    try:
        conn.execute("UPDATE team_members SET password_hash=?,"
                     " must_change_password=0 WHERE id=?",
                     (hash_password(new), row["id"]))
        conn.commit()
    finally:
        conn.close()
    _log_event("member.password_changed", "%s  (by the Engineer, on a phone)"
               % row["name"], actor=row["name"], address=address)
    end_sessions(row["id"], row["name"], "their Own Password was replaced",
                 actor=row["name"], address=address)
    return {"status": "ok"}, 200


def _wire(row):
    """One Transaction as the phone reads it. The only place a row is dumped."""
    if row["cancelled"]:
        state = "cancelled"
    elif row["rejected"]:
        state = "rejected"
    elif row["confirmed"]:
        state = "confirmed"
    else:
        state = "pending"
    out = {"asset_number": row["asset_number"] or "",
           "serial_number": row["serial_number"] or "",
           "id": row["id"], "asset_type": row["asset_type"] or "",
           "asset_model": row["asset_model"] or "",
           "direction": row["direction"], "timestamp": row["timestamp"],
           "state": state, "decided_at": row["confirmed_at"] or "",
           # Why it is Rejected, or why it was Cancelled: a Rejected row
           # cannot be cancelled, so the two never compete for the field.
           "reason": (row["cancel_reason"] if row["cancelled"]
                      else row["rejection_reason"]) or "",
           "origin": row["origin"] or "", "notes": row["notes"] or "",
           "storekeeper": row["storekeeper"] or ""}
    assert tuple(out) == ROW_FIELDS
    return out


def _own(conn, session, where, params, tail):
    """This Engineer's rows. `team_member` is a label, so NOCASE (see
    `GET /transactions`), and rows move with a Rename."""
    return conn.execute(
        "SELECT * FROM transactions WHERE team_member=? COLLATE NOCASE AND "
        + where + " " + tail, (session["name"],) + tuple(params)).fetchall()


def pending(session):
    """The session Engineer's Pending Transactions, oldest first. (payload, 200)."""
    conn = get_db()
    try:
        rows = _own(conn, session, _STATE_SQL["pending"], (),
                    "ORDER BY timestamp, id")
    finally:
        conn.close()
    return {"transactions": [_wire(r) for r in rows]}, 200


def history(session, state="", page=1):
    """The session Engineer's own Transactions of the last 90 days, newest
    first, `PAGE_SIZE` to a page, optionally of one state. (payload, status).

    Ignores the "every Engineer's history" Permission by construction: nothing
    here takes a name from the request.
    """
    if state and state not in STATES:
        return _refuse("state is one of %s." % ", ".join(STATES),
                       "bad_state", 400)
    page = page if isinstance(page, int) and page > 0 else 1
    since = (clock() - timedelta(days=HISTORY_DAYS)).isoformat()
    where = "timestamp>=?" + (" AND " + _STATE_SQL[state] if state else "")
    conn = get_db()
    try:
        total = len(_own(conn, session, where, (since,), ""))
        rows = _own(conn, session, where, (since,),
                    "ORDER BY timestamp DESC, id DESC LIMIT %d OFFSET %d"
                    % (PAGE_SIZE, (page - 1) * PAGE_SIZE))
    finally:
        conn.close()
    return {"transactions": [_wire(r) for r in rows], "page": page,
            "per_page": PAGE_SIZE, "total": total,
            "has_more": page * PAGE_SIZE < total}, 200


def owns(session, trans_id):
    """True where this Transaction names the session Engineer."""
    conn = get_db()
    try:
        return bool(_own(conn, session, "id=?", (trans_id,), ""))
    finally:
        conn.close()


NOT_FOUND = ({"error": "No such Transaction.", "code": "not_found"}, 404)
