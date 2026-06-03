#!/usr/bin/env python3
"""
Deskline Identity Login Automation

Automates login to identity.deskline.net using Playwright,
saves session cookies/tokens for later use with webclient4.deskline.net.

Usage:
  python3 deskline_login.py                     # Interactive login (opens browser)
  python3 deskline_login.py --headless          # Headless login
  python3 deskline_login.py --credentials user:pass  # Auto-fill (less secure, not recommended for permanent storage)
  python3 deskline_login.py --load-cookies      # Test if saved session still works

Saves:
  - deskline_cookies.json  (Playwright cookies format)
  - deskline_session.json  (session tokens extracted from localStorage/cookies)
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from urllib.parse import urlparse, parse_qs

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("Playwright not installed. Run: pip install playwright && playwright install chromium")
    sys.exit(1)

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
COOKIES_FILE = os.path.join(SCRIPT_DIR, "tmp", "deskline_cookies.json")
SESSION_FILE = os.path.join(SCRIPT_DIR, "tmp", "deskline_session.json")

# Deskline Identity base URL
IDENTITY_BASE = "https://identity.deskline.net"
WEBCLIENT_BASE = "https://webclient4.deskline.net"

# Deskline WebClient login URL (generates fresh OIDC parameters)
WEBCLIENT_LOGIN_URL = "https://webclient4.deskline.net/AT2/de/login"


def save_cookies(context):
    """Save cookies from browser context to file."""
    os.makedirs(os.path.dirname(COOKIES_FILE), exist_ok=True)
    cookies = context.cookies()
    with open(COOKIES_FILE, "w") as f:
        json.dump(cookies, f, indent=2)
    print(f"[✓] Cookies saved: {COOKIES_FILE} ({len(cookies)} cookies)")
    return cookies


def save_session_tokens(page):
    """Extract and save tokens from localStorage and sessionStorage."""
    tokens = {}

    # Check localStorage for identity/d Deskline tokens
    try:
        local_storage = page.evaluate("() => JSON.stringify(window.localStorage)")
        tokens["localStorage"] = json.loads(local_storage)
    except Exception as e:
        print(f"[!] Could not read localStorage: {e}")

    try:
        session_storage = page.evaluate("() => JSON.stringify(window.sessionStorage)")
        tokens["sessionStorage"] = json.loads(session_storage)
    except Exception as e:
        print(f"[!] Could not read sessionStorage: {e}")

    # Try to extract OIDC session info from cookie names
    cookies = page.context.cookies()
    oidc_cookies = [c for c in cookies if "idsrv" in c["name"].lower() or "identity" in c["name"].lower()]
    if oidc_cookies:
        tokens["oidcCookies"] = oidc_cookies

    # Store current URL and domain info
    tokens["currentUrl"] = page.url
    tokens["savedAt"] = datetime.now(timezone.utc).isoformat()

    os.makedirs(os.path.dirname(SESSION_FILE), exist_ok=True)
    with open(SESSION_FILE, "w") as f:
        json.dump(tokens, f, indent=2)
    print(f"[✓] Session tokens saved: {SESSION_FILE}")


def load_cookies(context):
    """Load previously saved cookies into browser context."""
    if not os.path.exists(COOKIES_FILE):
        print("[!] No saved cookies found.")
        return False

    with open(COOKIES_FILE) as f:
        cookies = json.load(f)

    for cookie in cookies:
        # Ensure required fields
        if "name" in cookie and "value" in cookie and "domain" in cookie:
            try:
                context.add_cookies([cookie])
            except Exception as e:
                print(f"[!] Could not set cookie {cookie.get('name')}: {e}")

    print(f"[✓] Loaded {len(cookies)} cookies from {COOKIES_FILE}")
    return True


def check_session_valid(page):
    """Check if the current session is still valid by navigating to WebClient4."""
    page.goto(WEBCLIENT_BASE, wait_until="networkidle", timeout=30000)
    time.sleep(2)

    current_url = page.url
    if "Account/Login" in current_url or "identity.deskline.net" in current_url:
        print("[✗] Session expired or invalid — redirected to login page.")
        return False
    else:
        print(f"[✓] Session valid! Reached: {current_url[:80]}")
        return True


def login_interactive(headless=False, credentials=None):
    """
    Log into Deskline WebClient via OIDC flow.
    Visits WebClient login URL first (generates fresh OIDC params),
    then completes login on identity.deskline.net.
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=headless,
            args=["--no-sandbox"] if headless else [],
        )
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            locale="de-DE",
        )
        page = context.new_page()

        # Try loading saved cookies first for headless mode
        if headless:
            load_cookies(context)

        # Step 1: Navigate to WebClient login (generates fresh OIDC redirect)
        print(f"[→] Navigating to WebClient login: {WEBCLIENT_LOGIN_URL}")
        page.goto(WEBCLIENT_LOGIN_URL, wait_until="networkidle", timeout=30000)
        time.sleep(2)

        # After 302 redirect, we should land on identity.deskline.net/Account/Login
        current_url = page.url
        print(f"[→] Current URL: {current_url[:100]}")

        if "Account/Login" not in current_url:
            # We might already be logged in
            print("[✓] No login page — session might already be valid!")
            # Check if we reached the app
            if "webclient4" in current_url and "login" not in current_url.lower():
                print("[✓] Already logged into WebClient4!")
                save_cookies(context)
                save_session_tokens(page)
                input("\nPress Enter to close browser...")
                browser.close()
                return

        if credentials:
            # Auto-fill credentials
            username, password = credentials.split(":", 1)
            print(f"[→] Auto-filling credentials for: {username}")

            # Wait for form to be fully loaded
            page.wait_for_selector('input[name="Email"], input[type="email"], input[placeholder="Email"]', timeout=10000)
            page.fill('input[name="Email"], input[type="email"], input[placeholder="Email"]', username)
            page.fill('input[name="Password"], input[type="password"]', password)

            print("[→] Submitting login form...")
            page.click('button[type="submit"], button:has-text("Login"), input[type="submit"]')

            # Wait for OIDC post-login redirect chain
            time.sleep(5)
            page.wait_for_load_state("networkidle", timeout=30000)
            time.sleep(3)
        else:
            if headless:
                print("[!] Headless mode requires --credentials or --load-cookies")
                browser.close()
                return

            print("\n[!] Browser open — please log in manually.")
            print("[!] This script will detect the redirect and save the session.")
            print("[!] Waiting for login to complete (max 5 minutes)...\n")

            # Wait for redirect to complete (away from Account/Login to WebClient)
            for _ in range(150):  # 5 minutes, checking every 2 seconds
                current_url = page.url
                if "Account/Login" not in current_url and "identity.deskline" not in current_url:
                    print(f"[→] Login detected! Redirected to: {current_url[:100]}")
                    time.sleep(3)
                    break
                time.sleep(2)
            else:
                print("[✗] Timeout waiting for login.")
                browser.close()
                return

        # Save session data
        print("[→] Saving session data...")
        save_cookies(context)
        save_session_tokens(page)

        print(f"\n[✓] Login complete. Current URL: {page.url[:100]}")

        # Optional: keep browser open briefly to confirm
        input("\nPress Enter to close browser and exit...")
        browser.close()


def test_session():
    """Test if saved session is still valid."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        context = browser.new_context()

        if not load_cookies(context):
            print("[!] No session to test.")
            browser.close()
            return

        page = context.new_page()

        # Navigate to identity first to establish session
        page.goto(IDENTITY_BASE, wait_until="networkidle", timeout=15000)

        if check_session_valid(page):
            # Print session info
            cookies = context.cookies()
            print(f"\nActive cookies: {len(cookies)}")
            for c in cookies:
                if "idsrv" in c["name"].lower() or "session" in c["name"].lower() or "token" in c["name"].lower():
                    print(f"  {c['name']}: {c['value'][:30]}... (domain: {c['domain']})")

        browser.close()


def capture_meldewesen_requests():
    """Monitor network requests while user navigates Meldewesen/Ortstaxe section."""
    print("""
[→] Meldewesen API Request Capture Mode
[→] ------------------------------------
[→] This will open a browser with saved session cookies.
[→] Navigate to the Meldewesen/Ortstaxe section and submit a registration.
[→] Network requests will be captured and saved to tmp/meldewesen_requests.json
[→]
[→] Press Ctrl+C to stop capturing at any time.
""")

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False,
            args=[],
        )
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            locale="de-DE",
        )

        # Load saved cookies
        if not load_cookies(context):
            print("[!] No saved session. Run login first.")
            browser.close()
            return

        page = context.new_page()

        # Set up request monitoring
        captured = {
            "requests": [],
            "responses": [],
            "api_calls": [],
        }
        save_dir = os.path.join(SCRIPT_DIR, "tmp")
        os.makedirs(save_dir, exist_ok=True)

        def on_request(request):
            url = request.url
            method = request.method

            # Only capture Deskline API calls
            if "deskline" in url.lower():
                headers = dict(request.headers)
                body = None
                try:
                    post_data = request.post_data
                    if post_data:
                        body = json.loads(post_data) if post_data.startswith("{") else post_data
                except:
                    body = request.post_data

                entry = {
                    "time": datetime.now(timezone.utc).isoformat(),
                    "method": method,
                    "url": url,
                    "headers": {k: v for k, v in headers.items()
                               if k.lower() not in ("authorization", "cookie", "x-csrf-token")},
                }
                if body:
                    entry["body"] = body

                captured["requests"].append(entry)
                captured["api_calls"].append(entry)

                # Save incrementally
                with open(os.path.join(save_dir, "meldewesen_requests.json"), "w") as f:
                    json.dump(captured, f, indent=2)

                print(f"  [📡] {method} {url[:80]}...")

        def on_response(response):
            url = response.url
            if "deskline" in url.lower():
                entry = {
                    "time": datetime.now(timezone.utc).isoformat(),
                    "url": url,
                    "status": response.status,
                    "headers": dict(response.headers),
                }
                try:
                    body = response.json()
                    entry["body"] = body
                except:
                    pass

                captured["responses"].append(entry)
                captured["api_calls"].append(entry)

                # Save incrementally
                with open(os.path.join(save_dir, "meldewesen_requests.json"), "w") as f:
                    json.dump(captured, f, indent=2)

                if response.status >= 200 and response.status < 300:
                    print(f"  [✓] {response.status} {url[:80]}...")
                else:
                    print(f"  [✗] {response.status} {url[:80]}...")

        # Attach listeners
        page.on("request", on_request)
        page.on("response", on_response)

        # Navigate to WebClient
        print("[→] Opening WebClient...")
        page.goto(WEBCLIENT_LOGIN_URL, wait_until="networkidle", timeout=30000)
        time.sleep(3)
        print(f"[→] Current URL: {page.url[:100]}")

        print("\n[!] Browser is open — navigate to Meldewesen/Ortstaxe in the app.")
        print("[!] Submit a registration and the API call will be captured.")
        print("[!] Close the browser window when done.\n")

        # Wait until browser is closed by user
        try:
            while True:
                time.sleep(2)
                if page.is_closed():
                    break
                # Check if any windows are still open
                windows = context.pages
                if not windows:
                    break
        except KeyboardInterrupt:
            print("\n[→] Capture interrupted by user.")
        except:
            pass

        # Save final capture
        final_path = os.path.join(save_dir, "meldewesen_requests.json")
        with open(final_path, "w") as f:
            json.dump(captured, f, indent=2)

        print(f"\n[✓] Captured {len(captured['api_calls'])} API requests/responses")
        print(f"[✓] Saved to: {final_path}")

        # Generate Python code snippet for the Meldezettel submission
        melde_calls = [r for r in captured["api_calls"]
                      if r.get("method") in ("POST", "PUT", "PATCH")
                      and isinstance(r, dict)
                      and "body" in r]

        if melde_calls:
            print("\n[→] Generating Python API call snippet...")
            for call in melde_calls[:5]:  # Show first 5
                print(f"\n  # {call['method']} {call['url']}")
                print(f"  # Status: {call.get('status', 'N/A')}")
                if call.get("body"):
                    body_str = json.dumps(call["body"], indent=4)
                    print(f"  payload = {body_str}")

        if not browser.is_connected():
            browser.close()


def save_credentials():
    """Save Deskline credentials to a config file for automated use."""
    print("\n[→] Deskline Credential Setup")
    username = input("  Username: ").strip()
    password = input("  Password: ").strip()

    if not username or not password:
        print("[✗] Username and password required.")
        return

    config = {
        "username": username,
        "password": password,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    save_dir = os.path.join(SCRIPT_DIR, "tmp")
    os.makedirs(save_dir, exist_ok=True)
    config_path = os.path.join(save_dir, "deskline_credentials.json")

    # Save with restricted permissions if possible
    with open(config_path, "w") as f:
        json.dump(config, f, indent=2)
    try:
        os.chmod(config_path, 0o600)
    except:
        pass

    print(f"[✓] Credentials saved to: {config_path} (permissions: 600)")


def remove_credentials():
    """Remove saved credentials."""
    config_path = os.path.join(SCRIPT_DIR, "tmp", "deskline_credentials.json")
    if os.path.exists(config_path):
        os.remove(config_path)
        print("[✓] Credentials removed.")
    else:
        print("[!] No saved credentials found.")


def auto_login():
    """
    Full automated login using saved credentials.
    Uses Playwright to complete the full OIDC flow.
    """
    config_path = os.path.join(SCRIPT_DIR, "tmp", "deskline_credentials.json")
    if not os.path.exists(config_path):
        print("[!] No saved credentials. Run: python3 deskline_login.py --save-credentials")
        return

    with open(config_path) as f:
        config = json.load(f)

    print(f"[→] Auto-login for: {config['username']}")

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--no-sandbox"],
        )
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            locale="de-DE",
        )

        # Try loading cookies first (might still be valid)
        load_cookies(context)

        page = context.new_page()

        # Navigate to WebClient login — gets fresh OIDC redirect
        print("[→] Navigating to WebClient...")
        page.goto(WEBCLIENT_LOGIN_URL, wait_until="networkidle", timeout=30000)
        time.sleep(2)

        # Check if we landed on login page
        current_url = page.url
        print(f"[→] Current URL: {current_url[:100]}")

        if "Account/Login" in current_url or "identity.deskline" in current_url:
            print("[→] Login required — filling credentials...")
            page.wait_for_selector('input[name="Email"], input[type="email"]', timeout=10000)
            page.fill('input[name="Email"], input[type="email"], input[placeholder="Email"]', config["username"])
            page.fill('input[name="Password"], input[type="password"]', config["password"])

            print("[→] Submitting...")
            page.click('button[type="submit"], button:has-text("Login"), input[type="submit"]')

            # Wait for OIDC chain
            time.sleep(5)
            page.wait_for_load_state("networkidle", timeout=30000)
            time.sleep(3)

        # Check final URL
        final_url = page.url
        print(f"[→] Final URL: {final_url[:100]}")

        if "webclient4" in final_url and "login" not in final_url.lower():
            print("[✓] Login successful! WebClient loaded.")
            save_cookies(context)
            save_session_tokens(page)
        else:
            print("[✗] Login may have failed. Need to debug.")

        browser.close()


def submit_meldezettel(guest_data_file=None, main_guest=None, additional_guests=None, dry_run=False):
    """
    Submit a guest registration (Meldezettel / visitor registration form) via the Deskline API.

    Uses saved session cookies. Requires a successful login first.

    Args:
        guest_data_file: Path to JSON file with guest data
        main_guest: Dict with main guest data (alternative to file)
        additional_guests: List of dicts with additional guest data
        dry_run: If True, print the request but don't send it
    """
    import urllib.request, urllib.error

    # Load guest data
    if guest_data_file:
        with open(guest_data_file) as f:
            data = json.load(f)
        main_guest_data = data.get("mainGuest", {})
        additional_guests_data = data.get("additionalGuests", [])
    elif main_guest:
        main_guest_data = main_guest
        additional_guests_data = additional_guests or []
    else:
        print("[!] No guest data provided. Use --guest-data-file or inline data.")
        return

    # Load cookies for auth
    if not os.path.exists(COOKIES_FILE):
        print("[!] No saved cookies found. Run login first.")
        return

    def build_salutation_list():
        """Build the full salutation list that the API expects."""
        return [
            {"Value": "00000000-0000-0000-0000-000000000000", "Name": "Bitte wählen..."},
            {"Value": "9d1acf1a-db25-4578-8c42-a0658677a599", "Name": "Herr (Herrn)"},
            {"Value": "e87fa075-01b2-4bd5-9e77-5d0ba6e20a4b", "Name": "Frau (Frau)"},
            {"Value": "02549dc1-9b34-47ab-b9ad-8a8090d39a9e", "Name": "ohne Anrede (ohne Anrede)"},
        ]

    def build_person_groups():
        return [
            {"Value": "00000000-0000-0000-0000-000000000000", "Name": "Bitte wählen..."},
            {"Value": "98d0fd41-ae19-4e8d-a1a3-f5476069f967", "Name": "Pflichtig", "Type": 1, "AgeFrom": 16, "AgeTo": 100, "DisableInWebClient": False},
            {"Value": "63dddfc8-5953-4cbd-aae3-451c593bda02", "Name": "Frei", "Type": 3, "AgeFrom": 0, "AgeTo": 15, "DisableInWebClient": False},
        ]

    def build_guest(guest, is_main=True):
        """Build a guest object in the API format."""
        g = {
            "Salutation": "",
            "SalutationId": guest.get("salutationId", "9d1acf1a-db25-4578-8c42-a0658677a599" if guest.get("salutation") == "Herr" else "e87fa075-01b2-4bd5-9e77-5d0ba6e20a4b"),
            "Salutations": build_salutation_list(),
            "CountryCode": guest.get("country", "DE"),
            "Nationality": guest.get("nationality", "DE"),
            "TravelDocumentType": None,
            "invalidDateOfBirth": False,
            "GuestLanguage": guest.get("language", "de"),
            "Phone": guest.get("phone", ""),
            "SaveInGuestAddresses": guest.get("saveInAddresses", True),
            "GuestDataProcessingAgreement": False,
            "HasDeparture": False,
            "PersonGroups": build_person_groups(),
            "PersonGroup": guest.get("personGroup", "98d0fd41-ae19-4e8d-a1a3-f5476069f967"),
            "PersonGroupString": guest.get("personGroupString", "Pflichtig"),
            "PersonGroupCode": guest.get("personGroupCode", "P"),
            "FirstName": guest["firstName"],
            "editMode": True,
            "Surname": guest["surname"],
            "ZipCode": guest.get("zip", ""),
            "City": guest.get("city", ""),
            "Street": guest.get("street", ""),
            "Remark": guest.get("remark", ""),
            "arrivalEqualToDeparture": False,
            "Arrival": guest.get("arrival", "2026-06-03T00:00:00.000Z"),
            "PlannedDeparture": guest.get("plannedDeparture", ""),
            "Departure": guest.get("departure", ""),
            "showEmailValidationMessage": False,
            "showPhoneValidationMessage": False,
        }

        if is_main:
            g.update({
                "ArrivalBy": "00000000-0000-0000-0000-000000000000",
                "Motivation": "00000000-0000-0000-0000-000000000000",
                "Recommendation": "00000000-0000-0000-0000-000000000000",
                "GuestInterestIDs": [],
                "MarketingInfo": False,
            })

        if guest.get("dateOfBirth"):
            g["DateOfBirth"] = guest["dateOfBirth"]
        if guest.get("age"):
            g["Age"] = guest["age"]
        if guest.get("zip"):
            g["ZipCode"] = guest["zip"]

        return g

    # Build the full payload
    payload = {
        "MainGuest": build_guest(main_guest_data, is_main=True),
        "AdditionalGuests": [build_guest(ag, is_main=False) for ag in additional_guests_data],
        "MasterId": "00000000-0000-0000-0000-000000000000",
        "Summary": None,
    }

    # The API wraps the model in a JSON string under "model" key
    full_payload = {"model": json.dumps(payload)}

    # URL
    url = (
        "https://webclient4.deskline.net/AT2/de/visitorregistrationforms/"
        "savevtsheet/04b8e48f-64fd-420b-8bbb-7d0c25167aff"
        "?dbOv=MW9&headerType=0&subType=0"
    )

    if dry_run:
        print("\n[→] DRY RUN — would send:")
        print(f"  POST {url}")
        print(f"  Payload: {json.dumps(full_payload, indent=2)[:500]}...")
        print(f"  Guests: 1 main + {len(additional_guests_data)} additional")
        return

    # Load cookies and make the request
    with open(COOKIES_FILE) as f:
        cookies = json.load(f)

    # Build cookie header
    cookie_header = "; ".join([f"{c['name']}={c['value']}" for c in cookies])

    # Use urllib to make the POST with cookies
    headers = {
        "Content-Type": "application/json;charset=UTF-8",
        "Accept": "application/json, text/plain, */*",
        "X-Requested-With": "XMLHttpRequest",
        "Origin": "https://webclient4.deskline.net",
        "Referer": "https://webclient4.deskline.net/AT2/de/visitorregistrationforms/guestregistration/04b8e48f-64fd-420b-8bbb-7d0c25167aff?dbOv=MW9",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Cookie": cookie_header,
    }

    body = json.dumps(full_payload).encode("utf-8")

    print(f"[→] Submitting Meldezettel to Deskline API...")
    print(f"  Main: {main_guest_data.get('firstName', '?')} {main_guest_data.get('surname', '?')}")
    print(f"  Guests: 1 main + {len(additional_guests_data)} additional")
    print(f"  URL: {url[:80]}...")

    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            response_text = resp.read().decode("utf-8")
            print(f"\n[✓] Response ({resp.status}):")
            print(f"  {response_text[:300]}")
            # Save response
            save_path = os.path.join(SCRIPT_DIR, "tmp", "meldezettel_response.json")
            with open(save_path, "w") as f:
                json.dump({
                    "status": resp.status,
                    "body": response_text,
                    "url": url,
                }, f, indent=2)
            print(f"  Response saved to: {save_path}")
            return response_text
    except urllib.error.HTTPError as e:
        print(f"\n[✗] HTTP Error {e.code}:")
        print(f"  {e.read().decode('utf-8')[:500]}")
    except Exception as e:
        print(f"\n[✗] Error: {e}")


def load_guest_data_example():
    """Return a sample guest data structure for reference."""
    return {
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
            "age": 28,
            "personGroup": "98d0fd41-ae19-4e8d-a1a3-f5476069f967",
            "personGroupString": "Pflichtig",
            "personGroupCode": "P",
            "arrival": "2026-05-12T00:00:00.000Z",
            "plannedDeparture": "2026-05-13T00:00:00.000Z",
            "departure": "2026-06-13T00:00:00.000Z",
            "saveInAddresses": True,
            "phone": "",
            "remark": "",
        },
        "additionalGuests": [
            {
                "firstName": "Annalena",
                "surname": "Busch",
                "salutation": "Frau",
                "salutationId": "e87fa075-01b2-4bd5-9e77-5d0ba6e20a4b",
                "country": "DE",
                "nationality": "DE",
                "personGroup": "98d0fd41-ae19-4e8d-a1a3-f5476069f967",
                "personGroupString": "Pflichtig",
                "personGroupCode": "P",
                "arrival": "2026-05-12T00:00:00.000Z",
                "plannedDeparture": "2026-05-13T00:00:00.000Z",
                "departure": "2026-06-13T00:00:00.000Z",
                "zip": "82008",
                "city": "Unterhaching",
                "street": "Grünauer Allee 57",
                "saveInAddresses": False,
            }
        ],
        "source": "captured from webclient4 API on 2026-06-03",
    }


def export_curl_commands():
    """Generate cURL commands for API access using saved cookies."""
    if not os.path.exists(COOKIES_FILE):
        print("[!] No cookies file found. Run login first.")
        return

    with open(COOKIES_FILE) as f:
        cookies = json.load(f)

    # Format cookies for curl -b
    cookie_header = "; ".join([f"{c['name']}={c['value']}" for c in cookies])
    print("# Use these cookies with curl:\n")
    print(f"curl -b '{cookie_header}' {WEBCLIENT_BASE}\n")
    print("# Or save as cookie jar:\n")
    print(f"curl -b {COOKIES_FILE} -c {COOKIES_FILE} {WEBCLIENT_BASE}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Deskline Identity Login Automation")
    parser.add_argument("--headless", action="store_true", help="Run in headless mode (requires --credentials)")
    parser.add_argument("--credentials", help="Login credentials in format 'username:password'")
    parser.add_argument("--load-cookies", action="store_true", help="Test saved cookies")
    parser.add_argument("--export-curl", action="store_true", help="Export cURL commands from saved cookies")
    parser.add_argument("--capture", action="store_true", help="Capture Meldewesen API requests (opens browser)")
    parser.add_argument("--save-credentials", action="store_true", help="Save credentials for auto-login")
    parser.add_argument("--remove-credentials", action="store_true", help="Remove saved credentials")
    parser.add_argument("--auto-login", action="store_true", help="Full automated login using saved credentials")
    parser.add_argument("--submit", action="store_true", help="Submit a Meldezettel via API")
    parser.add_argument("--guest-data-file", help="JSON file with guest data for --submit")
    parser.add_argument("--dry-run", action="store_true", help="Print submission request without sending")
    parser.add_argument("--save-example-guest-data", action="store_true",
                        help="Save example guest data JSON to tmp/ for reference")

    args = parser.parse_args()

    if args.export_curl:
        export_curl_commands()
    elif args.load_cookies:
        test_session()
    elif args.capture:
        capture_meldewesen_requests()
    elif args.save_credentials:
        save_credentials()
    elif args.remove_credentials:
        remove_credentials()
    elif args.auto_login:
        auto_login()
    elif args.save_example_guest_data:
        example = load_guest_data_example()
        save_path = os.path.join(SCRIPT_DIR, "tmp", "guest_data_example.json")
        with open(save_path, "w") as f:
            json.dump(example, f, indent=2)
        print(f"[✓] Example guest data saved to: {save_path}")
    elif args.submit:
        submit_meldezettel(
            guest_data_file=args.guest_data_file,
            dry_run=args.dry_run,
        )
    else:
        login_interactive(headless=args.headless, credentials=args.credentials)
