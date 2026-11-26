"""The Desktop Session, in the Mobile Session's table.

Adds two columns to mobile_sessions:

    origin     'mobile' or 'desktop' - which kind of session the row is
    client_id  the Client a Desktop Session was issued at, '' for a phone's

A desktop Notifier answers with a token issued at logon, the mechanism a phone
already holds (ADR-0026), so the two share one table and one set of endings
rather than a second table that every ending would have to remember.
`client_id` is recorded for the Admin to read and proves nothing: it travels
in plaintext on the open Check-in (ADR-0005).

**Backfill: none.** Every row before this was a phone's, which is what the
default says, so `origin` reads 'mobile' on them without an UPDATE.
"""

NAME = "desktop_sessions"

COLUMNS = (
    ("origin", "TEXT DEFAULT 'mobile'"),
    ("client_id", "TEXT DEFAULT ''"),
)


def _existing(conn):
    return [row[1] for row in
            conn.execute("PRAGMA table_info(mobile_sessions)").fetchall()]


def up(conn):
    cols = _existing(conn)
    for name, decl in COLUMNS:
        if name not in cols:
            conn.execute("ALTER TABLE mobile_sessions ADD COLUMN %s %s"
                         % (name, decl))


def down(conn):
    """No-op: a downgrade never drops a column.

    An older build inserts into mobile_sessions by naming its columns, so it
    ignores these two and its rows take the default. Dropping them would
    turn every Desktop Session into a phone's, which the older build would
    then expire after a day.
    """
    return
