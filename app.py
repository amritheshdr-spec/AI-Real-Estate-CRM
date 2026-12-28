import secrets
import sqlite3

from datetime import datetime, timezone, timedelta

from typing import Literal

from fastapi import (
    FastAPI,
    APIRouter,
    Depends,
    Header,
    HTTPException
)

from fastapi.responses import FileResponse

from pydantic import Field

from setup_lab import ROOT, KEY

from store import (
    session,
    clock,
    record,
    matches
)

from assistant_ai import (
    Strict,
    Area,
    Purpose,
    extract,
    suggest
)


# Create FastAPI application
app = FastAPI(
    docs_url=None,
    redoc_url=None,
    openapi_url=None
)


# Read access key
TOKEN = KEY.read_text(
    encoding="ascii"
).strip()


if len(TOKEN) < 32:

    raise RuntimeError("Check access.key")


# Dubai time zone
DUBAI = timezone(
    timedelta(hours=4)
)


# Check the access key
def auth(authorization: str = Header(default="")):

    if not secrets.compare_digest(

        authorization.encode(),

        ("Bearer " + TOKEN).encode()

    ):

        raise HTTPException(
            401,
            "Check your access key"
        )


api = APIRouter(
    dependencies=[Depends(auth)]
)


# Customer information
class Lead(Strict):

    event: str = Field(
        pattern=r"^[A-Za-z0-9_-]{3,64}$"
    )

    alias: str = Field(
        pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,29}$"
    )

    area: Area

    purpose: Purpose

    beds: int = Field(
        ge=0,
        le=10
    )

    budget: int = Field(
        gt=0,
        le=1000000000
    )


# Sales pipeline information
class Move(Strict):

    stage: Literal[
        "Contacted",
        "Viewing",
        "Offer",
        "Lost",
        "Won"
    ]

    ref: str = Field(
        default="",
        max_length=12
    )

    slot: str = Field(
        default="",
        max_length=16
    )

    amount: int = Field(
        default=0,
        ge=0,
        le=1000000000
    )


# Customer message
class Message(Strict):

    text: str = Field(
        min_length=1,
        max_length=1000
    )


# Display the CRM dashboard
@app.get("/")
def page():

    return FileResponse(

        ROOT / "index.html",

        headers={
            "Cache-Control": "no-store"
        }

    )


# Check whether the server is working
@app.get("/health")
def health():

    with session() as db:

        db.execute(
            "SELECT id FROM leads LIMIT 1"
        )

    return {"ready": True}


# Find a customer using their ID
def get(db, key):

    row = db.execute(

        "SELECT * FROM leads WHERE id=?",

        (key,)

    ).fetchone()

    if not row:

        raise HTTPException(
            404,
            "Unknown enquiry"
        )

    return row


# Register a customer
@api.post("/leads")
def intake(item: Lead):

    data = item.model_dump()

    with session(True) as db:

        # Check for duplicate enquiries
        old = db.execute(

            "SELECT * FROM leads WHERE event=?",

            (item.event,)

        ).fetchone()

        if old:

            if any(
                old[k] != v
                for k, v in data.items()
            ):

                raise HTTPException(
                    409,
                    "Event reused with different data"
                )

            return {
                "id": old["id"],
                "replay": True
            }

        # Automatically assign a sales agent
        if item.area == "Dubai Marina":

            owner = "Maya"

        else:

            owner = "Omar"

        now = clock()

        # Save customer information
        cur = db.execute("""

            INSERT INTO leads(

                event,
                alias,
                area,
                purpose,
                beds,
                budget,
                owner,
                stage,
                due,
                created

            )

            VALUES(

                :event,
                :alias,
                :area,
                :purpose,
                :beds,
                :budget,
                :owner,
                'New',
                :due,
                :now

            )

        """, dict(

            data,

            owner=owner,

            now=now,

            due=now + 900

        ))

        record(
            db,
            cur.lastrowid,
            "New"
        )

        return {

            "id": cur.lastrowid,

            "replay": False

        }


# Display all dashboard information
@api.get("/board")
def board():

    with session() as db:

        homes = [

            dict(h)

            for h in db.execute(
                "SELECT * FROM homes"
            )

        ]

        leads = []

        for row in db.execute(
            "SELECT * FROM leads ORDER BY id DESC"
        ):

            key = (row["id"],)

            log = db.execute("""

                SELECT action, stamp

                FROM history

                WHERE lead=?

                ORDER BY id

            """, key)

            visit = db.execute(

                "SELECT * FROM visits WHERE lead=?",

                key

            ).fetchone()

            deal = db.execute(

                "SELECT * FROM deals WHERE lead=?",

                key

            ).fetchone()

            leads.append(

                dict(

                    row,

                    matches=matches(db, row),

                    history=[
                        dict(r) for r in log
                    ],

                    visit=dict(visit) if visit else None,

                    deal=dict(deal) if deal else None

                )

            )

        return {

            "leads": leads,

            "homes": homes,

            "now": clock()

        }


# Define the sales pipeline
FLOW = {

    "New": ["Contacted", "Lost"],

    "Contacted": ["Viewing", "Lost"],

    "Viewing": ["Offer", "Lost"],

    "Offer": ["Won", "Lost"]

}


# Automatically book a property viewing
def reserve(db, row, move):

    try:

        date = datetime.strptime(

            move.slot,

            "%Y-%m-%dT%H:%M"

        )

        slot = int(

            date.replace(
                tzinfo=DUBAI
            ).timestamp()

        )

    except (ValueError, OverflowError, OSError):

        raise HTTPException(
            422,
            "Enter a valid date and time"
        )

    if date.minute or slot <= clock():

        raise HTTPException(
            422,
            "Choose a future whole hour"
        )

    available = [

        h["ref"]

        for h in matches(db, row)

    ]

    if move.ref not in available:

        raise HTTPException(
            409,
            "Choose an available property"
        )

    try:

        db.execute("""

            INSERT INTO visits

            VALUES(?,?,?,?)

        """, (

            row["id"],

            move.ref,

            row["owner"],

            slot

        ))

    except sqlite3.IntegrityError:

        raise HTTPException(
            409,
            "Agent or property already booked"
        )


# Close a successful deal
def close(db, row, move):

    ref = db.execute(

        "SELECT ref FROM visits WHERE lead=?",

        (row["id"],)

    ).fetchone()["ref"]

    if not 0 < move.amount <= row["budget"]:

        raise HTTPException(
            422,
            "Check the accepted price"
        )

    # Mark property as unavailable
    cur = db.execute("""

        UPDATE homes

        SET active=0

        WHERE active=1 AND ref=?

    """, (ref,))

    if cur.rowcount != 1:

        raise HTTPException(
            409,
            "Property no longer available"
        )

    # Calculate the example 2% commission
    fee = (move.amount * 2 + 50) // 100

    db.execute("""

        INSERT INTO deals

        VALUES(?,?,?,?,?)

    """, (

        row["id"],

        ref,

        move.amount,

        fee,

        clock()

    ))

    # Remove competing reservations
    db.execute("""

        DELETE FROM visits

        WHERE ref=? AND lead<>?

    """, (

        ref,

        row["id"]

    ))


# Update customer sales stage
@api.post("/move/{key}")
def advance(key: int, move: Move):

    with session(True) as db:

        row = get(db, key)

        stage = move.stage

        if stage not in FLOW.get(row["stage"], []):

            raise HTTPException(
                409,
                "Invalid sales stage"
            )

        if stage == "Viewing":

            reserve(db, row, move)

        if stage == "Lost":

            db.execute(

                "DELETE FROM visits WHERE lead=?",

                (key,)

            )

        if stage in ("Offer", "Won"):

            visit = db.execute(

                "SELECT * FROM visits WHERE lead=?",

                (key,)

            ).fetchone()

            if not visit:

                raise HTTPException(
                    409,
                    "Property unavailable. Mark Lost."
                )

        if stage == "Won":

            close(db, row, move)

        db.execute("""

            UPDATE leads

            SET stage=?

            WHERE id=?

        """, (

            stage,

            key

        ))

        record(db, key, stage)

    return {"stage": stage}


# Handle AI errors
def run_ai(fn, data):

    try:

        return fn(data)

    except (OSError, ValueError, KeyError, TypeError):

        raise HTTPException(
            503,
            "AI unavailable. Review manually."
        )


# Extract requirements using AI
@api.post("/extract")
def propose(body: Message):

    return run_ai(
        extract,
        body.text
    )


# Generate a personalized customer reply
@api.post("/draft/{key}")
def draft(key: int):

    with session() as db:

        row = get(db, key)

        if row["stage"] in ("Won", "Lost"):

            raise HTTPException(
                409,
                "Closed enquiry"
            )

        facts = {

            k: row[k]

            for k in (
                "area",
                "purpose",
                "beds",
                "budget"
            )

        }

        facts["matches"] = matches(db, row)[:1]

    return run_ai(
        suggest,
        facts
    )


app.include_router(api)