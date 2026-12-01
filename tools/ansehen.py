#!/usr/bin/env python3
"""Einmalig: Aufbau der Terminsuche ansehen (Überschriften, Knöpfe, Felder, Captcha, Netzwerk-Adressen).
Gibt KEINE persönlichen Daten aus: das Protokoll eines öffentlichen Repos ist für alle sichtbar.
Mit SCHRITT=code wird zusätzlich der Vermittlungscode (Secret) eingegeben und nur der Aufbau danach gezeigt."""
import json
import os
import re

from playwright.sync_api import sync_playwright

START = os.environ.get("START_URL") or "https://www.116117-termine.de/"

DUMP = """() => {
  const vis = el => !!(el.offsetWidth || el.offsetHeight);
  const lab = el => [el.getAttribute('aria-label'), el.placeholder, el.name, el.id, el.getAttribute('formcontrolname')]
    .filter(Boolean).join(' | ').slice(0, 160);
  return {
    title: document.title, url: location.origin + location.pathname,
    headings: [...document.querySelectorAll('h1,h2,h3,legend')].filter(vis).map(h => h.innerText.trim()).filter(Boolean).slice(0, 30),
    buttons: [...document.querySelectorAll('button,a.btn,[role=button],input[type=submit]')].filter(vis)
      .map(b => (b.innerText || b.value || '').trim()).filter(Boolean).slice(0, 40),
    fields: [...document.querySelectorAll('input,select,textarea')].filter(vis)
      .map(el => ({tag: el.tagName.toLowerCase(), type: el.type, label: lab(el)})).slice(0, 40),
    captcha: [...document.querySelectorAll('iframe,div,script')].some(e =>
      /captcha|turnstile|friendly-?challenge|hcaptcha|recaptcha/i.test((e.src || '') + ' ' + (e.className || ''))),
    text: document.body.innerText.replace(/\\s+/g, ' ').slice(0, 1500),
  };
}"""

seen = []


def note(resp):
    r = resp.request
    if r.resource_type in ("xhr", "fetch", "document"):
        u = re.sub(r"\?.*", "", r.url)
        seen.append(f"{r.method} {resp.status} {u}")


with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page(locale="de-DE")
    page.on("response", note)
    page.goto(START, wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(3000)
    print("=== Start ===")
    print(json.dumps(page.evaluate(DUMP), ensure_ascii=False, indent=1))
    page.screenshot(path="start.png", full_page=True)
    print("=== Netzwerk ===")
    print("\n".join(dict.fromkeys(seen)))
    b.close()
