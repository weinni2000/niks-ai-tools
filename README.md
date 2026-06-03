# Deskline Login Automation

Automates login to [identity.deskline.net](https://identity.deskline.net) and provides a CLI for submitting **Meldezettel (Gästemeldung)** registrations via the Deskline WebClient API.

## Features

- **Interactive login** — Opens a browser, you log in manually, session gets saved
- **Headless auto-login** — Full OIDC flow via Playwright with saved credentials
- **Session management** — Save/load cookies and tokens, test validity
- **Meldezettel submission** — Submit guest registrations via the WebClient API
- **API capture mode** — Monitor network requests for debugging new API formats

## Requirements

- Python 3.8+
- Playwright: `pip install playwright && playwright install chromium`

## Quick Start

```bash
# Interactive login (opens browser window)
python3 deskline_login.py

# Save credentials for automated use
python3 deskline_login.py --save-credentials

# Full headless auto-login
python3 deskline_login.py --auto-login

# Test if saved session still works
python3 deskline_login.py --load-cookies

# Submit a Meldezettel (guest registration)
python3 deskline_login.py --submit --guest-data-file tmp/guest_data_example.json

# Dry-run (preview without sending)
python3 deskline_login.py --submit --guest-data-file tmp/guest_data_example.json --dry-run

# Export cURL commands from saved cookies
python3 deskline_login.py --export-curl

# Monitor Deskline API calls live
python3 deskline_login.py --capture
```

## Guest Data Format

Create a JSON file with `mainGuest` and `additionalGuests` arrays:

```json
{
  "mainGuest": {
    "firstName": "Fabian",
    "surname": "Busch",
    "salutation": "Herr",
    "salutationId": "9d1acf1a-db25-4578-8c42-a0658677a599",
    "country": "DE",
    "nationality": "DE",
    "language": "de",
    "zip": "82008",
    "city": "Unterhaching",
    "street": "Grünauer Allee 57",
    "dateOfBirth": "1998-01-20T00:00:00.000Z",
    "personGroup": "98d0fd41-ae19-4e8d-a1a3-f5476069f967",
    "arrival": "2026-05-12T00:00:00.000Z",
    "plannedDeparture": "2026-05-13T00:00:00.000Z",
    "departure": "2026-06-13T00:00:00.000Z"
  },
  "additionalGuests": [...]
}
```

Run `--save-example-guest-data` to generate a reference file.

## API Details

- **Endpoint:** `POST /AT2/de/visitorregistrationforms/savevtsheet/{accommodationUUID}?dbOv=MW9&headerType=0&subType=0`
- **Auth cookies:** `WebClient_SessionId` + `WebClient_Auth` (from identity.deskline.net login)
- **Payload:** `{"model": "<JSON-stringified guest data>"}` (double-encoded)
- **Response:** `{"Count":2,"OrtstaxeAmount":0,"infoAsHtml":"<success message>"}`
