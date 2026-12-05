"""Playwright-Fallback: lädt die Terminsuche-Seite mit headless Chromium und prüft den Text.

Wird in der CI ausgeführt, wenn fetch_page.py mit Fehler endet.
Exit 0 bei Treffer, sonst Exit 1.
"""

import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from playwright.sync_api import TimeoutError as PlaywrightTimeout

from fetch_page import OUTPUT_FILE

URL = "https://www.116117-termine.de/termin/suchen/DFGP-4KPY-SBBW/10437/W147?suchradius=10"
STATE_FILE = Path("state.json")
TIMEOUT_MS = 30_000

# "0 TERMINE", aber nicht "10 TERMINE", "20 TERMINE" usw.
ZERO_PATTERN = re.compile(r"(?<!\d)0\s+TERMINE")


def has_appointments(text: str) -> bool:
    """Treffer: Text enthält TERMINE, aber nicht "0 TERMINE"."""
    return "TERMINE" in text and not ZERO_PATTERN.search(text)


def main() -> None:
    storage_state = str(STATE_FILE) if STATE_FILE.exists() else None
    if storage_state is None:
        print(f"Hinweis: {STATE_FILE} fehlt – starte ohne gespeicherten Zustand.", file=sys.stderr)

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
            html = page.content()
            text = page.inner_text("body")
        finally:
            browser.close()

    OUTPUT_FILE.write_text(html, encoding="utf-8")

    if has_appointments(text):
        print(f"TREFFER: freie Termine laut {URL}")
        sys.exit(0)

    print(f"Kein Treffer: keine freien Termine laut {URL}.", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
