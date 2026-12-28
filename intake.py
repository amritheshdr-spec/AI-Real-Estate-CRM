from urllib.request import Request, urlopen

import json

from setup_lab import KEY


# Simulated customer enquiry
event = {

    "event": "portal-042",

    "alias": "Ria",

    "area": "JVC",

    "purpose": "Rent",

    "beds": 2,

    "budget": 85000

}


# Send enquiry to the CRM
req = Request(

    "http://127.0.0.1:8000/leads",

    json.dumps(event).encode(),

    {

        "Content-Type": "application/json",

        "Authorization":
            "Bearer " + KEY.read_text().strip()

    }

)


# Display the response
with urlopen(req, timeout=10) as response:

    print(json.load(response))