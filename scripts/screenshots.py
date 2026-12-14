"""README screenshots: python scripts/screenshots.py [base_url]"""
import asyncio, sys
from pathlib import Path
from playwright.async_api import async_playwright
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8821"
OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"; OUT.mkdir(parents=True, exist_ok=True)
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(channel="chrome")
        pg = await b.new_page(viewport={"width": 1600, "height": 1000})
        await pg.goto(BASE + "/"); await pg.add_style_tag(content="html{scrollbar-width:none}")
        await pg.click("#demo"); await pg.click("#cur button[data-code=ngn]")
        await pg.fill("#price", "18000"); await pg.wait_for_timeout(300)
        await pg.screenshot(path=str(OUT / "01-price-entry.png"))
        await pg.click("#go"); await pg.wait_for_selector(".tok", timeout=60000)
        await pg.click(".tok[data-s=BONK]"); await pg.wait_for_selector("#co:not(.hidden)"); await pg.wait_for_timeout(600)
        await pg.screenshot(path=str(OUT / "02-token-list.png"))
        await pg.click(".tok[data-s=SOL]"); await pg.wait_for_timeout(1500)
        await pg.screenshot(path=str(OUT / "03-qr-checkout.png"))
        print(await pg.evaluate("() => document.querySelector('#list-meta').innerText + ' | ' + document.querySelector('#co-amount').innerText + ' | ' + document.querySelector('#co-fiat').innerText"))
        await b.close()
asyncio.run(main())
