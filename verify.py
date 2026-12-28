import os
import json
import csv
import sys
import socket
import subprocess
import tempfile
import time
import io

from datetime import datetime, timedelta

from urllib.request import Request, urlopen

from urllib.error import HTTPError

from unittest.mock import patch


# Check test results
def check(value, label):

    if not value:

        raise RuntimeError(label)

    print("PASS:", label)


# Send requests to the test server
def call(path, data=None, code=200, auth=True):

    headers = {

        "Content-Type": "application/json"

    }

    if auth:

        headers["Authorization"] = (

            "Bearer " + KEY.read_text().strip()

        )

    body = (

        json.dumps(data).encode()

        if data is not None

        else None

    )

    req = Request(

        url + path,

        body,

        headers

    )

    try:

        with urlopen(req, timeout=10) as response:

            actual = response.status

            result = json.load(response)

    except HTTPError as error:

        actual = error.code

        result = json.load(error)

    check(

        actual == code,

        path + " expects " + str(code)

    )

    return result


# Run application tests
def exercise():

    # Test access protection
    call(

        "/board",

        code=401,

        auth=False

    )

    sam = {

        "event": "web-001",

        "alias": "Sam",

        "area": "Dubai Marina",

        "purpose": "Buy",

        "beds": 2,

        "budget": 1500000

    }

    # Test invalid customer information
    call(

        "/leads",

        dict(sam, beds=-1),

        422

    )

    # Test customer registration
    call("/leads", sam)

    # Test duplicate prevention
    check(

        call("/leads", sam)["replay"],

        "Duplicate prevention"

    )

    # Test conflicting event
    call(

        "/leads",

        dict(sam, budget=1),

        409

    )

    # Add another customer
    call(

        "/leads",

        dict(

            sam,

            event="web-002",

            alias="Kai"

        )

    )

    # Test property matching
    rows = call("/board")["leads"]

    check(

        len(rows) == 2

        and [

            h["ref"]

            for h in rows[0]["matches"]

        ] == ["M1"],

        "Property matching"

    )

    # Test overdue alerts
    with store.session(True) as db:

        db.execute(

            "UPDATE leads SET due=0"

        )

    check(

        store.reminders() == 2

        and store.reminders() == 0,

        "Automatic reminders"

    )

    # Test invalid sales stage
    call(

        "/move/1",

        {"stage": "Won"},

        409

    )

    # Contact both customers
    for key in ("1", "2"):

        call(

            "/move/" + key,

            {"stage": "Contacted"}

        )

    # Create a future viewing
    date = (

        datetime.now() + timedelta(days=2)

    ).strftime("%Y-%m-%d")

    visit = {

        "stage": "Viewing",

        "ref": "M1",

        "slot": date + "T10:00"

    }

    call("/move/1", visit)

    # Test double-booking prevention
    call("/move/2", visit, 409)

    # Test offer stage
    call(

        "/move/1",

        {"stage": "Offer"}

    )

    # Test price above budget
    call(

        "/move/1",

        {

            "stage": "Won",

            "amount": 1550000

        },

        422

    )

    # Test successful deal
    call(

        "/move/1",

        {

            "stage": "Won",

            "amount": 1450000

        }

    )

    # Test repeated deal closing
    call(

        "/move/1",

        {

            "stage": "Won",

            "amount": 1450000

        },

        409

    )

    # Test sold property removal
    rows = call("/board")["leads"]

    check(

        rows[0]["stage"] == "Contacted"

        and not rows[0]["matches"],

        "Sold property removed"

    )

    # Test report and backup
    jobs.report()

    jobs.backup()

    with (KEY.parent / "pipeline.csv").open() as file:

        check(

            next(csv.DictReader(file))["fee"] == "29000",

            "Commission calculation"

        )

    # Test AI response format with simulated data
    with patch("assistant_ai.urlopen") as mock:

        reply = json.dumps({

            "area": "JVC",

            "purpose": "Rent",

            "beds": 2,

            "budget": 85000

        })

        body = json.dumps({

            "response": reply

        }).encode()

        mock.return_value = io.BytesIO(body)

        import assistant_ai

        check(

            assistant_ai.extract("sample")["budget"] == 85000,

            "AI response format"

        )


if __name__ == "__main__":

    # Use a separate temporary test database
    with tempfile.TemporaryDirectory() as folder:

        os.environ["CRM_DATA"] = folder

        from setup_lab import prepare, KEY, ROOT

        import store
        import jobs

        prepare()

        store.install()

        # Find an available port
        with socket.socket() as sock:

            sock.bind(("127.0.0.1", 0))

            port = str(sock.getsockname()[1])

        url = "http://127.0.0.1:" + port

        command = [

            sys.executable,

            "-m",

            "uvicorn",

            "app:app",

            "--host",

            "127.0.0.1",

            "--port",

            port,

            "--log-level",

            "error"

        ]

        server = subprocess.Popen(

            command,

            cwd=ROOT

        )

        try:

            for _ in range(100):

                try:

                    call("/health")

                    break

                except OSError:

                    time.sleep(0.2)

            else:

                raise RuntimeError(
                    "Server startup failed"
                )

            exercise()

        finally:

            server.terminate()

            server.wait(timeout=10)

    print("ALL CHECKS PASSED")
    