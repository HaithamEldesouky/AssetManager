r"""The Mobile Session - an Engineer's phone signs in (#285, ADR-0023, ADR-0024).

One of the check groups #221 split tools/server-checks.py into. The entry
point imports this module and runs every check_* function in it; what they
read - the staged server, the sources, ok()/bad()/eq() - comes from
server_checks.stage, which builds the one staging tree at import.

**The first check here is the contract check ADR-0023 promises**, and the
tickets after this one extend it (#286 added the six Transaction and
certificate routes): it pins the request and response field names
and types of every `/mobile/v1` route, so a server change that renames one fails
the gate rather than every phone in the field. The rest drive the sessions
through the routes the way a phone does, over HTTPS - the test client is told
the scheme with `base_url`, which is what `request.is_secure` reads.

The lock-out is in memory and `server_mobile.clock` is the one clock, so each
check that moves either puts both back in a `finally`: this group's state is
module-level and a check that leaked it would fail somebody else's sign-in.
"""
import hashlib
import io
import os
import sqlite3
from datetime import datetime, timedelta

from server_checks.stage import (DS, SK, M, R, _log_rows, bad, eq, fresh_db, head, ok,
                                 read_server_cfg, stored_form,
                                 write_server_cfg)

HTTPS = "https://asset-server:8081"
T0 = datetime(2026, 10, 5, 9, 0, 0)


class _Clock:
    """A clock a check holds still and moves."""

    def __init__(self, now=T0):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, **kw):
        self.now += timedelta(**kw)


def _fresh():
    """A database, the admin password, and the lock-out and clock reset."""
    db = fresh_db()
    M.ADMIN_CFG = {"password_hash": stored_form("admin"), "first_run": False,
                   "capability_hashes": {}}
    M.server_mobile._failures.clear()
    M.server_mobile._locked_until.clear()
    return db, M.app.test_client()


def _restore(clock_was):
    M.server_mobile.clock = clock_was
    M.server_mobile._failures.clear()
    M.server_mobile._locked_until.clear()


def _engineer(c, db, name, password, temporary=False):
    """Give `name` an Own Password. An Admin sets it, so it starts Temporary."""
    r = c.post("/members", json={"password": "admin", "name": name,
                                 "member_password": password})
    assert r.status_code == 200, r.get_json()
    if not temporary:
        conn = sqlite3.connect(db)
        conn.execute("UPDATE team_members SET must_change_password=0"
                     " WHERE name=?", (name,))
        conn.commit()
        conn.close()


def _login(c, name, password, https=True, **extra):
    body = {"name": name, "password": password}
    body.update(extra)
    kw = {"base_url": HTTPS} if https else {}
    return c.post("/mobile/v1/login", json=body, **kw)


def _post(c, path, token, body=None, https=True, headers=None):
    h = {"Authorization": "Bearer %s" % token} if token else {}
    h.update(headers or {})
    kw = {"base_url": HTTPS} if https else {}
    return c.post(path, json=body, headers=h, **kw)


def _sessions(db):
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute("SELECT * FROM mobile_sessions")]
    conn.close()
    return rows


def _get(c, path, token, https=True, headers=None):
    h = {"Authorization": "Bearer %s" % token} if token else {}
    h.update(headers or {})
    kw = {"base_url": HTTPS} if https else {}
    return c.get(path, headers=h, **kw)


def _txn(db, member, asset, ago_days=0, **cols):
    """Insert one Transaction straight into the table, `ago_days` old."""
    row = {"asset_type": "Laptop", "team_member": member,
           "direction": "Out Store", "asset_number": asset,
           "timestamp": (T0 - timedelta(days=ago_days)).isoformat()}
    row.update(cols)
    conn = sqlite3.connect(db)
    cur = conn.execute("INSERT INTO transactions (%s) VALUES (%s)"
                       % (",".join(row), ",".join("?" * len(row))),
                       tuple(row.values()))
    conn.commit()
    tid = cur.lastrowid
    conn.close()
    return tid


def _txn_row(db, tid):
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    got = dict(conn.execute("SELECT * FROM transactions WHERE id=?",
                            (tid,)).fetchone())
    conn.close()
    return got


def _member_id(db, name):
    conn = sqlite3.connect(db)
    got = conn.execute("SELECT id FROM team_members WHERE name=?",
                       (name,)).fetchone()[0]
    conn.close()
    return got


# ── the contract (ADR-0023) ──────────────────────────────────────────────────

def _shape(label, got, want):
    """`got` has exactly the keys `want` names, each of the type it names.

    Exactly, because a field a route gained is allowed and a field it lost is
    not: the pin is a **floor** on the names and a ceiling on the types, and a
    new field is written into the table here on purpose, in the same commit
    that adds it, which is what makes adding one a decision rather than an
    accident.
    """
    if sorted(got) != sorted(want):
        bad("%s: fields are %s, the contract is %s"
            % (label, sorted(got), sorted(want)))
        return
    wrong = [k for k, t in want.items()
             if not isinstance(got[k], t) or (t is int
                                              and isinstance(got[k], bool))]
    if wrong:
        bad("%s: %s changed type - %s"
            % (label, ", ".join(wrong),
               {k: type(got[k]).__name__ for k in wrong}))
    else:
        ok("%s: %s" % (label, sorted(got)))


def check_the_mobile_contract_is_pinned():
    """Every `/mobile/v1` route, request and response, by name and by type.

    The routes are enumerated off the url map so a fourth one added without a
    line here fails this check rather than escaping it. A request field a route
    **requires** is pinned by sending only what is listed: a phone built today
    sends exactly this and must go on being served. Optional request fields are
    pinned by being sent and being accepted.
    """
    head("the /mobile/v1 contract")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        routes = sorted(r.rule for r in M.app.url_map.iter_rules()
                        if r.rule.startswith("/mobile/v1"))
        eq("the routes there are", routes,
           ["/mobile/v1/cert", "/mobile/v1/cert/next",
            "/mobile/v1/confirm/<int:trans_id>", "/mobile/v1/history",
            "/mobile/v1/login", "/mobile/v1/logout", "/mobile/v1/password",
            "/mobile/v1/pending", "/mobile/v1/reject/<int:trans_id>"])
        eq("each route's methods",
           {r.rule: sorted(r.methods - {"HEAD", "OPTIONS"})
            for r in M.app.url_map.iter_rules()
            if r.rule.startswith("/mobile/v1")},
           {"/mobile/v1/cert": ["GET"], "/mobile/v1/cert/next": ["GET"],
            "/mobile/v1/confirm/<int:trans_id>": ["POST"],
            "/mobile/v1/history": ["GET"], "/mobile/v1/login": ["POST"],
            "/mobile/v1/logout": ["POST"], "/mobile/v1/password": ["POST"],
            "/mobile/v1/pending": ["GET"],
            "/mobile/v1/reject/<int:trans_id>": ["POST"]})
        for view in ("mobile_pending", "mobile_confirm", "mobile_reject",
                     "mobile_history"):
            eq("%s declares the token door" % view,
               M.ROUTE_DOORS[view][0], M.DOOR_MOBILE)
        for view in ("mobile_cert", "mobile_cert_next"):
            eq("%s declares the open door" % view,
               M.ROUTE_DOORS[view][0], M.DOOR_OPEN)
        eq("login declares the phone sign-in door",
           M.ROUTE_DOORS["mobile_login"][0], M.DOOR_SIGNIN)
        eq("logout declares the token door",
           M.ROUTE_DOORS["mobile_logout"][0], M.DOOR_MOBILE)
        eq("password declares the token door",
           M.ROUTE_DOORS["mobile_password"][0], M.DOOR_MOBILE)

        _engineer(c, db, "Brian Dawson", "amrpw1")
        err = {"error": str, "code": str}

        # login: name and password alone are enough; the rest is optional.
        r = _login(c, "Brian Dawson", "amrpw1")
        eq("login with name and password alone", r.status_code, 200)
        _shape("login 200", r.get_json(),
               {"token": str, "member_id": int, "name": str,
                "must_change_password": bool, "expires_in": int})
        eq("  expires_in is a day, in seconds", r.get_json()["expires_in"],
           86400)
        eq("  name is the Engineer's own spelling", r.get_json()["name"],
           "Brian Dawson")
        r = _login(c, "Brian Dawson", "amrpw1", phone_model="Pixel 8",
                   cert_fingerprint="AB:CD")
        eq("login accepts phone_model and cert_fingerprint", r.status_code,
           200)
        token = r.get_json()["token"]
        eq("  and keeps them", [(s["phone_model"], s["cert_fingerprint"])
                                for s in _sessions(db)][-1],
           ("Pixel 8", "AB:CD"))

        _shape("login 401", _login(c, "Brian Dawson", "wrong").get_json(), err)
        _shape("login 403 insecure",
               _login(c, "Brian Dawson", "amrpw1", https=False).get_json(), err)
        _shape("login with a body that is not an object",
               c.post("/mobile/v1/login", data="[]", base_url=HTTPS,
                      content_type="application/json").get_json(), err)
        eq("  which is the same bad_password",
           c.post("/mobile/v1/login", data="[]", base_url=HTTPS,
                  content_type="application/json").get_json()["code"],
           "bad_password")
        _engineer(c, db, "Carol Evans", "mahpw", temporary=False)
        c.post("/members", json={"password": "admin", "name": "Carol Evans",
                                 "member_password": ""})
        r = _login(c, "Carol Evans", "mahpw")
        _shape("login 409 no_password", r.get_json(), err)
        eq("  its status and code", (r.status_code, r.get_json()["code"]),
           (409, "no_password"))

        # a token route with no token.
        r = _post(c, "/mobile/v1/logout", None)
        _shape("logout 401", r.get_json(), err)
        eq("  no_session", (r.status_code, r.get_json()["code"]),
           (401, "no_session"))

        # password: exactly the two fields, and the answer.
        r = _post(c, "/mobile/v1/password", token,
                  {"current_password": "wrong", "new_password": "newpw1"})
        _shape("password 401", r.get_json(), err)
        r = _post(c, "/mobile/v1/password", token,
                  {"current_password": "amrpw1", "new_password": "x"})
        _shape("password 400", r.get_json(), err)
        eq("  too_short", (r.status_code, r.get_json()["code"]),
           (400, "too_short"))
        r = _post(c, "/mobile/v1/password", token,
                  {"current_password": "amrpw1", "new_password": "newpw1"})
        eq("password with the two fields alone", r.status_code, 200)
        _shape("password 200", r.get_json(), {"status": str})
        eq("  status", r.get_json()["status"], "ok")

        # logout: no body at all, and the answer.
        token = _login(c, "Brian Dawson", "newpw1").get_json()["token"]
        r = _post(c, "/mobile/v1/logout", token)
        eq("logout with no body", r.status_code, 200)
        _shape("logout 200", r.get_json(), {"status": str})
        eq("  status", r.get_json()["status"], "ok")

        # locked: the one answer with a field of its own.
        for _ in range(5):
            r = _login(c, "Brian Dawson", "wrong")
        eq("the fifth wrong password", r.status_code, 429)
        _shape("login 429", r.get_json(),
               {"error": str, "code": str, "retry_after": int})
        eq("  locked", r.get_json()["code"], "locked")

        # the Transaction routes (#286): the row, and every answer's shape.
        row_types = {"asset_number": str, "serial_number": str, "id": int,
                     "asset_type": str, "asset_model": str, "direction": str,
                     "timestamp": str, "state": str, "decided_at": str,
                     "reason": str, "origin": str, "notes": str,
                     "storekeeper": str}
        _engineer(c, db, "Alice Carter", "haipw1")
        token = _login(c, "Alice Carter", "haipw1").get_json()["token"]
        a = _txn(db, "Alice Carter", "A-1", serial_number="S-1")
        b = _txn(db, "Alice Carter", "A-2")
        r = _get(c, "/mobile/v1/pending", token)
        eq("pending", r.status_code, 200)
        _shape("pending 200", r.get_json(), {"transactions": list})
        rows = r.get_json()["transactions"]
        eq("  a row has exactly the pinned fields, each of its type",
           [sorted(x) == sorted(row_types)
            and all(isinstance(x[k], t) for k, t in row_types.items())
            for x in rows], [True, True])
        eq("  Asset Number and Serial Number come first on the wire",
           list(rows[0])[:2], ["asset_number", "serial_number"])
        r = _get(c, "/mobile/v1/history", token)
        eq("history with no query", r.status_code, 200)
        _shape("history 200", r.get_json(),
               {"transactions": list, "page": int, "per_page": int,
                "total": int, "has_more": bool})
        eq("  its row is the pending row", list(r.get_json()
           ["transactions"][0]), list(row_types))
        _shape("history 400", _get(c, "/mobile/v1/history?state=x",
                                   token).get_json(), err)
        eq("  bad_state", _get(c, "/mobile/v1/history?state=x",
                               token).get_json()["code"], "bad_state")
        r = _post(c, "/mobile/v1/confirm/%d" % a, token)
        eq("confirm with no body", r.status_code, 200)
        _shape("confirm 200", r.get_json(), {"status": str})
        eq("  status", r.get_json()["status"], "confirmed")
        r = _post(c, "/mobile/v1/confirm/%d" % a, token)
        _shape("confirm 409", r.get_json(), err)
        eq("  not_pending", (r.status_code, r.get_json()["code"]),
           (409, "not_pending"))
        r = _post(c, "/mobile/v1/confirm/99999", token)
        _shape("confirm 404", r.get_json(), err)
        eq("  not_found", (r.status_code, r.get_json()["code"]),
           (404, "not_found"))
        r = _post(c, "/mobile/v1/reject/%d" % b, token, {})
        _shape("reject 400", r.get_json(), err)
        eq("  reason_required", (r.status_code, r.get_json()["code"]),
           (400, "reason_required"))
        r = _post(c, "/mobile/v1/reject/%d" % b, token, {"reason": "not mine"})
        eq("reject with the one field", r.status_code, 200)
        _shape("reject 200", r.get_json(), {"status": str})
        eq("  status", r.get_json()["status"], "rejected")
        for path in ("/mobile/v1/cert", "/mobile/v1/cert/next"):
            r = c.get(path, base_url=HTTPS)
            eq("%s needs no token" % path, r.status_code in (200, 404), True)
        for path in ("/mobile/v1/pending", "/mobile/v1/history"):
            r = _get(c, path, None)
            eq("%s with no token" % path,
               (r.status_code, r.get_json()["code"]), (401, "no_session"))
    finally:
        _restore(clock_was)


# ── sign-in ──────────────────────────────────────────────────────────────────

def check_an_engineer_signs_in_and_the_token_is_not_stored():
    """A session is issued, shown once, and kept only as a hash."""
    head("sign-in")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        r = _login(c, "Brian Dawson", "amrpw1", phone_model="Pixel 8")
        eq("sign-in is accepted", r.status_code, 200)
        got = r.get_json()
        eq("  not Temporary", got["must_change_password"], False)
        eq("  bound to the Engineer's id", got["member_id"],
           _member_id(db, "Brian Dawson"))
        token = got["token"]
        # 32 bytes in url-safe base64 is 43 characters.
        eq("  the token is at least 32 bytes", len(token) >= 43, True)
        rows = _sessions(db)
        eq("  one session row", len(rows), 1)
        eq("  holding the SHA-256 of the token",
           rows[0]["token_hash"], hashlib.sha256(token.encode()).hexdigest())
        eq("  and the token appears in no column of any row",
           any(token in str(v) for row in rows for v in row.values()), False)
        raw = io.open(db, "rb").read()
        eq("  nor anywhere in the database file", token.encode() in raw, False)
        log = _log_rows(db, "mobile.login")
        eq("  one mobile.login entry", len(log), 1)
        eq("  that names the Engineer and the phone",
           ("Brian Dawson" in log[0]["detail"], "Pixel 8" in log[0]["detail"],
            log[0]["actor"]), (True, True, "Brian Dawson"))
        eq("  and never the token or the password",
           token in str(log) or "amrpw1" in str(log), False)

        # several at once, one per phone.
        r2 = _login(c, "Brian Dawson", "amrpw1", phone_model="Galaxy S24")
        eq("a second phone signs in beside the first", r2.status_code, 200)
        eq("  with a token of its own",
           r2.get_json()["token"] != token, True)
        eq("  and the first still works",
           _post(c, "/mobile/v1/logout", r2.get_json()["token"]).status_code,
           200)
        eq("  logging out one leaves the other",
           len(_sessions(db)), 1)
    finally:
        _restore(clock_was)


def check_a_wrong_password_and_an_engineer_with_none_are_refused():
    """bad_password for the wrong one and the admin one, no_password for none."""
    head("sign-in refusals")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        r = _login(c, "Brian Dawson", "wrongpw")
        eq("a wrong Own Password", (r.status_code, r.get_json()["code"]),
           (401, "bad_password"))
        r = _login(c, "Brian Dawson", "admin")
        eq("the admin password does not sign an Engineer in on a phone",
           (r.status_code, r.get_json()["code"]), (401, "bad_password"))
        r = _login(c, "Nobody At All", "amrpw1")
        eq("a name that is no Engineer reads the same",
           (r.status_code, r.get_json()["code"]), (401, "bad_password"))
        r = _login(c, "", "")
        eq("no name at all", (r.status_code, r.get_json()["code"]),
           (401, "bad_password"))
        r = c.post("/mobile/v1/login", json={"name": 7, "password": ["x"]},
                   base_url=HTTPS)
        eq("a name and password that are not text are not an error 500",
           r.status_code, 401)
        # Alice has no Own Password.
        r = _login(c, "Alice Carter", "anything")
        eq("an Engineer with no Own Password is refused with a code the "
           "phone can show", (r.status_code, r.get_json()["code"]),
           (409, "no_password"))
        eq("  that tells the phone what to do",
           "Own Password" in r.get_json()["error"], True)
        eq("  and is not counted as a failed sign-in",
           _member_id(db, "Alice Carter")
           in M.server_mobile._failures, False)
        eq("no session was issued by any of them", _sessions(db), [])
        failed = _log_rows(db, "mobile.login_failed")
        eq("the refusals are each a mobile.login_failed", len(failed), 5)
        eq("  and none says what the password was",
           any("wrongpw" in str(f) or "amrpw1" in str(f) for f in failed),
           False)
    finally:
        _restore(clock_was)


def check_plain_http_is_refused_on_every_mobile_route():
    """403 `insecure` before anything is examined, the way R1 does it."""
    head("plain HTTP")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        token = _login(c, "Brian Dawson", "amrpw1").get_json()["token"]
        for path, body in (("/mobile/v1/login",
                            {"name": "Brian Dawson", "password": "amrpw1"}),
                           ("/mobile/v1/logout", None),
                           ("/mobile/v1/password",
                            {"current_password": "amrpw1",
                             "new_password": "newpw1"})):
            r = _post(c, path, token, body, https=False)
            eq("%s over http" % path, (r.status_code, r.get_json()["code"]),
               (403, "insecure"))
        for path in ("/mobile/v1/pending", "/mobile/v1/history"):
            r = _get(c, path, token, https=False)
            eq("%s over http" % path, (r.status_code, r.get_json()["code"]),
               (403, "insecure"))
        for path, body in (("/mobile/v1/confirm/1", None),
                           ("/mobile/v1/reject/1", {"reason": "x"})):
            r = _post(c, path, token, body, https=False)
            eq("%s over http" % path, (r.status_code, r.get_json()["code"]),
               (403, "insecure"))
        eq("  nothing was signed in, out or changed",
           (len(_sessions(db)),
            M._member_row("Brian Dawson")["must_change_password"]), (1, 0))
        eq("  and the password is untouched",
           M.password_matches("amrpw1",
                              M._member_row("Brian Dawson")["password_hash"]),
           True)
    finally:
        _restore(clock_was)


# ── Temporary Own Password ───────────────────────────────────────────────────

def check_a_temporary_session_may_only_replace_the_password():
    """ADR-0009 on a phone: a session that must change its password does."""
    head("Temporary Own Password")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _engineer(c, db, "Brian Dawson", "handedover", temporary=True)
        r = _login(c, "Brian Dawson", "handedover")
        eq("a Temporary Own Password signs in", r.status_code, 200)
        eq("  and says a replacement is due",
           r.get_json()["must_change_password"], True)
        token = r.get_json()["token"]
        eq("  stored as a Temporary session",
           [s["temporary"] for s in _sessions(db)], [1])

        # The check every other route asks - 110's routes ask it this way.
        sess, payload, status = M.server_mobile.authenticate(token)
        eq("a Temporary session is refused wherever it is not allowed",
           (sess, status, payload["code"]),
           (None, 403, "password_change_required"))
        sess, payload, status = M.server_mobile.authenticate(
            token, temporary_ok=True)
        eq("  and opened where it is", (sess is not None, status),
           (True, 200))
        eq("  the two routes that allow it are password and logout",
           sorted(n for n in ("mobile_login", "mobile_logout",
                              "mobile_password")
                  if "temporary_ok=True" in _route_source(n)),
           ["mobile_logout", "mobile_password"])

        r = _post(c, "/mobile/v1/password", token,
                  {"current_password": "wrong", "new_password": "chosenbyme"})
        eq("a wrong current password does not replace it",
           (r.status_code, r.get_json()["code"]), (401, "bad_password"))
        r = _post(c, "/mobile/v1/password", token,
                  {"current_password": "handedover",
                   "new_password": "chosenbyme"})
        eq("the replacement is accepted", r.status_code, 200)
        eq("  the flag is down",
           M._member_row("Brian Dawson")["must_change_password"], 0)
        eq("  the new password is the Own Password",
           M.password_matches("chosenbyme",
                              M._member_row("Brian Dawson")["password_hash"]),
           True)
        eq("  and every session went with the old one", _sessions(db), [])
        r = _login(c, "Brian Dawson", "chosenbyme")
        eq("  so the phone signs in again, no longer Temporary",
           (r.status_code, r.get_json()["must_change_password"]),
           (200, False))
        eq("  while the old password does not",
           _login(c, "Brian Dawson", "handedover").status_code, 401)
        eq("  and the change is the Engineer's own entry",
           [(e["actor"], "on a phone" in e["detail"])
            for e in _log_rows(db, "member.password_changed")],
           [("Brian Dawson", True)])
    finally:
        _restore(clock_was)


def _route_source(view):
    import inspect
    return inspect.getsource(M.app.view_functions[view])


# ── lock-out ─────────────────────────────────────────────────────────────────

def check_five_wrong_passwords_lock_one_engineer_out_for_fifteen_minutes():
    """Per Engineer, within 15 minutes, released by the clock."""
    head("lock-out")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    clk = M.server_mobile.clock = _Clock()
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        _engineer(c, db, "Carol Evans", "mahpw1")
        codes = [_login(c, "Brian Dawson", "wrong").status_code
                 for _ in range(4)]
        eq("four wrong passwords are four refusals", codes, [401] * 4)
        r = _login(c, "Brian Dawson", "wrong")
        eq("the fifth locks", (r.status_code, r.get_json()["code"]),
           (429, "locked"))
        eq("  and says for how long", r.get_json()["retry_after"], 900)
        r = _login(c, "Brian Dawson", "amrpw1")
        eq("the right password is refused while locked",
           (r.status_code, r.get_json()["code"]), (429, "locked"))
        eq("a different Engineer on the same address is not locked",
           _login(c, "Carol Evans", "mahpw1").status_code, 200)
        eq("mobile.locked is written once, at the fifth",
           [(e["actor"], e["level"]) for e in _log_rows(db, "mobile.locked")],
           [("Brian Dawson", "warn")])

        clk.advance(minutes=14, seconds=59)
        eq("still locked a second short of 15 minutes",
           _login(c, "Brian Dawson", "amrpw1").status_code, 429)
        clk.advance(seconds=2)
        r = _login(c, "Brian Dawson", "amrpw1")
        eq("released after 15 minutes", r.status_code, 200)
        eq("  and the count starts again - four more wrong is not a lock",
           [_login(c, "Brian Dawson", "wrong").status_code
            for _ in range(4)], [401] * 4)

        # failures older than the window stop counting.
        M.server_mobile._failures.clear()
        M.server_mobile._locked_until.clear()
        for _ in range(4):
            _login(c, "Brian Dawson", "wrong")
        clk.advance(minutes=16)
        eq("four wrong, sixteen minutes, one wrong is not the fifth",
           _login(c, "Brian Dawson", "wrong").status_code, 401)
        # a success clears the count.
        M.server_mobile._failures.clear()
        for _ in range(4):
            _login(c, "Brian Dawson", "wrong")
        _login(c, "Brian Dawson", "amrpw1")
        eq("a right password clears the count",
           [_login(c, "Brian Dawson", "wrong").status_code
            for _ in range(4)], [401] * 4)
        # a name nobody holds is never counted, so it cannot grow the table.
        tracked = dict(M.server_mobile._failures)
        for i in range(8):
            _login(c, "Ghost %d" % i, "x")
        eq("a name that is no Engineer is not tracked",
           M.server_mobile._failures, tracked)
    finally:
        _restore(clock_was)


def check_the_password_route_is_held_to_the_same_lockout():
    """A stolen token must not be a way to guess the Own Password."""
    head("lock-out on /mobile/v1/password")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    M.server_mobile.clock = _Clock()
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        token = _login(c, "Brian Dawson", "amrpw1").get_json()["token"]
        for _ in range(4):
            _post(c, "/mobile/v1/password", token,
                  {"current_password": "wrong", "new_password": "newpw1"})
        r = _post(c, "/mobile/v1/password", token,
                  {"current_password": "wrong", "new_password": "newpw1"})
        eq("the fifth wrong current password locks",
           (r.status_code, r.get_json()["code"]), (429, "locked"))
        eq("  and sign-in is locked with it",
           _login(c, "Brian Dawson", "amrpw1").status_code, 429)
    finally:
        _restore(clock_was)


# ── lifetime ─────────────────────────────────────────────────────────────────

def check_a_session_lasts_a_day_from_its_last_use():
    """It slides on every authenticated request and ends after a day idle."""
    head("session lifetime")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    clk = M.server_mobile.clock = _Clock()
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        token = _login(c, "Brian Dawson", "amrpw1").get_json()["token"]
        auth = M.server_mobile.authenticate

        clk.advance(hours=23)
        eq("alive at 23 hours", auth(token)[2], 200)
        eq("  and that use is recorded", _sessions(db)[0]["last_used_at"],
           clk.now.isoformat())
        clk.advance(hours=23)
        eq("alive 46 hours after sign-in, the 23 hours being from the last "
           "use", auth(token)[2], 200)
        clk.advance(hours=23, minutes=59)
        eq("alive a minute short of a day idle", auth(token)[2], 200)
        clk.advance(hours=24)
        sess, payload, status = auth(token)
        eq("a day idle ends it", (sess, status, payload["code"]),
           (None, 401, "no_session"))
        eq("  and the row is gone", _sessions(db), [])
        eq("  for good: the same token is still refused",
           auth(token)[2], 401)

        # the route slides it too, not just the function.
        token = _login(c, "Brian Dawson", "amrpw1").get_json()["token"]
        clk.advance(hours=20)
        eq("a route call at 20 hours",
           _post(c, "/mobile/v1/logout", token).status_code, 200)
        # idle sessions are swept as a sign-in happens.
        _login(c, "Brian Dawson", "amrpw1")
        clk.advance(hours=30)
        _login(c, "Brian Dawson", "amrpw1")
        eq("an idle session is swept by the next sign-in", len(_sessions(db)),
           1)

        # the certificate the phone verified against.
        token = _login(c, "Brian Dawson", "amrpw1").get_json()["token"]
        auth(token, cert_fingerprint="11:22")
        eq("a request that names its certificate records it",
           [s["cert_fingerprint"] for s in _sessions(db)
            if s["token_hash"] == hashlib.sha256(token.encode()).hexdigest()],
           ["11:22"])
        auth(token)
        eq("  and one that does not leaves it",
           [s["cert_fingerprint"] for s in _sessions(db)
            if s["token_hash"] == hashlib.sha256(token.encode()).hexdigest()],
           ["11:22"])
        _post(c, "/mobile/v1/password", token,
              {"current_password": "wrong", "new_password": "newpw1"},
              headers={"X-Cert-Fingerprint": "33:44"})
        eq("  and the header on a route is the same fingerprint",
           [s["cert_fingerprint"] for s in _sessions(db)
            if s["token_hash"] == hashlib.sha256(token.encode()).hexdigest()],
           ["33:44"])
    finally:
        _restore(clock_was)


def check_a_token_that_is_not_a_session_opens_nothing():
    head("a bad token")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        for label, headers in (("no header", {}),
                               ("a made-up token",
                                {"Authorization": "Bearer nope"}),
                               ("the wrong scheme",
                                {"Authorization": "Basic QW1yOmFtcnB3MQ=="}),
                               ("the admin password as a token",
                                {"Authorization": "Bearer admin"})):
            r = c.post("/mobile/v1/logout", headers=headers, base_url=HTTPS)
            eq(label, (r.status_code, r.get_json()["code"]),
               (401, "no_session"))
    finally:
        _restore(clock_was)


# ── every ending ─────────────────────────────────────────────────────────────

def _signed_in(c, db, name, password, n=1):
    return [_login(c, name, password, phone_model="Phone %d" % i
                   ).get_json()["token"] for i in range(n)]


def _gone(c, token):
    r = _post(c, "/mobile/v1/logout", token)
    return (r.status_code, r.get_json()["code"]) == (401, "no_session")


def check_every_ending_in_adr_0024_ends_the_session():
    """Logout, a changed Own Password, a Temporary one, removal, revocation."""
    head("every way a session ends")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        _engineer(c, db, "Carol Evans", "mahpw1")
        other = _signed_in(c, db, "Carol Evans", "mahpw1")[0]

        # 1. logout
        tok = _signed_in(c, db, "Brian Dawson", "amrpw1")[0]
        eq("logout", _post(c, "/mobile/v1/logout", tok).status_code, 200)
        eq("  ends it", _gone(c, tok), True)
        eq("  and is a mobile.logout", len(_log_rows(db, "mobile.logout")), 1)

        # 2. the Engineer's Own Password changing, here at the desktop door
        toks = _signed_in(c, db, "Brian Dawson", "amrpw1", n=2)
        r = c.post("/auth/change_password",
                   json={"name": "Brian Dawson", "current_password": "amrpw1",
                         "new_password": "amrpw2"})
        eq("a change of Own Password", r.status_code, 200)
        eq("  ends every session of theirs", [_gone(c, t) for t in toks],
           [True, True])
        rev = _log_rows(db, "mobile.revoked")
        eq("  as one mobile.revoked naming how many",
           ("2 session" in rev[-1]["detail"], rev[-1]["actor"]),
           (True, "Brian Dawson"))
        eq("  and not another Engineer's", _post(
            c, "/mobile/v1/logout", other).status_code, 200)
        other = _signed_in(c, db, "Carol Evans", "mahpw1")[0]

        # 2b. the admin password replacing it at the same door
        toks = _signed_in(c, db, "Brian Dawson", "amrpw2", n=1)
        c.post("/auth/change_password",
               json={"name": "Brian Dawson", "current_password": "admin",
                     "new_password": "amrpw3"})
        eq("the admin password replacing it ends them too", _gone(c, toks[0]),
           True)
        eq("  attributed to the Admin", _log_rows(db, "mobile.revoked")[-1]
           ["actor"], "Admin")

        # 3. the Admin setting a Temporary Own Password
        toks = _signed_in(c, db, "Brian Dawson", "amrpw3", n=1)
        c.post("/members", json={"password": "admin", "name": "Brian Dawson",
                                 "member_password": "temp1"})
        eq("an Admin setting a Temporary Own Password", _gone(c, toks[0]),
           True)

        # 3b. and clearing it
        _engineer(c, db, "Brian Dawson", "amrpw4")
        toks = _signed_in(c, db, "Brian Dawson", "amrpw4", n=1)
        c.post("/members", json={"password": "admin", "name": "Brian Dawson",
                                 "member_password": ""})
        eq("an Admin clearing the Own Password", _gone(c, toks[0]), True)

        # 4. a password write that is not a change keeps the session
        tok = _signed_in(c, db, "Carol Evans", "mahpw1")[0]
        c.post("/members", json={"password": "admin", "name": "Carol Evans",
                                 "auto_approve": 1})
        eq("editing an Engineer without touching the password keeps it",
           _post(c, "/mobile/v1/logout", tok).status_code, 200)

        # 5. the Engineer being removed
        _engineer(c, db, "David Foster", "tahpw1")
        mid = _member_id(db, "David Foster")
        toks = _signed_in(c, db, "David Foster", "tahpw1", n=2)
        r = c.post("/members/delete", json={"password": "admin",
                                            "name": "David Foster"})
        eq("removing the Engineer", r.status_code, 200)
        eq("  ends their sessions", [_gone(c, t) for t in toks], [True, True])
        eq("  and leaves no row behind",
           [s for s in _sessions(db) if s["member_id"] == mid], [])

        # 6. the Admin's revocation: the server function, the window is 111
        other = _signed_in(c, db, "Carol Evans", "mahpw1", n=2)
        mid = _member_id(db, "Carol Evans")
        n = M.server_mobile.end_sessions(mid, "Carol Evans",
                                         "revoked by the Admin")
        eq("an Admin revocation reports how many it ended - the two and "
           "the one left from the edit above", n, 3)
        eq("  and ends them", [_gone(c, t) for t in other + [tok]],
           [True, True, True])
        before = len(_log_rows(db, "mobile.revoked"))
        eq("  with nothing to end it ends nothing and says nothing",
           (M.server_mobile.end_sessions(mid, "Carol Evans", "again"),
            len(_log_rows(db, "mobile.revoked"))), (0, before))
        eq("  mobile.revoked is a warn",
           {e["level"] for e in _log_rows(db, "mobile.revoked")}, {"warn"})
    finally:
        _restore(clock_was)


def check_manage_users_lists_and_revokes_an_engineers_sessions():
    """The console's revocation: every session of one Engineer, no one else's (#287)."""
    head("Manage Users and Mobile Sessions")
    import gui_users as U
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        _engineer(c, db, "Carol Evans", "mahpw1")
        brian = _member_id(db, "Brian Dawson")
        mah = _member_id(db, "Carol Evans")
        a = _signed_in(c, db, "Brian Dawson", "amrpw1", n=2)
        m = _signed_in(c, db, "Carol Evans", "mahpw1", n=1)
        eq("the card lists the Engineer's phones and only theirs",
           sorted(s["phone_model"] for s in U._mobile_sessions(M, brian)),
           ["Phone 0", "Phone 1"])
        eq("  showing what the card draws and no token hash",
           sorted(U._mobile_sessions(M, mah)[0].keys()),
           ["cert_fingerprint", "client_id", "hostname", "id",
            "last_used_at", "origin", "phone_model"])
        before = len(_log_rows(db, "mobile.revoked"))
        eq("revoking reports how many it ended",
           U._revoke_mobile_sessions(M, brian, "Brian Dawson"), 2)
        eq("  ends every one of theirs", [_gone(c, t) for t in a],
           [True, True])
        eq("  and not another Engineer's",
           _post(c, "/mobile/v1/logout", m[0]).status_code, 200)
        rev = _log_rows(db, "mobile.revoked")
        eq("  as one mobile.revoked, attributed to the Admin",
           (len(rev) - before, rev[-1]["actor"], "2 session" in
            rev[-1]["detail"]), (1, "Admin", True))
        eq("  and with none left it ends and says nothing",
           (U._revoke_mobile_sessions(M, brian, "Brian Dawson"),
            len(_log_rows(db, "mobile.revoked"))), (0, before + 1))
        eq("a held certificate is told from the staged one in Connected "
           "Clients' words",
           (U._session_cert_cell("AA:BB:CC", "AA:BB:CC"),
            U._session_cert_cell("AA:BB:CC", "DD:EE:FF"),
            U._session_cert_cell("AA:BB:CC", None),
            U._session_cert_cell("", "DD:EE:FF")),
           ("OK  ..BB:CC", "NO  ..BB:CC", "..BB:CC", "\u2014"))
    finally:
        _restore(clock_was)


def check_a_rename_keeps_the_session():
    """Bound to the Engineer's id, so a corrected name is the same Engineer."""
    head("a Rename and a Mobile Session")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        tok = _signed_in(c, db, "Brian Dawson", "amrpw1")[0]
        mid = _member_id(db, "Brian Dawson")
        r = c.post("/members/rename", json={"password": "admin", "id": mid,
                                            "name": "Brian Dawson-Hassan"})
        eq("a Rename is accepted", r.status_code, 200)
        eq("  and the session survives",
           [s["member_id"] for s in _sessions(db)], [mid])
        eq("  and is the Engineer under the new name",
           M.server_mobile.authenticate(tok)[0]["name"], "Brian Dawson-Hassan")
        eq("  the password route still finds them",
           _post(c, "/mobile/v1/password", tok,
                 {"current_password": "amrpw1",
                  "new_password": "amrpw2"}).status_code, 200)
        eq("  and the new name signs in",
           _login(c, "Brian Dawson-Hassan", "amrpw2").status_code, 200)
    finally:
        _restore(clock_was)


# ── the table, both ways ─────────────────────────────────────────────────────

def check_mobile_sessions_arrives_by_migration_and_by_init_db():
    """Migration 018 and `init_db()` leave the same table, idempotently."""
    head("mobile_sessions, both ways")
    want = ["id", "token_hash", "member_id", "phone_model", "created_at",
            "last_used_at", "cert_fingerprint", "temporary", "origin",
            "client_id"]

    def cols(path):
        conn = sqlite3.connect(path)
        got = [r[1] for r in conn.execute("PRAGMA table_info(mobile_sessions)")]
        idx = [r[1] for r in conn.execute(
            "PRAGMA index_list(mobile_sessions)")]
        conn.close()
        return got, idx

    fresh = fresh_db()
    got, idx = cols(fresh)
    eq("a fresh database has the table", got, want)
    eq("  and the index on the Engineer",
       "idx_mobile_sessions_member" in idx, True)
    M.init_db()
    eq("  and init_db() twice changes nothing", cols(fresh)[0], want)

    path = os.path.join(R, "migrations", "018_mobile_sessions.py")
    if not os.path.exists(path):
        bad("migrations/018_mobile_sessions.py is missing")
        return
    mod = {}
    exec(compile(io.open(path, encoding="utf-8").read(), path, "exec"), mod)
    old = fresh_db()
    conn = sqlite3.connect(old)
    conn.execute("DROP TABLE mobile_sessions")
    conn.commit()
    eq("a database from before this has no table",
       cols(old)[0], [])
    mod["up"](conn)
    mod["up"](conn)
    conn.commit()
    conn.close()
    got, idx = cols(old)
    eq("up(), twice, creates the table as 018 knew it", got, want[:8])
    eq("  and its index", "idx_mobile_sessions_member" in idx, True)
    path19 = os.path.join(R, "migrations", "019_desktop_sessions.py")
    if not os.path.exists(path19):
        bad("migrations/019_desktop_sessions.py is missing")
        return
    mod19 = {}
    exec(compile(io.open(path19, encoding="utf-8").read(), path19, "exec"),
         mod19)
    conn = sqlite3.connect(old)
    conn.execute("INSERT INTO mobile_sessions(token_hash, member_id,"
                 " created_at, last_used_at) VALUES ('p', 1, 'x', 'x')")
    mod19["up"](conn)
    mod19["up"](conn)
    conn.commit()
    eq("019's up(), twice, adds origin and client_id", cols(old)[0], want)
    eq("  and a row from before reads as a phone's",
       conn.execute("SELECT origin, client_id FROM mobile_sessions"
                    " WHERE token_hash='p'").fetchone(), ("mobile", ""))
    mod19["down"](conn)
    eq("  and its down() keeps both", cols(old)[0], want)
    conn.execute("DELETE FROM mobile_sessions")
    conn.commit()
    conn.execute("INSERT INTO mobile_sessions(token_hash, member_id,"
                 " created_at, last_used_at) VALUES ('h', 1, 'x', 'x')")
    mod["down"](conn)
    conn.commit()
    kept = conn.execute("SELECT COUNT(*) FROM mobile_sessions").fetchone()[0]
    conn.close()
    eq("down() keeps the table and its rows", kept, 1)
    eq("  and drops the index only",
       "idx_mobile_sessions_member" in cols(old)[1], False)


# ── the Desktop Session (ADR-0026, #294) ─────────────────────────────────────
# The same table and module as the phone's, issued at POST /auth/session and
# checked on /pending, /confirm and /reject where a token is sent. Over plain
# HTTP throughout: the desktop routes are HTTP or HTTPS (rule 1), and none of
# them is HTTPS-only the way /mobile/v1 is.

def _desk(c, name, password, client_id="CLIENT-1"):
    return c.post("/auth/session", json={"name": name, "password": password,
                                         "client_id": client_id})


def _dtok(c, name, password, client_id="CLIENT-1"):
    r = _desk(c, name, password, client_id)
    assert r.status_code == 200, r.get_json()
    return r.get_json()["token"]


def _code(r):
    return r.status_code, (r.get_json() or {}).get("code")


def check_a_desktop_session_is_issued_by_own_or_admin_password():
    """Own Password and admin password open one; Temporary and nothing do not."""
    head("a Desktop Session is issued (ADR-0026)")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        _engineer(c, db, "Carol Evans", "tmp001", temporary=True)
        r = _desk(c, "Brian Dawson", "amrpw1")
        body = r.get_json()
        eq("the Own Password issues one", r.status_code, 200)
        eq("  answering token, member and member_id",
           sorted(body), ["member", "member_id", "token"])
        eq("  for that Engineer", (body["member"], body["member_id"]),
           ("Brian Dawson", _member_id(db, "Brian Dawson")))
        row = [s for s in _sessions(db)
               if s["token_hash"] == hashlib.sha256(
                   body["token"].encode()).hexdigest()]
        eq("  stored as its hash, origin desktop, at that Client",
           [(s["origin"], s["client_id"], s["temporary"]) for s in row],
           [("desktop", "CLIENT-1", 0)])
        eq("  and the token itself nowhere",
           [s for s in _sessions(db) if s["token_hash"] == body["token"]], [])
        login = _log_rows(db, "desktop.login")[-1]
        eq("  logged as desktop.login with the Engineer as actor",
           (login["actor"], "admin password" in login["detail"]),
           ("Brian Dawson", False))

        r = _desk(c, "David Foster", "admin")
        eq("the admin password issues one for an Engineer with no Own "
           "Password", (r.status_code, r.get_json().get("member")),
           (200, "David Foster"))
        login = _log_rows(db, "desktop.login")[-1]
        eq("  and desktop.login says the admin password opened it",
           (login["actor"], "admin password" in login["detail"]),
           ("Admin", True))
        eq("the admin password opens one over an Own Password too",
           _desk(c, "Brian Dawson", "admin").status_code, 200)

        eq("a Temporary Own Password is refused must_change_password",
           _code(_desk(c, "Carol Evans", "tmp001")),
           (403, "must_change_password"))
        eq("  and issues nothing",
           [s for s in _sessions(db)
            if s["member_id"] == _member_id(db, "Carol Evans")], [])
        eq("the admin password still opens one for that Engineer",
           _desk(c, "Carol Evans", "admin").status_code, 200)

        n = len(_sessions(db))
        eq("a wrong password is bad_password",
           _code(_desk(c, "Brian Dawson", "nope")), (401, "bad_password"))
        eq("no password at all is refused the same",
           _code(_desk(c, "Brian Dawson", "")), (401, "bad_password"))
        eq("an empty body is refused",
           c.post("/auth/session", json={}).status_code, 401)
        eq("an unknown name reads as a wrong password",
           _code(_desk(c, "Nobody", "admin1")), (401, "bad_password"))
        eq("  and none of those issued a session", len(_sessions(db)), n)
        eq("  each a desktop.login_failed at warn",
           {e["level"] for e in _log_rows(db, "desktop.login_failed")},
           {"warn"})
        eq("a phone's sign-in still refuses the admin password",
           _login(c, "Brian Dawson", "admin").status_code, 401)
    finally:
        _restore(clock_was)


def check_the_desktop_shares_the_phones_lockout():
    """One count per Engineer whichever device guessed; admin never counts."""
    head("the desktop shares the phone's lock-out")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    M.server_mobile.clock = _Clock()
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        for _ in range(3):
            _login(c, "Brian Dawson", "wrong")
        _desk(c, "Brian Dawson", "wrong")
        eq("the admin password between them opens one",
           _desk(c, "Brian Dawson", "admin").status_code, 200)
        eq("  and is not counted - four failures, not five",
           len(M.server_mobile._failures[_member_id(db, "Brian Dawson")]), 4)
        r = _desk(c, "Brian Dawson", "wrong")
        eq("the fifth wrong password, on the desktop, locks",
           _code(r), (429, "locked"))
        eq("  the phone too", _code(_login(c, "Brian Dawson", "amrpw1")),
           (429, "locked"))
        eq("  and the right Own Password on the desktop",
           _code(_desk(c, "Brian Dawson", "amrpw1")), (429, "locked"))
        eq("  while the admin password is never locked",
           _desk(c, "Brian Dawson", "admin").status_code, 200)
        eq("  and the lock is one mobile.locked",
           len(_log_rows(db, "mobile.locked")), 1)
        M.server_mobile.clock.advance(minutes=16)
        eq("after the lock period the Own Password opens one again",
           _desk(c, "Brian Dawson", "amrpw1").status_code, 200)
    finally:
        _restore(clock_was)


def check_the_three_routes_check_a_desktop_session_when_sent():
    """Good token: answered as the Engineer. Bad: refused. None: as before."""
    head("confirm, reject and pending with a Desktop Session")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        _engineer(c, db, "Carol Evans", "mahpw1")
        tok = _dtok(c, "Brian Dawson", "amrpw1")
        mine = [_txn(db, "Brian Dawson", "1001"), _txn(db, "Brian Dawson", "1002"),
                _txn(db, "Brian Dawson", "1003")]
        theirs = _txn(db, "Carol Evans", "2001")

        r = _get(c, "/pending/Brian Dawson", tok, https=False)
        eq("pending with a good token lists their own",
           sorted(t["id"] for t in r.get_json()), sorted(mine))
        eq("  their name in another case is still them",
           _get(c, "/pending/brian dawson", tok, https=False).status_code, 200)
        eq("pending for another Engineer is session_required",
           _code(_get(c, "/pending/Carol Evans", tok, https=False)),
           (401, "session_required"))

        r = _post(c, "/confirm/%d" % mine[0], tok, https=False)
        eq("confirm with a good token", r.status_code, 200)
        ev = _log_rows(db, "transaction.confirmed")[-1]
        eq("  is the session Engineer's, origin desktop",
           (ev["actor"], _txn_row(db, mine[0])["origin"]),
           ("Brian Dawson", "desktop"))
        r = _post(c, "/reject/%d" % mine[1], tok, {"reason": "not mine"},
                  https=False)
        eq("reject with a good token", r.status_code, 200)
        eq("  with the Engineer as actor",
           _log_rows(db, "transaction.rejected")[-1]["actor"], "Brian Dawson")

        eq("another Engineer's Transaction is not_found to confirm",
           _code(_post(c, "/confirm/%d" % theirs, tok, https=False)),
           (404, "not_found"))
        eq("  and to reject",
           _code(_post(c, "/reject/%d" % theirs, tok, {"reason": "x"},
                       https=False)), (404, "not_found"))
        eq("  and is left Pending", _txn_row(db, theirs)["confirmed"], 0)

        phone = _signed_in(c, db, "Brian Dawson", "amrpw1")[0]
        eq("a phone's token does not open a desktop route",
           _code(_post(c, "/confirm/%d" % mine[2], phone, https=False)),
           (401, "session_required"))
        eq("  nor a desktop token a phone's",
           _code(_post(c, "/mobile/v1/confirm/%d" % mine[2], tok)),
           (401, "no_session"))
        eq("a made-up token is session_required",
           _code(_get(c, "/pending/Brian Dawson", "not-a-token", https=False)),
           (401, "session_required"))

        M.server_mobile.end_sessions(_member_id(db, "Brian Dawson"),
                                     "Brian Dawson", "revoked by the Admin")
        eq("a revoked token is session_required on confirm",
           _code(_post(c, "/confirm/%d" % mine[2], tok, https=False)),
           (401, "session_required"))
        eq("  on reject",
           _code(_post(c, "/reject/%d" % mine[2], tok, {"reason": "x"},
                       https=False)), (401, "session_required"))
        eq("  and on pending",
           _code(_get(c, "/pending/Brian Dawson", tok, https=False)),
           (401, "session_required"))
        eq("  and was not served as the open form",
           _txn_row(db, mine[2])["confirmed"], 0)

        # An older Notifier sends nothing and is refused (#298).
        eq("no token: pending is session_required",
           _code(c.get("/pending/Carol Evans")), (401, "session_required"))
        eq("no token: confirm is session_required",
           _code(c.post("/confirm/%d" % theirs)), (401, "session_required"))
        eq("  and the row is left Pending",
           _txn_row(db, theirs)["confirmed"], 0)
        eq("no token: reject is session_required",
           _code(c.post("/reject/%d" % mine[2], json={"reason": "old"})),
           (401, "session_required"))
    finally:
        _restore(clock_was)


def _clients(db, rows):
    """Put Client registry rows in: (client_id, app, days since check-in)."""
    conn = sqlite3.connect(db)
    for cid, app, days in rows:
        seen = (datetime.now() - timedelta(days=days)).isoformat()
        conn.execute("INSERT INTO clients (client_id, hostname, app,"
                     " first_seen, last_seen) VALUES (?,?,?,?,?)",
                     (cid, "HOST-" + cid, app, seen, seen))
    conn.commit()
    conn.close()


def check_the_desktop_routes_refuse_a_request_with_no_token():
    """No token refused on the three, whatever an old config says. A token checked."""
    head("The desktop routes require a Desktop Session (#298)")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    cfg_was = (read_server_cfg() if os.path.exists(M.SERVER_CFG_PATH)
               else None)
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        tok = _dtok(c, "Brian Dawson", "amrpw1")
        a, b, d = (_txn(db, "Brian Dawson", "1001"),
                   _txn(db, "Brian Dawson", "1002"),
                   _txn(db, "Brian Dawson", "1003"))
        # #296's key, left behind in a server_config.json written before #298:
        # neither value reopens the open form.
        for left in ({}, {"require_desktop_session": False},
                     {"require_desktop_session": True}):
            write_server_cfg(left)
            label = "with %s" % (left or "no key")
            eq("%s: pending with no token is session_required" % label,
               _code(c.get("/pending/Brian Dawson")), (401, "session_required"))
            eq("  confirm with no token is session_required",
               _code(c.post("/confirm/%d" % a)), (401, "session_required"))
            eq("  reject with no token is session_required",
               _code(c.post("/reject/%d" % a, json={"reason": "x"})),
               (401, "session_required"))
        eq("  and none of them was served",
           (_txn_row(db, a)["confirmed"], _txn_row(db, a)["rejected"]),
           (0, 0))
        eq("a Desktop Session is served",
           _post(c, "/confirm/%d" % b, tok, https=False).status_code, 200)
        eq("  and a bad token refused",
           _code(_post(c, "/confirm/%d" % d, "nope", https=False)),
           (401, "session_required"))
        eq("  while issuing a session still needs a credential",
           _code(_desk(c, "Brian Dawson", "")), (401, "bad_password"))
        eq("POST /admin/desktop_session is gone",
           c.post("/admin/desktop_session", base_url=HTTPS,
                  json={"password": "admin", "required": False})
           .status_code, 404)
        eq("Require a Desktop Session is gone from the server",
           hasattr(M, "_require_desktop_session"), False)
        eq("the three declare a Desktop Session, not optional",
           [M.ROUTE_DOORS.get(v) for v in
            ("get_pending", "confirm_transaction", "reject_transaction")],
           [(M.DOOR_DESKTOP, "", False)] * 3)
    finally:
        if cfg_was is None:
            os.remove(M.SERVER_CFG_PATH)
        else:
            write_server_cfg(cfg_was)
        _restore(clock_was)


def check_the_desktop_session_column_names_its_clients():
    """The Clients that hold a Desktop Session, joined on client_id."""
    head("Which Clients hold a Desktop Session (#296)")
    import gui_clients as G
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        _clients(db, [("N-HELD", "Notifier", 1), ("N-NONE", "Notifier", 2),
                      ("S-1", "Storekeeper", 0)])
        _dtok(c, "Brian Dawson", "amrpw1", client_id="N-HELD")
        _signed_in(c, db, "Brian Dawson", "amrpw1")
        eq("the set is the Client that logged on, and not the phone",
           M._desktop_session_clients(), {"N-HELD"})
        eq("Connected Clients says yes, no, and nothing for a Storekeeper",
           (G._desktop_cell("Notifier", True), G._desktop_cell("Notifier",
                                                               False),
            G._desktop_cell("Storekeeper", False)), ("yes", "no", "—"))
    finally:
        _restore(clock_was)


def check_manage_users_revokes_one_session_of_either_origin():
    """Each line's Revoke ends that session and only that one (#296)."""
    head("Manage Users revokes one session")
    import gui_users as U
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        _engineer(c, db, "Carol Evans", "mahpw1")
        brian = _member_id(db, "Brian Dawson")
        _clients(db, [("LAP-1", "Notifier", 0)])
        desk = _dtok(c, "Brian Dawson", "amrpw1", client_id="LAP-1")
        phone = _signed_in(c, db, "Brian Dawson", "amrpw1")[0]
        other = _dtok(c, "Carol Evans", "mahpw1", client_id="LAP-2")
        rows = U._mobile_sessions(M, brian)
        eq("the card lists both origins",
           sorted(s["origin"] for s in rows), ["desktop", "mobile"])
        line = [U._session_line(s, "") for s in rows
                if s["origin"] == "desktop"][0]
        eq("  the laptop by the hostname its Client reported",
           line.startswith("Desktop  ·  HOST-LAP-1"), True)
        mid = [s["id"] for s in rows if s["origin"] == "desktop"][0]
        theirs = [s["id"] for s in _sessions(db)
                  if s["member_id"] == _member_id(db, "Carol Evans")][0]
        eq("another Engineer's session id is not this card's to end",
           U._revoke_mobile_sessions(M, brian, "Brian Dawson", theirs), 0)
        eq("Revoke on the laptop's line ends one",
           U._revoke_mobile_sessions(M, brian, "Brian Dawson", mid), 1)
        eq("  that laptop is refused",
           _code(_get(c, "/pending/Brian Dawson", desk, https=False)),
           (401, "session_required"))
        eq("  the phone is still signed in",
           _post(c, "/mobile/v1/logout", phone).status_code, 200)
        eq("  and so is the other Engineer's laptop",
           _get(c, "/pending/Carol Evans", other, https=False).status_code,
           200)
        eq("  written as one mobile.revoked",
           "1 session" in _log_rows(db, "mobile.revoked")[-1]["detail"],
           True)
    finally:
        _restore(clock_was)


def check_a_desktop_session_never_expires_and_logs_off():
    """No expiry from disuse, a phone's sweep leaves it, Log off ends it."""
    head("a Desktop Session lasts until Log off")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    M.server_mobile.clock = _Clock()
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        tok = _dtok(c, "Brian Dawson", "amrpw1")
        phone = _signed_in(c, db, "Brian Dawson", "amrpw1")[0]
        M.server_mobile.clock.advance(days=30)
        _signed_in(c, db, "Brian Dawson", "amrpw1")   # sweeps idle sessions
        eq("thirty days unused, the phone's has gone", _gone(c, phone), True)
        eq("  and the laptop's still opens pending",
           _get(c, "/pending/Brian Dawson", tok, https=False).status_code, 200)

        eq("log off with no token is session_required",
           _code(c.post("/auth/logout")), (401, "session_required"))
        eq("log off with a phone's token is session_required",
           _code(_post(c, "/auth/logout", _signed_in(
               c, db, "Brian Dawson", "amrpw1")[0], https=False)),
           (401, "session_required"))
        eq("log off", _post(c, "/auth/logout", tok, https=False).status_code,
           200)
        eq("  ends it", _code(_get(c, "/pending/Brian Dawson", tok,
                                   https=False)), (401, "session_required"))
        eq("  as one desktop.logout",
           [e["actor"] for e in _log_rows(db, "desktop.logout")],
           ["Brian Dawson"])
    finally:
        _restore(clock_was)


def check_a_password_change_hands_back_a_desktop_session():
    """The Engineer's own change from the desktop: a new token, the rest end."""
    head("a password change keeps the desktop logged on")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        _engineer(c, db, "Carol Evans", "mahpw1")
        tok = _dtok(c, "Brian Dawson", "amrpw1", client_id="LAPTOP-A")
        other = _dtok(c, "Brian Dawson", "amrpw1", client_id="LAPTOP-B")
        phone = _signed_in(c, db, "Brian Dawson", "amrpw1")[0]
        theirs = _dtok(c, "Carol Evans", "mahpw1")
        r = c.post("/auth/change_password",
                   headers={"Authorization": "Bearer %s" % tok},
                   json={"name": "Brian Dawson", "current_password": "amrpw1",
                         "new_password": "amrpw2"})
        new = r.get_json().get("token")
        eq("the change answers 200 with a token", (r.status_code, bool(new)),
           (200, True))
        eq("  a new one", new != tok, True)
        eq("  that opens pending",
           _get(c, "/pending/Brian Dawson", new, https=False).status_code, 200)
        eq("  at the same Client",
           [s["client_id"] for s in _sessions(db)
            if s["token_hash"] == hashlib.sha256(new.encode()).hexdigest()],
           ["LAPTOP-A"])
        eq("the old token has ended",
           _code(_get(c, "/pending/Brian Dawson", tok, https=False)),
           (401, "session_required"))
        eq("  and the other laptop's",
           _code(_get(c, "/pending/Brian Dawson", other, https=False)),
           (401, "session_required"))
        eq("  and the phone's", _gone(c, phone), True)
        eq("another Engineer's is untouched",
           _get(c, "/pending/Carol Evans", theirs, https=False).status_code,
           200)

        r = c.post("/auth/change_password",
                   json={"name": "Brian Dawson", "current_password": "amrpw2",
                         "new_password": "amrpw3"})
        eq("with no token the reply carries none, as before",
           (r.status_code, "token" in r.get_json()), (200, False))
        tok = _dtok(c, "Brian Dawson", "amrpw3")
        r = c.post("/auth/change_password",
                   headers={"Authorization": "Bearer %s" % tok},
                   json={"name": "Brian Dawson", "current_password": "admin",
                         "new_password": "amrpw4"})
        eq("the admin password replacing it hands back nothing - the new "
           "one is Temporary", (r.status_code, "token" in r.get_json()),
           (200, False))
        tok = _dtok(c, "Carol Evans", "mahpw1")
        r = c.post("/auth/change_password",
                   headers={"Authorization": "Bearer %s" % tok},
                   json={"name": "Brian Dawson", "current_password": "amrpw4",
                         "new_password": "amrpw5"})
        eq("another Engineer's token is handed nothing for Brian's change",
           (r.status_code, "token" in r.get_json()), (200, False))
    finally:
        _restore(clock_was)


def check_a_rename_keeps_the_desktop_session():
    """Bound to the id: the new name is theirs, and so is the old spelling."""
    head("a Rename keeps the Desktop Session")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        tok = _dtok(c, "Brian Dawson", "amrpw1")
        tid = _txn(db, "Brian Dawson", "1001")
        r = c.post("/members/rename", json={
            "password": "admin", "id": _member_id(db, "Brian Dawson"),
            "name": "Brian Dawson Ali"})
        eq("the rename", r.status_code, 200)
        eq("the session opens pending under the new name",
           [t["id"] for t in _get(c, "/pending/Brian Dawson Ali", tok,
                                  https=False).get_json()], [tid])
        eq("  and under the old spelling a Notifier still polls by",
           [t["id"] for t in _get(c, "/pending/Brian Dawson", tok,
                                  https=False).get_json()], [tid])
        eq("  and confirms their Transaction",
           _post(c, "/confirm/%d" % tid, tok, https=False).status_code, 200)
        eq("  as the Engineer's current name",
           _log_rows(db, "transaction.confirmed")[-1]["actor"],
           "Brian Dawson Ali")
    finally:
        _restore(clock_was)


# -- the Transaction routes (#286) --------------------------------------------

def check_pending_and_history_are_the_session_engineers_own():
    """Only this Engineer's rows, by name as the desktop matches it, newest
    first, and every state in history."""
    head("pending and history are one's own (#286)")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    M.server_mobile.clock = _Clock()
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        _engineer(c, db, "Carol Evans", "mahpw1")
        mine = _txn(db, "Brian Dawson", "M-1", serial_number="SN-M1")
        _txn(db, "brian dawson", "M-2", ago_days=1)       # NOCASE: still his
        _txn(db, "Carol Evans", "O-1")
        done = _txn(db, "Brian Dawson", "M-3", ago_days=2, confirmed=1,
                    confirmed_at="2026-10-03T10:00:00", origin="desktop")
        no = _txn(db, "Brian Dawson", "M-4", ago_days=3, rejected=1,
                  rejection_reason="wrong laptop", origin="mobile")
        gone = _txn(db, "Brian Dawson", "M-5", ago_days=4, cancelled=1,
                    cancel_reason="never left the store")
        token = _login(c, "Brian Dawson", "amrpw1").get_json()["token"]
        r = _get(c, "/mobile/v1/pending", token).get_json()["transactions"]
        eq("pending is his two Pending rows, oldest first",
           [x["asset_number"] for x in r], ["M-2", "M-1"])
        eq("  Serial Number rides beside Asset Number",
           (r[1]["serial_number"], r[1]["state"]), ("SN-M1", "pending"))
        h = _get(c, "/mobile/v1/history", token).get_json()
        eq("history is his five, newest first",
           [x["asset_number"] for x in h["transactions"]],
           ["M-1", "M-2", "M-3", "M-4", "M-5"])
        eq("  total and paging", (h["total"], h["page"], h["per_page"],
                                 h["has_more"]), (5, 1, 50, False))
        eq("  each state reads as itself",
           [x["state"] for x in h["transactions"]],
           ["pending", "pending", "confirmed", "rejected", "cancelled"])
        eq("  the reason and Origin travel, a Cancelled row's reason too",
           [(x["reason"], x["origin"]) for x in h["transactions"][2:5]],
           [("", "desktop"), ("wrong laptop", "mobile"),
            ("never left the store", "")])
        for state, want in (("confirmed", ["M-3"]), ("rejected", ["M-4"]),
                            ("cancelled", ["M-5"]),
                            ("pending", ["M-1", "M-2"]),
                            ("CONFIRMED", ["M-3"])):
            got = _get(c, "/mobile/v1/history?state=" + state, token
                       ).get_json()["transactions"]
            eq("state=%s" % state, [x["asset_number"] for x in got], want)
        # the other Engineer sees none of it, "every Engineer's history"
        # Permission or not: nothing in the request names a person.
        other = _login(c, "Carol Evans", "mahpw1").get_json()["token"]
        eq("another Engineer's history is theirs",
           [x["asset_number"] for x in _get(
               c, "/mobile/v1/history?member=Brian%20Dawson", other
           ).get_json()["transactions"]], ["O-1"])
    finally:
        _restore(clock_was)


def check_history_is_paged_and_stops_at_ninety_days():
    head("history paging and the 90-day bound (#286)")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    M.server_mobile.clock = _Clock()
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        for i in range(120):                   # 120 rows over 60 days
            _txn(db, "Brian Dawson", "P-%03d" % i, ago_days=i // 2,
                 serial_number="S%d" % i)
        _txn(db, "Brian Dawson", "OLD-1", ago_days=91)
        edge = _txn(db, "Brian Dawson", "EDGE", ago_days=89)
        token = _login(c, "Brian Dawson", "amrpw1").get_json()["token"]
        p1 = _get(c, "/mobile/v1/history", token).get_json()
        p2 = _get(c, "/mobile/v1/history?page=2", token).get_json()
        p3 = _get(c, "/mobile/v1/history?page=3", token).get_json()
        eq("page 1 is fifty, more to come",
           (len(p1["transactions"]), p1["total"], p1["has_more"]),
           (50, 121, True))
        eq("page 2 is fifty, more to come",
           (len(p2["transactions"]), p2["page"], p2["has_more"]),
           (50, 2, True))
        eq("page 3 is the last twenty-one",
           (len(p3["transactions"]), p3["has_more"]), (21, False))
        ids = [x["id"] for p in (p1, p2, p3) for x in p["transactions"]]
        eq("no row is on two pages and none is missed", len(set(ids)), 121)
        stamps = [x["timestamp"] for p in (p1, p2, p3)
                  for x in p["transactions"]]
        eq("newest first throughout", stamps, sorted(stamps, reverse=True))
        eq("a row 91 days old is not there",
           "OLD-1" in [x["asset_number"] for p in (p1, p2, p3)
                       for x in p["transactions"]], False)
        eq("a row 89 days old is", edge in ids, True)
        eq("a page that is not a number is page 1",
           _get(c, "/mobile/v1/history?page=x", token).get_json()["page"], 1)
        eq("a page past the end is empty, not an error",
           _get(c, "/mobile/v1/history?page=9", token
                ).get_json()["transactions"], [])
    finally:
        _restore(clock_was)


def check_a_phone_confirms_and_rejects_only_its_own_row():
    head("confirm and reject over the phone (#286)")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        _engineer(c, db, "Carol Evans", "mahpw1")
        a = _txn(db, "Brian Dawson", "M-1")
        b = _txn(db, "Brian Dawson", "M-2")
        theirs = _txn(db, "Carol Evans", "O-1")
        token = _login(c, "Brian Dawson", "amrpw1").get_json()["token"]
        absent = _post(c, "/mobile/v1/confirm/99999", token)
        r = _post(c, "/mobile/v1/confirm/%d" % theirs, token)
        eq("another Engineer's row to confirm is 404",
           (r.status_code, r.get_json()), (404, absent.get_json()))
        eq("  the same answer as a row that is not there", absent.status_code,
           404)
        r = _post(c, "/mobile/v1/reject/%d" % theirs, token, {"reason": "x"})
        eq("another Engineer's row to reject is 404",
           (r.status_code, r.get_json()), (404, absent.get_json()))
        eq("  and the row is untouched",
           (_txn_row(db, theirs)["confirmed"], _txn_row(db, theirs)["rejected"],
            _txn_row(db, theirs)["origin"]), (0, 0, None))
        eq("a rejection with no reason is 400, whoever's row",
           (_post(c, "/mobile/v1/reject/%d" % a, token, {"reason": "  "}
                  ).status_code,
            _post(c, "/mobile/v1/reject/%d" % a, token).status_code),
           (400, 400))
        eq("  and the row is still Pending", _txn_row(db, a)["rejected"], 0)

        r = _post(c, "/mobile/v1/confirm/%d" % a, token)
        eq("confirm own", (r.status_code, r.get_json()),
           (200, {"status": "confirmed"}))
        row = _txn_row(db, a)
        eq("  Origin mobile and the row is Confirmed",
           (row["confirmed"], row["origin"], bool(row["confirmed_at"])),
           (1, "mobile", True))
        ev = _log_rows(db, "transaction.confirmed")[-1]
        eq("  the System Log names the Engineer and the Origin",
           (ev["actor"], ev["detail"], ev["data"]),
           ("Brian Dawson", "#%d" % a,
            '{"engineer": "Brian Dawson", "origin": "mobile"}'))
        eq("confirming it again is 409 not_pending",
           (_post(c, "/mobile/v1/confirm/%d" % a, token).status_code,
            _post(c, "/mobile/v1/confirm/%d" % a, token
                  ).get_json()["code"]), (409, "not_pending"))
        eq("  and the Origin stays", _txn_row(db, a)["origin"], "mobile")

        r = _post(c, "/mobile/v1/reject/%d" % b, token,
                  {"reason": "r" * 700})
        eq("reject own", (r.status_code, r.get_json()),
           (200, {"status": "rejected"}))
        row = _txn_row(db, b)
        eq("  Origin mobile, Rejected, reason cut as the desktop cuts it",
           (row["rejected"], row["origin"], len(row["rejection_reason"])),
           (1, "mobile", 500))
        ev = _log_rows(db, "transaction.rejected")[-1]
        eq("  the System Log names the Engineer and the Origin",
           (ev["actor"], ev["level"], ev["data"]),
           ("Brian Dawson", "warn",
            '{"engineer": "Brian Dawson", "origin": "mobile"}'))
        eq("  a Cancelled row cannot be confirmed over the phone",
           _post(c, "/mobile/v1/confirm/%d" % _txn(
               db, "Brian Dawson", "M-9", cancelled=1), token).status_code, 409)
        eq("the desktop route still writes desktop",
           (c.post("/confirm/%d" % theirs,
                   headers=DS("Carol Evans")).status_code,
            _txn_row(db, theirs)["origin"]), (200, "desktop"))
    finally:
        _restore(clock_was)


def check_a_column_added_to_transactions_does_not_reach_the_phone():
    """ADR-0023: the wire is a field list, not the row."""
    head("a new column does not leak (#286)")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        conn = sqlite3.connect(db)
        conn.execute("ALTER TABLE transactions ADD COLUMN"
                     " leak_canary TEXT DEFAULT 'LEAK'")
        conn.commit()
        conn.close()
        tid = _txn(db, "Brian Dawson", "M-1")
        token = _login(c, "Brian Dawson", "amrpw1").get_json()["token"]
        for label, r in (("pending", _get(c, "/mobile/v1/pending", token)),
                         ("history", _get(c, "/mobile/v1/history", token))):
            eq("%s has the canary column on the desktop's row only" % label,
               ("leak_canary" in r.get_data(as_text=True),
                "LEAK" in r.get_data(as_text=True)), (False, False))
        eq("  while the desktop route does carry it (the check can see one)",
           "leak_canary" in c.get("/transactions", headers=SK()).get_data(as_text=True),
           True)
        eq("  and the row is that row", _txn_row(db, tid)["leak_canary"],
           "LEAK")
    finally:
        _restore(clock_was)


def check_an_ended_or_expired_session_opens_no_transaction_route():
    head("401 on the Transaction routes (#286)")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    clock = _Clock()
    M.server_mobile.clock = clock
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        tid = _txn(db, "Brian Dawson", "M-1")
        revoked, expired = _signed_in(c, db, "Brian Dawson", "amrpw1", n=2)
        conn = sqlite3.connect(db)
        conn.execute("DELETE FROM mobile_sessions WHERE phone_model='Phone 0'")
        conn.commit()
        conn.close()
        clock.advance(hours=23)
        eq("a day from last use still opens", _get(
            c, "/mobile/v1/pending", expired).status_code, 200)
        clock.advance(hours=25)
        for label, token in (("revoked", revoked), ("expired", expired)):
            for what, r in (
                    ("pending", _get(c, "/mobile/v1/pending", token)),
                    ("history", _get(c, "/mobile/v1/history", token)),
                    ("confirm", _post(c, "/mobile/v1/confirm/%d" % tid,
                                      token)),
                    ("reject", _post(c, "/mobile/v1/reject/%d" % tid, token,
                                     {"reason": "x"}))):
                eq("%s token, %s" % (label, what),
                   (r.status_code, r.get_json()["code"]), (401, "no_session"))
        eq("  and nothing was decided", _txn_row(db, tid)["origin"], None)
    finally:
        _restore(clock_was)


def check_a_temporary_session_cannot_read_or_answer_a_transaction():
    head("Temporary session and the Transaction routes (#286)")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1", temporary=True)
        tid = _txn(db, "Brian Dawson", "M-1")
        token = _login(c, "Brian Dawson", "amrpw1").get_json()["token"]
        for path, r in (("pending", _get(c, "/mobile/v1/pending", token)),
                        ("history", _get(c, "/mobile/v1/history", token)),
                        ("confirm", _post(c, "/mobile/v1/confirm/%d" % tid,
                                          token))):
            eq(path, (r.status_code, r.get_json()["code"]),
               (403, "password_change_required"))
        eq("  nothing was decided", _txn_row(db, tid)["origin"], None)
    finally:
        _restore(clock_was)


# ── the Storekeeper Session (ADR-0027, #299) ─────────────────────────────────
# The same table again, origin 'storekeeper' and member_id 0, opened at
# POST /auth/session by the admin password alone and required on POST
# /transactions, /stats and /export since #303. GET /transactions
# answers by whichever credential arrives. HTTP throughout but for the
# password read, which is HTTPS only.

def _sk(c, password, client_id="STORE-1"):
    return c.post("/auth/session", json={"storekeeper": True,
                                         "password": password,
                                         "client_id": client_id})


def _sktok(c, client_id="STORE-1"):
    r = _sk(c, "admin", client_id)
    assert r.status_code == 200, r.get_json()
    return r.get_json()["token"]


def _sk_rows(db):
    return [s for s in _sessions(db) if s["origin"] == "storekeeper"]


def _movement(c, token, asset):
    return _post(c, "/transactions", token,
                 {"team_member": "Brian Dawson", "direction": "Out Store",
                  "asset_type": "Laptop", "asset_number": asset}, https=False)


def check_a_storekeeper_session_is_opened_by_the_admin_password_alone():
    """Admin password: one row, no Engineer. Own or Capability Password: no."""
    head("a Storekeeper Session is opened (ADR-0027)")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        M.ADMIN_CFG["capability_hashes"] = {
            "manage_records": stored_form("mrpw01")}
        r = _sk(c, "admin")
        eq("the admin password opens one", r.status_code, 200)
        eq("  answering the token alone", sorted(r.get_json()), ["token"])
        eq("  stored as its hash, origin storekeeper, member 0, at that "
           "Client",
           [(s["member_id"], s["client_id"], s["token_hash"])
            for s in _sk_rows(db)],
           [(0, "STORE-1", hashlib.sha256(
               r.get_json()["token"].encode()).hexdigest())])
        ev = _log_rows(db, "storekeeper_session.opened")
        eq("  as one storekeeper_session.opened by the Admin, naming the "
           "Client", [(e["actor"], "STORE-1" in e["detail"]) for e in ev],
           [("Admin", True)])

        n = len(_sessions(db))
        eq("an Own Password is bad_password",
           _code(_sk(c, "amrpw1")), (401, "bad_password"))
        eq("a Capability Password is bad_password",
           _code(_sk(c, "mrpw01")), (401, "bad_password"))
        eq("no password is bad_password",
           _code(c.post("/auth/session", json={"storekeeper": True})),
           (401, "bad_password"))
        eq("  and none of those opened one", len(_sessions(db)), n)
        eq("storekeeper: true with a name is still the Storekeeper branch",
           _code(c.post("/auth/session", json={
               "storekeeper": True, "name": "Brian Dawson",
               "password": "amrpw1"})), (401, "bad_password"))

        first = _sk_rows(db)[0]["token_hash"]
        _sktok(c, "STORE-2")
        eq("a second one ends the first: one at a time",
           [(s["client_id"], s["token_hash"] == first)
            for s in _sk_rows(db)], [("STORE-2", False)])
        eq("  and says so",
           "ended the one before" in _log_rows(
               db, "storekeeper_session.opened")[-1]["detail"], True)
    finally:
        _restore(clock_was)


def check_the_storekeeper_routes_check_a_storekeeper_session_when_sent():
    """Good token served; a bad token and no token refused (#303)."""
    head("POST /transactions, /stats and /export with a Storekeeper Session")
    from server_checks.stage import _blank_lookup
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    M.server_mobile.clock = _Clock()
    try:
        _blank_lookup()
        _engineer(c, db, "Brian Dawson", "amrpw1")
        old = _sktok(c)
        tok = _sktok(c)
        desk = _dtok(c, "Brian Dawson", "amrpw1")
        phone = _signed_in(c, db, "Brian Dawson", "amrpw1")[0]
        eq("a Storekeeper Session records a Transaction",
           _movement(c, tok, "SK-1").status_code, 201)
        for path in ("/stats", "/export"):
            eq("  and reads %s" % path,
               _get(c, path, tok, https=False).status_code, 200)
        M.server_mobile.clock.advance(days=400)
        eq("a year unused, it still records one",
           _movement(c, tok, "SK-2").status_code, 201)
        for label, bad_tok in (("the token a second one replaced", old),
                               ("a Desktop Session's token", desk),
                               ("a Mobile Session's token", phone),
                               ("a made-up token", "not-a-token")):
            eq("%s is session_required on POST /transactions" % label,
               _code(_movement(c, bad_tok, "SK-X")),
               (401, "session_required"))
            for path in ("/stats", "/export"):
                eq("  and on %s" % path,
                   _code(_get(c, path, bad_tok, https=False)),
                   (401, "session_required"))
        eq("  and no refused write was recorded",
           sorted(r["asset_number"] for r in
                  _get(c, "/export", tok, https=False).get_json()),
           ["SK-1", "SK-2"])
        eq("a Storekeeper token does not open a desktop route",
           _code(_get(c, "/pending/Brian Dawson", tok, https=False)),
           (401, "session_required"))
        eq("  nor log off as a Desktop Session",
           _code(_post(c, "/auth/logout", tok, https=False)),
           (401, "session_required"))
        eq("  nor a phone's route", _code(_get(c, "/mobile/v1/pending", tok)),
           (401, "no_session"))

        eq("no token: POST /transactions is session_required",
           _code(_movement(c, None, "SK-3")), (401, "session_required"))
        for path in ("/stats", "/export"):
            eq("no token: %s is session_required" % path,
               _code(c.get(path)), (401, "session_required"))

        eq("revoking reports one ended",
           M.server_mobile.end_storekeeper_session(), 1)
        eq("  as one storekeeper_session.revoked at warn",
           [(e["actor"], e["level"])
            for e in _log_rows(db, "storekeeper_session.revoked")],
           [("Admin", "warn")])
        eq("  and the revoked token is session_required",
           _code(_movement(c, tok, "SK-4")), (401, "session_required"))
        eq("revoking with none says nothing",
           (M.server_mobile.end_storekeeper_session(),
            len(_log_rows(db, "storekeeper_session.revoked"))), (0, 1))
        eq("/health says this server issues one",
           c.get("/health").get_json().get("storekeeper_session"), True)
    finally:
        _restore(clock_was)


def check_get_transactions_answers_by_credential():
    """Storekeeper all, Desktop own or all by Permission, password all, nothing none."""
    head("GET /transactions answers by credential (ADR-0027)")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        M.ADMIN_CFG["capability_hashes"] = {
            "manage_records": stored_form("mrpw01"),
            "server_settings": stored_form("sspw01")}
        _engineer(c, db, "Brian Dawson", "amrpw1")
        _engineer(c, db, "Carol Evans", "mahpw1")
        brian = {_txn(db, "Brian Dawson", "A-1"), _txn(db, "Brian Dawson", "A-2")}
        mah = {_txn(db, "Carol Evans", "M-1")}
        every = brian | mah

        def ids(r):
            assert r.status_code == 200, (r.status_code, r.get_json())
            return {t["id"] for t in r.get_json()}

        def read(token=None, query="", body=None, https=False):
            h = {"Authorization": "Bearer %s" % token} if token else {}
            kw = {"base_url": HTTPS} if https else {}
            return c.get("/transactions" + query, headers=h, json=body, **kw)

        eq("a Storekeeper Session reads every row",
           ids(read(_sktok(c))), every)

        desk = _dtok(c, "Brian Dawson", "amrpw1")
        eq("a Desktop Session reads its own Engineer's",
           ids(read(desk)), brian)
        eq("  and asking for itself by name is the same",
           ids(read(desk, "?member=brian dawson")), brian)
        eq("  another Engineer's member= is not_permitted",
           _code(read(desk, "?member=Carol Evans")), (403, "not_permitted"))

        r = c.post("/members", json={"password": "admin",
                                     "name": "Brian Dawson",
                                     "profile": "custom",
                                     "permissions": ["view_all_history"]})
        assert r.status_code == 200, r.get_json()
        eq("with view_all_history a Desktop Session reads every row",
           ids(read(desk)), every)
        eq("  and another Engineer's by member=",
           ids(read(desk, "?member=Carol Evans")), mah)

        eq("a Mobile Session's token is session_required",
           _code(read(_signed_in(c, db, "Brian Dawson", "amrpw1")[0])),
           (401, "session_required"))
        eq("a made-up token is session_required",
           _code(read("not-a-token")), (401, "session_required"))

        eq("the admin password over HTTPS reads every row",
           ids(read(body={"password": "admin"}, https=True)), every)
        eq("the Manage Transaction History password over HTTPS too",
           ids(read(body={"password": "mrpw01"}, https=True)), every)
        eq("  written down as a remote.action",
           len(_log_rows(db, "remote.action")) >= 1, True)
        eq("another Capability Password is bad_password",
           _code(read(body={"password": "sspw01"}, https=True)),
           (401, "bad_password"))
        eq("a wrong password is bad_password",
           _code(read(body={"password": "nope"}, https=True)),
           (401, "bad_password"))
        eq("a password over plain HTTP is insecure",
           _code(read(body={"password": "admin"})), (403, "insecure"))

        eq("no credential at all is session_required",
           _code(read()), (401, "session_required"))
        eq("  member= or not",
           _code(read(query="?member=Carol Evans")),
           (401, "session_required"))
    finally:
        _restore(clock_was)


def check_no_engineer_ending_reaches_the_storekeeper_session():
    """member_id 0: Engineer endings, Manage Users and the sweep pass it by."""
    head("the Storekeeper Session belongs to no Engineer")
    import gui_users as U
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    M.server_mobile.clock = _Clock()
    try:
        _engineer(c, db, "Brian Dawson", "amrpw1")
        tok = _sktok(c)
        brian = _member_id(db, "Brian Dawson")
        _signed_in(c, db, "Brian Dawson", "amrpw1")
        _dtok(c, "Brian Dawson", "amrpw1")
        eq("Manage Users lists the Engineer's two and not the store's",
           sorted(s["phone_model"] for s in U._mobile_sessions(M, brian)),
           ["", "Phone 0"])
        eq("revoking the Engineer's sessions ends two",
           U._revoke_mobile_sessions(M, brian, "Brian Dawson"), 2)
        r = c.post("/members", json={"password": "admin",
                                     "name": "Brian Dawson",
                                     "member_password": "newpw1"})
        assert r.status_code == 200, r.get_json()
        r = c.post("/members/delete", json={"password": "admin",
                                            "name": "Brian Dawson"})
        eq("removing the Engineer", r.status_code, 200)
        M.server_mobile.clock.advance(days=30)
        _engineer(c, db, "Carol Evans", "mahpw1")
        _signed_in(c, db, "Carol Evans", "mahpw1")  # sweeps idle sessions
        M.ADMIN_CFG["password_hash"] = stored_form("admin2")
        eq("  and after all of that, a day-long sweep and the admin "
           "password changing, the Storekeeper's still records",
           _get(c, "/stats", tok, https=False).status_code, 200)
        eq("  its row untouched", len(_sk_rows(db)), 1)
    finally:
        _restore(clock_was)


# ── The Storekeeper's routes require a Storekeeper Session (ADR-0027, #303) ───

def check_the_storekeepers_routes_refuse_a_request_with_no_token():
    """No token refused on the three, whatever an old config says. A token checked."""
    head("The Storekeeper's routes require a Storekeeper Session (#303)")
    from server_checks.stage import _blank_lookup
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    cfg_was = (read_server_cfg() if os.path.exists(M.SERVER_CFG_PATH)
               else None)
    try:
        _blank_lookup()
        _engineer(c, db, "Brian Dawson", "amrpw1")
        tok = _sktok(c)
        # #302's key, left behind in a server_config.json written before #303:
        # neither value reopens the open form.
        for left in ({}, {"require_storekeeper_session": False},
                     {"require_storekeeper_session": True}):
            write_server_cfg(left)
            label = "with %s" % (left or "no key")
            eq("%s: POST /transactions with no token is session_required"
               % label, _code(_movement(c, None, "SK-0")),
               (401, "session_required"))
            for path in ("/stats", "/export"):
                eq("  %s with no token is session_required" % path,
                   _code(c.get(path)), (401, "session_required"))
        eq("  and the refused write was not recorded",
           _get(c, "/export", tok, https=False).get_json(), [])
        eq("a Storekeeper Session is served",
           _movement(c, tok, "SK-1").status_code, 201)
        for path in ("/stats", "/export"):
            eq("  and reads %s" % path,
               _get(c, path, tok, https=False).status_code, 200)
        eq("a bad token is refused",
           _code(_movement(c, "nope", "SK-X")), (401, "session_required"))
        eq("  and so is a Desktop Session's",
           _code(_movement(c, _dtok(c, "Brian Dawson", "amrpw1"), "SK-X")),
           (401, "session_required"))
        eq("  and a Storekeeper Session opens no Desktop route",
           _code(_get(c, "/pending/Brian Dawson", tok, https=False)),
           (401, "session_required"))
        eq("POST /admin/storekeeper_session is gone",
           c.post("/admin/storekeeper_session", base_url=HTTPS,
                  json={"password": "admin", "required": False})
           .status_code, 404)
        eq("Require a Storekeeper Session is gone from the server",
           hasattr(M, "_require_storekeeper_session"), False)
        eq("the three declare a Storekeeper Session, not optional",
           [M.ROUTE_DOORS.get(v) for v in
            ("create_transaction", "get_stats", "export_all")],
           [(M.DOOR_STOREKEEPER, "", False)] * 3)
    finally:
        if cfg_was is None:
            os.remove(M.SERVER_CFG_PATH)
        else:
            write_server_cfg(cfg_was)
        _restore(clock_was)


def check_get_transactions_refuses_a_request_with_no_credential():
    """No credential is refused, whatever an old config says. Each credential reads."""
    head("GET /transactions requires a credential (#298)")
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    cfg_was = (read_server_cfg() if os.path.exists(M.SERVER_CFG_PATH)
               else None)
    try:
        M.ADMIN_CFG["capability_hashes"] = {
            "manage_records": stored_form("mrpw01")}
        _engineer(c, db, "Brian Dawson", "amrpw1")
        mine = _txn(db, "Brian Dawson", "A-1")
        sk = _sktok(c)
        desk = _dtok(c, "Brian Dawson", "amrpw1")

        def read(token=None, body=None, https=False):
            h = {"Authorization": "Bearer %s" % token} if token else {}
            kw = {"base_url": HTTPS} if https else {}
            return c.get("/transactions", headers=h, json=body, **kw)

        for left in ({}, {"require_desktop_session": False,
                          "require_storekeeper_session": False},
                     {"require_desktop_session": True}):
            write_server_cfg(left)
            eq("with %s: no credential is session_required"
               % (left or "no key"), _code(read()),
               (401, "session_required"))
        eq("a Storekeeper Session reads",
           [t["id"] for t in read(sk).get_json()], [mine])
        eq("  a Desktop Session reads",
           [t["id"] for t in read(desk).get_json()], [mine])
        eq("  the admin password over HTTPS reads",
           read(body={"password": "admin"}, https=True).status_code, 200)
        eq("  the Manage Transaction History password too",
           read(body={"password": "mrpw01"}, https=True).status_code, 200)
        eq("  and a wrong password is still bad_password, not session_required",
           _code(read(body={"password": "nope"}, https=True)),
           (401, "bad_password"))
    finally:
        if cfg_was is None:
            os.remove(M.SERVER_CFG_PATH)
        else:
            write_server_cfg(cfg_was)
        _restore(clock_was)


def check_the_storekeeper_session_column_names_its_client():
    """The Client that holds the Storekeeper Session, joined on client_id."""
    head("Which Client holds the Storekeeper Session (#302)")
    import gui_clients as G
    db, c = _fresh()
    clock_was = M.server_mobile.clock
    try:
        _clients(db, [("S-HELD", "Storekeeper", 1),
                      ("S-NONE", "Storekeeper", 2),
                      ("N-1", "Notifier", 0)])
        eq("none holds one yet", M._storekeeper_session_clients(), set())
        _sktok(c, "S-HELD")
        eq("a Storekeeper Session at one names that Client",
           M._storekeeper_session_clients(), {"S-HELD"})
        _engineer(c, db, "Brian Dawson", "amrpw1")
        _dtok(c, "Brian Dawson", "amrpw1", client_id="N-1")
        eq("  and a Desktop Session is not in it",
           M._storekeeper_session_clients(), {"S-HELD"})
        eq("Connected Clients says yes, no, and nothing for a Notifier",
           (G._storekeeper_cell("Storekeeper", True),
            G._storekeeper_cell("Storekeeper", False),
            G._storekeeper_cell("Notifier", False)), ("yes", "no", "—"))
        eq("Revoke ends the row", M.server_mobile.end_storekeeper_session(
            actor="Admin (Server GUI)"), 1)
        eq("  and the column follows", M._storekeeper_session_clients(),
           set())
    finally:
        _restore(clock_was)
