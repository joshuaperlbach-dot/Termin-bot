"""Playwright-Fallback: lädt die Terminsuche-Seite mit headless Chromium und prüft den Text.

Wird in der CI ausgeführt, wenn fetch_page.py mit Fehler endet.

Ergebnis (als Step-Outputs "result" und "message" für den Workflow):
- "none":      Seite zeigt "0 TERMINE IM UMKREIS" -> keine Termine, keine Nachricht
- "hit":       Seite zeigt z. B. "237 TERMINE IM UMKREIS" -> Nachricht per ntfy
- "different": weder noch (Fehler-, Challenge- oder neue Seite) -> Nachricht per ntfy
Alle drei enden mit Exit 0. Nur ein echter Fehler (Absturz) endet mit Exit != 0.
"""

import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from playwright.sync_api import TimeoutError as PlaywrightTimeout

from fetch_page import OUTPUT_FILE, is_excluded

# Vermittlungscode und Postleitzahl kommen aus den GitHub-Secrets
# TERMIN_CODE und TERMIN_PLZ (Umgebungsvariablen), nicht aus dem Code.
CODE = os.environ.get("TERMIN_CODE", "").strip()
PLZ = os.environ.get("TERMIN_PLZ", "").strip()
DEFAULT_URL = f"https://www.116117-termine.de/termin/suchen/{CODE}/{PLZ}/W147?suchradius=10"

# Testlauf: TEST_URL (aus dem Workflow-Eingabefeld) ersetzt die normale Suchseite.
TEST_URL = os.environ.get("TEST_URL", "").strip()
URL = TEST_URL or DEFAULT_URL
PREFIX = "[TEST] " if TEST_URL else ""
STATE_FILE = Path("state.json")
TIMEOUT_MS = 30_000
SETTLE_SECONDS = 15  # so lange wird "0 TERMINE" noch neu geprüft

# Zeile oben auf der Ergebnisseite, z. B. "0 TERMINE IM UMKREIS VON 10 KM"
# oder "237 TERMINE IM UMKREIS VON 5 KM".
COUNT_PATTERN = re.compile(r"(?<!\d)(\d+)\s+TERMINE\s+IM\s+UMKREIS", re.IGNORECASE)

# Jeder Termin-Block beginnt mit einem Datum, z. B. "Dienstag, 08.12.2026".
DAY_PATTERN = re.compile(
    r"(?:Montag|Dienstag|Mittwoch|Donnerstag|Freitag|Samstag|Sonntag),\s+\d{2}\.\d{2}\.\d{4}"
)


def usable_blocks(text: str, start: int) -> tuple[int, int]:
    """(alle Termin-Blöcke, davon nutzbare) im Text ab start.

    Nutzbar = schließt ADHS nicht aus. Findet sich kein Block, ist das
    Ergebnis (0, 0) und der Aufrufer bleibt bei der Zahl aus der Kopfzeile.
    """
    rest = text[start:]
    starts = [m.start() for m in DAY_PATTERN.finditer(rest)]
    blocks = [rest[a:b] for a, b in zip(starts, starts[1:] + [len(rest)])]
    usable = [b for b in blocks if not is_excluded(b)]
    return len(blocks), len(usable)


def appointment_count(text: str) -> int | None:
    """Anzahl der Termine laut Seite, oder None, wenn die Zeile fehlt."""
    match = COUNT_PATTERN.search(text)
    return int(match.group(1)) if match else None


def set_outputs(result: str, message: str = "") -> None:
    """Gibt Ergebnis und Nachrichtentext als Step-Outputs an GitHub Actions weiter."""
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as f:
            f.write(f"result={result}\n")
            f.write(f"message={PREFIX + message if message else ''}\n")
            f.write(f"url={URL}\n")


def main() -> None:
    storage_state = str(STATE_FILE) if STATE_FILE.exists() else None
    if storage_state is None:
        print(f"Hinweis: {STATE_FILE} fehlt – starte ohne gespeicherten Zustand.", file=sys.stderr)

    if TEST_URL:
        print(f"TESTLAUF mit {TEST_URL}")
    elif not CODE or not PLZ:
        print("Fehler: Umgebungsvariable TERMIN_CODE oder TERMIN_PLZ fehlt.", file=sys.stderr)
        sys.exit(1)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ],
        )
        try:
            context = browser.new_context(
                storage_state=storage_state,
                locale="de-DE",
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                ),
            )
            page = context.new_page()
            response = page.goto(URL, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
            if response is not None:
                print(f"HTTP-Status: {response.status}")
            # Die Seite baut die Ergebnisse per JavaScript nach. Kurz warten,
            # bis "TERMINE" auftaucht; kommt es nicht, wird trotzdem geprüft.
            try:
                page.get_by_text("TERMINE").first.wait_for(timeout=TIMEOUT_MS)
            except PlaywrightTimeout:
                print("Hinweis: 'TERMINE' ist nicht rechtzeitig erschienen.", file=sys.stderr)
            # Die Seite zeigt beim Laden kurz "0 TERMINE", bevor die Ergebnisse
            # da sind. Deshalb warten, bis keine Anfragen mehr laufen, und die
            # Zahl dann noch bis zu SETTLE_SECONDS lang neu lesen.
            try:
                page.wait_for_load_state("networkidle", timeout=15_000)
            except PlaywrightTimeout:
                print("Hinweis: Seite wurde nicht ganz ruhig.", file=sys.stderr)
            text = page.inner_text("body")
            for _ in range(SETTLE_SECONDS):
                if appointment_count(text) not in (None, 0):
                    break
                page.wait_for_timeout(1_000)
                text = page.inner_text("body")
            html = page.content()
        finally:
            browser.close()

    OUTPUT_FILE.write_text(html, encoding="utf-8")

    count = appointment_count(text)
    match = COUNT_PATTERN.search(text)
    print(f"Gelesene Zeile: {match.group(0) if match else '(keine)'}")

    if count == 0:
        print("Keine Treffer: Seite zeigt '0 TERMINE IM UMKREIS'.")
        set_outputs("none")
        return

    if count:
        total, usable = usable_blocks(text, match.end())
        if total:
            print(f"Termin-Blöcke: {total}, davon ohne ADHS-Ausschluss: {usable}")
            if usable == 0:
                print("Kein Treffer: alle Termine schließen ADHS aus.")
                set_outputs("none")
                return
            count = usable

    if count is not None:
        message = f"{count} Termine frei! Tippen zum Öffnen der Suche."
        print(f"TREFFER: {message}")
        # Zur Kontrolle: was die Seite direkt nach der Zeile anzeigt (Datum,
        # Uhrzeit, Praxis). Secrets maskiert GitHub im Protokoll automatisch.
        detail = " ".join(text[match.end():match.end() + 800].split())
        print(f"Seitentext nach der Zeile: {detail}")
        set_outputs("hit", message)
        return

    print("SEITE ANDERS: keine Zeile 'X TERMINE IM UMKREIS' gefunden – bitte prüfen.")
    print("Anfang des Seitentexts:")
    print(text[:500])
    set_outputs(
        "different",
        "Die Terminseite sieht anders aus als sonst - vielleicht gibt es Termine. Bitte prüfen!",
    )


if __name__ == "__main__":
    main()
