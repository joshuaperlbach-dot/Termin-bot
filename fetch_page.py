"""Ruft eine URL ab und speichert den Response-Text in page.html.

Cookies werden aus cookies.json geladen und nach jedem Request dorthin
zurückgeschrieben. Format: [{"name": ..., "value": ..., "domain": ...}, ...]
"""

import json
import sys
import time
from pathlib import Path

import httpx

URL = "https://www.116117-termine.de/termin/suchen/DFGP-4KPY-SBBW/10437/W147?suchradius=10"
OUTPUT_FILE = Path("page.html")
COOKIE_FILE = Path("cookies.json")
TIMEOUT = 20.0

SEARCH_TERM = "TERMINE"  # Text, nach dem im HTML gesucht wird

RETRY_STATUS = {403, 503}
MAX_RETRIES = 3
BACKOFF_BASE = 2  # Wartezeiten: 2, 4, 8 Sekunden

# Werden ohne Beachtung von Groß-/Kleinschreibung im Response-Text gesucht.
CHALLENGE_MARKERS = (
    "Just a moment",
    "cf-challenge",
    "Enable JavaScript",
    "challenge-platform",
    "cf_chl_",
    "Checking your browser",
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,image/apng,*/*;q=0.8"
    ),
    "Accept-Language": "de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://www.google.com/",
    "sec-ch-ua": '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "sec-fetch-dest": "document",
    "sec-fetch-mode": "navigate",
    "sec-fetch-site": "cross-site",
    "sec-fetch-user": "?1",
    "Upgrade-Insecure-Requests": "1",
}


def load_cookies(path: Path) -> httpx.Cookies:
    """Lädt Cookies aus der JSON-Datei; fehlt sie, gibt es ein leeres Jar."""
    cookies = httpx.Cookies()
    if not path.exists():
        return cookies
    for entry in json.loads(path.read_text(encoding="utf-8")):
        cookies.set(entry["name"], entry["value"], domain=entry.get("domain", ""))
    return cookies


def save_cookies(cookies: httpx.Cookies, path: Path) -> None:
    """Schreibt alle Cookies im Jar als [{name, value, domain}] in die JSON-Datei."""
    data = [
        {"name": c.name, "value": c.value, "domain": c.domain}
        for c in cookies.jar
    ]
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def build_client() -> httpx.Client:
    client = httpx.Client(
        headers=HEADERS,
        cookies=load_cookies(COOKIE_FILE),
        follow_redirects=True,
        timeout=TIMEOUT,
    )

    # Läuft nach jeder Response (auch bei jedem Redirect-Schritt). httpx hat
    # Set-Cookie zu diesem Zeitpunkt bereits ins Jar übernommen.
    def persist_cookies(response: httpx.Response) -> None:
        save_cookies(client.cookies, COOKIE_FILE)

    client.event_hooks["response"].append(persist_cookies)
    return client


def check_term(html: str) -> bool:
    """True, wenn SEARCH_TERM im HTML vorkommt. Wird auch von fallback.py genutzt."""
    return SEARCH_TERM in html


def is_challenge(text: str) -> bool:
    """True, wenn der Text einen der typischen Challenge-Marker enthält."""
    lowered = text.lower()
    return any(marker.lower() in lowered for marker in CHALLENGE_MARKERS)


def fetch_with_retry(client: httpx.Client, url: str) -> httpx.Response:
    """GET mit Retry bei 403/503: erster Versuch plus bis zu MAX_RETRIES Wiederholungen.

    Enthält eine Response eine Challenge-Seite, wird sofort mit Exit-Code 2
    abgebrochen – ein einfacher Retry löst die Challenge ohnehin nicht.
    """
    for attempt in range(MAX_RETRIES + 1):
        response = client.get(url)
        if is_challenge(response.text):
            print("CHALLENGE")
            sys.exit(2)
        if response.status_code not in RETRY_STATUS:
            return response
        if attempt == MAX_RETRIES:
            break
        delay = BACKOFF_BASE ** (attempt + 1)
        print(
            f"Status {response.status_code} – neuer Versuch in {delay}s "
            f"({attempt + 1}/{MAX_RETRIES})",
            file=sys.stderr,
        )
        time.sleep(delay)

    print(
        f"Fehler: {url} lieferte nach {MAX_RETRIES} Wiederholungen weiterhin "
        f"Status {response.status_code} ({response.reason_phrase}). Abbruch.",
        file=sys.stderr,
    )
    sys.exit(1)


def main() -> None:
    with build_client() as client:
        response = fetch_with_retry(client, URL)
        response.raise_for_status()
        OUTPUT_FILE.write_text(response.text, encoding="utf-8")
        print(f"{response.status_code} – {len(response.text)} Zeichen gespeichert in {OUTPUT_FILE}")

    if check_term(response.text):
        print(f"TREFFER: '{SEARCH_TERM}' gefunden auf {URL}")
        sys.exit(0)

    print(f"Kein Treffer: '{SEARCH_TERM}' nicht im HTML von {URL}.", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
