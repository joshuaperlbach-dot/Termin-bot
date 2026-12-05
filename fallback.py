"""Playwright-Fallback: lädt die Seite mit headless Chromium und prüft sie mit check_term.

Wird in der CI ausgeführt, wenn fetch_page.py mit Exit-Code 2 (Challenge) endet.
Exit 0 bei Treffer, sonst Exit 1.
"""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from fetch_page import OUTPUT_FILE, SEARCH_TERM, URL, check_term

STATE_FILE = Path("state.json")
TIMEOUT_MS = 30_000


def main() -> None:
    storage_state = str(STATE_FILE) if STATE_FILE.exists() else None
    if storage_state is None:
        print(f"Hinweis: {STATE_FILE} fehlt – starte ohne gespeicherten Zustand.", file=sys.stderr)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            context = browser.new_context(storage_state=storage_state)
            page = context.new_page()
            page.goto(URL, wait_until="load", timeout=TIMEOUT_MS)
            html = page.content()
        finally:
            browser.close()

    OUTPUT_FILE.write_text(html, encoding="utf-8")

    if check_term(html):
        print(f"TREFFER: '{SEARCH_TERM}' gefunden auf {URL}")
        sys.exit(0)

    print(f"Kein Treffer: '{SEARCH_TERM}' nicht im HTML von {URL}.", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
