"""Einmaliger Test (Reise-Alarm): kommen DB-Abfahrtsdaten durch das VPN? Schickt keine Pushes."""
import asyncio, datetime as dt, httpx
from playwright.async_api import async_playwright

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
t = dt.datetime.now(dt.timezone(dt.timedelta(hours=1))) + dt.timedelta(minutes=30)
Q = f"datum={t:%Y-%m-%d}&zeit={t:%H:%M}:00&ortExtId=8011113&mitVias=true&maxVias=3"

async def main():
    r = httpx.get(f"https://www.bahn.de/web/api/reiseloesung/abfahrten?{Q}", headers={"User-Agent": UA, "Accept": "application/json"}, timeout=20)
    print("1) bahn.de API direkt:", r.status_code, r.text[:300].replace("\n", " "))
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(locale="de-DE", timezone_id="Europe/Berlin", user_agent=UA)
        pg = await ctx.new_page()
        await pg.goto("https://www.bahn.de/", wait_until="domcontentloaded")
        res = await pg.evaluate("async u => { const r = await fetch(u, {headers:{Accept:'application/json'}}); return [r.status, (await r.text()).slice(0, 400)] }", f"/web/api/reiseloesung/abfahrten?{Q}")
        print("2) bahn.de API im Browser:", res[0], res[1].replace("\n", " "))
        pg2 = await ctx.new_page()
        await pg2.goto("https://www.bahnhof.de/frankfurt-main-hbf/abfahrt", wait_until="domcontentloaded")
        try:
            await pg2.wait_for_function("document.body.innerText.includes('auf Gleis')", timeout=25000)
            ok = "Daten da"
        except Exception:
            ok = "keine Zeilen"
        txt = (await pg2.evaluate("document.body.innerText")).replace("\n", " ")
        i = txt.find("Gleis Ziel") if "Gleis Ziel" in txt else txt.find("Zug / Bus")
        print("3) bahnhof.de Tafel Frankfurt Hbf:", ok, txt[i:i+400])
        await b.close()

asyncio.run(main())
