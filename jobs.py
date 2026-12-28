import csv
import sqlite3
import sys
import time

from datetime import datetime, timezone

from contextlib import closing

from store import DB, reminders, session


# Create a database backup
def backup():

    name = datetime.now(
        timezone.utc
    ).strftime(
        "backup-%Y%m%d-%H%M%S.db"
    )

    path = DB.with_name(name)

    with path.open("xb"):

        pass

    with closing(sqlite3.connect(DB)) as source:

        with closing(sqlite3.connect(path)) as destination:

            source.backup(destination)

            result = destination.execute(
                "PRAGMA integrity_check"
            ).fetchone()[0]

            if result != "ok":

                raise RuntimeError(
                    "Backup verification failed"
                )

    print("Backup created:", path)


# Generate a sales report
def report():

    path = DB.with_name("pipeline.csv")

    with session() as db:

        with path.open(
            "w",
            newline="",
            encoding="utf-8"
        ) as file:

            rows = db.execute("""

                SELECT

                    l.id,

                    l.area,

                    l.purpose,

                    l.budget,

                    l.owner,

                    l.stage,

                    l.created,

                    d.ref,

                    d.amount,

                    d.fee,

                    d.stamp

                FROM leads l

                LEFT JOIN deals d

                ON d.lead = l.id

                ORDER BY l.id

            """)

            writer = csv.writer(file)

            writer.writerow([

                column[0]

                for column in rows.description

            ])

            writer.writerows(rows)

    print("Report created:", path)


# Check for overdue enquiries every minute
def worker():

    while True:

        count = reminders()

        print(

            datetime.now(),

            "New overdue alerts:",

            count,

            flush=True

        )

        time.sleep(60)


# Select a task
if __name__ == "__main__":

    tasks = {

        "backup": backup,

        "report": report,

        "worker": worker,

        "once": lambda: print(reminders())

    }

    if len(sys.argv) != 2 or sys.argv[1] not in tasks:

        sys.exit(
            "Choose backup, report, once or worker"
        )

    tasks[sys.argv[1]]()