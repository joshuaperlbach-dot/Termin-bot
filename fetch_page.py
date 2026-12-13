"""Ruft die Terminsuche-API ab und prüft auf freie Termine.

Cookies werden aus cookies.json geladen und nach jedem Request dorthin
zurückgeschrieben. Format: [{"name": ..., "value": ..., "domain": ...}, ...]
"""

import json
import os
import re
import sys
import time
from pathlib import Path

import httpx

# Postleitzahl kommt aus dem GitHub-Secret TERMIN_PLZ (Umgebungsvariable).
PLZ = os.environ.get("TERMIN_PLZ", "").strip()
URL = (
    "https://www.116117-termine.de/wp2/web/api/umkreissuche/durchfuehren"
    f"?plz={PLZ}&leistungsmerkmale=W147&suchradius=10"
)
OUTPUT_FILE = Path("page.html")
COOKIE_FILE = Path("cookies.json")
TIMEOUT = 20.0

# Kommt dieser Text im JSON vor, ist die Trefferliste LEER (kein Termin frei).
EMPTY_MARKER = '"suchergebnisse": []'

# Praxen, die ADHS ausdrücklich ausschließen, zählen nicht als Treffer.
# Beispiele von der Seite: "keine: 1)ADHS Behandlung", "-- kein ADHS".
# Wird auch von fallback.py genutzt.
EXCLUDE_PATTERN = re.compile(
    r"\b(?:kein|keine|keinerlei|ohne|nicht|ausgenommen|außer)\b.{0,40}?ADHS"
    r"|ADHS.{0,20}?\b(?:ausgeschlossen|nicht)\b",
    re.IGNORECASE | re.DOTALL,
)


def is_excluded(text: str) -> bool:
    """True, wenn der Text eines Termins ADHS ausschließt."""
    return EXCLUDE_PATTERN.search(text) is not None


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
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://www.116117-termine.de/",
    "Authorization": "Basic OkRGP4aTNetQWS1TqkJX",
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


def check_term(body: str) -> bool:
    """True, wenn freie Termine vorliegen (leere Trefferliste kommt NICHT vor).

    Wird auch von fallback.py genutzt.
    """
    if EMPTY_MARKER in body:
        return False
    # Treffer nur, wenn mindestens ein Ergebnis ADHS nicht ausschließt.
    try:
        results = json.loads(body).get("suchergebnisse")
    except (ValueError, AttributeError):
        return True
    if not isinstance(results, list):
        return True
    usable = [r for r in results if not is_excluded(json.dumps(r, ensure_ascii=False))]
    if results and not usable:
        print(f"{len(results)} Ergebnisse, aber alle schließen ADHS aus.")
    return bool(usable)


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
    if not PLZ:
        print("Fehler: Umgebungsvariable TERMIN_PLZ fehlt.", file=sys.stderr)
        sys.exit(1)

    with build_client() as client:
        response = fetch_with_retry(client, URL)
        response.raise_for_status()
        OUTPUT_FILE.write_text(response.text, encoding="utf-8")
        print(f"{response.status_code} – {len(response.text)} Zeichen gespeichert in {OUTPUT_FILE}")

    if check_term(response.text):
        print(f"TREFFER: freie Termine laut {URL}")
        sys.exit(0)

    print(f"Kein Treffer: keine freien Termine laut {URL}.", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
