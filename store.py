import sqlite3
import time

from contextlib import contextmanager
from setup_lab import DB


# Connect to the database
@contextmanager
def session(write=False):

    db = sqlite3.connect(DB, timeout=5)

    db.row_factory = sqlite3.Row

    db.execute("PRAGMA foreign_keys=ON")

    try:

        if write:
            db.execute("BEGIN IMMEDIATE")

        else:
            db.execute("BEGIN")

        yield db

        db.commit()

    except Exception:

        db.rollback()

        raise

    finally:

        db.close()


# Create database tables
def install():

    with session(True) as db:

        # Property table
        db.execute("""
            CREATE TABLE IF NOT EXISTS homes(
                ref TEXT PRIMARY KEY,
                area TEXT,
                purpose TEXT,
                beds INTEGER,
                price INTEGER,
                active INTEGER
            )
        """)

        # Customer enquiry table
        db.execute("""
            CREATE TABLE IF NOT EXISTS leads(
                id INTEGER PRIMARY KEY,
                event TEXT UNIQUE,
                alias TEXT,
                area TEXT,
                purpose TEXT,
                beds INTEGER,
                budget INTEGER,
                owner TEXT,
                stage TEXT,
                due INTEGER,
                created INTEGER
            )
        """)

        # Customer activity history
        db.execute("""
            CREATE TABLE IF NOT EXISTS history(
                id INTEGER PRIMARY KEY,
                lead INTEGER REFERENCES leads,
                action TEXT,
                stamp INTEGER,
                UNIQUE(lead, action)
            )
        """)

        # Property viewing appointments
        db.execute("""
            CREATE TABLE IF NOT EXISTS visits(
                lead INTEGER PRIMARY KEY REFERENCES leads,
                ref TEXT REFERENCES homes,
                owner TEXT,
                slot INTEGER,
                UNIQUE(ref, slot),
                UNIQUE(owner, slot)
            )
        """)

        # Completed deals
        db.execute("""
            CREATE TABLE IF NOT EXISTS deals(
                lead INTEGER PRIMARY KEY REFERENCES leads,
                ref TEXT UNIQUE REFERENCES homes,
                amount INTEGER,
                fee INTEGER,
                stamp INTEGER
            )
        """)

        # Create an index for faster searching
        db.execute("""
            CREATE INDEX IF NOT EXISTS queue
            ON leads(stage, due)
        """)

        # Insert fictional properties
        db.executemany("""
            INSERT OR IGNORE INTO homes
            VALUES(?,?,?,?,?,?)
        """, [

            ("M1", "Dubai Marina", "Buy", 2, 1450000, 1),

            ("M2", "Dubai Marina", "Buy", 3, 1650000, 1),

            ("M3", "Dubai Marina", "Buy", 2, 1300000, 0),

            ("R1", "Dubai Marina", "Rent", 2, 120000, 1),

            ("J1", "JVC", "Rent", 2, 85000, 1),

            ("B1", "Business Bay", "Buy", 1, 1100000, 1)

        ])


# Get the current time
def clock():

    return int(time.time())


# Record customer activities
def record(db, lead, action):

    db.execute("""
        INSERT INTO history(lead, action, stamp)
        VALUES(?,?,?)
    """, (lead, action, clock()))


# Automatically match properties
def matches(db, row):

    sql = """
        SELECT ref, beds, price
        FROM homes
        WHERE active = 1
        AND area = ?
        AND purpose = ?
        AND beds >= ?
        AND price <= ?
        ORDER BY price, ref
    """

    args = (
        row["area"],
        row["purpose"],
        row["beds"],
        row["budget"]
    )

    return [
        dict(r)
        for r in db.execute(sql, args)
    ]


# Automatically identify overdue enquiries
def reminders():

    with session(True) as db:

        now = clock()

        cur = db.execute("""
            INSERT OR IGNORE INTO history(
                lead, action, stamp
            )

            SELECT id, 'Overdue', ?

            FROM leads

            WHERE stage = 'New'
            AND due <= ?

        """, (now, now))

        return cur.rowcount


if __name__ == "__main__":

    install()

    print("Database created successfully")

    print("New reminders:", reminders())
    