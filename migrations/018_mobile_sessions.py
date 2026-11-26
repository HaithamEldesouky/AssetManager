"""The Mobile Sessions an Engineer's phone holds.

Creates one table:

    mobile_sessions   one row per phone signed in, deleted when the session
                      ends

A phone cannot send the Own Password on every request (a lost phone would leak a
password the Engineer may use elsewhere) and cannot send nothing, as the desktop
does (anyone on the network could then use the routes). So it holds a token the
server checks each time - ADR-0024.

`token_hash` is the SHA-256 of the token and the only form of it kept: the token
itself is returned once, at sign-in, and exists nowhere on the server after
that. `member_id` is `team_members.id` and not a name, so a Rename does not end
a session (ADR-0016); it is not a declared foreign key, for the reason
`client_commands.client_id` is not one. `last_used_at` is what the one-day
lifetime is measured from, and every authenticated request moves it.
`cert_fingerprint` is the certificate the phone last said it verified against,
for the Admin to read in Manage Users when a certificate is about to rotate
(ADR-0023). `temporary` is 1 where the session was issued against a Temporary
Own Password and may call only the change-password route.

**There is no revoked flag.** A session that has ended is deleted: the System
Log (`mobile.logout`, `mobile.revoked`) is the record that it existed, and a
flag would be a second copy of what a missing row already says.
"""

NAME = "mobile_sessions"

SCHEMA = """CREATE TABLE IF NOT EXISTS mobile_sessions (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash       TEXT NOT NULL UNIQUE,
    member_id        INTEGER NOT NULL,
    phone_model      TEXT DEFAULT '',
    created_at       TEXT NOT NULL,
    last_used_at     TEXT NOT NULL,
    cert_fingerprint TEXT DEFAULT '',
    temporary        INTEGER DEFAULT 0
)"""

INDEX = ("CREATE INDEX IF NOT EXISTS idx_mobile_sessions_member"
         " ON mobile_sessions (member_id)")


def up(conn):
    conn.execute(SCHEMA)
    # Every ending but a logout deletes by Engineer.
    conn.execute(INDEX)


def down(conn):
    """Drops the index only. The table is kept.

    A downgrade never drops a table: an older build never queries
    `mobile_sessions`, so keeping it costs that build nothing. Every session in
    it is a token an Engineer's phone still holds, and dropping them would sign
    every phone out without a System Log entry saying why. The index is a pure
    performance artefact, so reversing that is what a `down()` is for.
    """
    conn.execute("DROP INDEX IF EXISTS idx_mobile_sessions_member")
