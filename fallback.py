"""Playwright-Fallback: ruft die API mit echtem headless Chromium ab und prüft sie.

Wird in der CI ausgeführt, wenn fetch_page.py mit Fehler endet.
Exit 0 bei Treffer, sonst Exit 1.
"""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from fetch_page import EMPTY_MARKER, OUTPUT_FILE, URL, check_term

STATE_FILE = Path("state.json")
TIMEOUT_MS = 30_000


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
            body = page.content()
        finally:
            browser.close()

    OUTPUT_FILE.write_text(body, encoding="utf-8")

    if check_term(body):
        print(f"TREFFER: freie Termine laut {URL}")
        sys.exit(0)

    print(f"Kein Treffer: keine freien Termine laut {URL}.", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
