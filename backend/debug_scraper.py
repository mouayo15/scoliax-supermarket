import asyncio
from playwright.async_api import async_playwright

URLS = [
    ("Casino",     "https://www.casino.fr/recherche?q=lait+demi+ecreme"),
    ("Franprix",   "https://www.franprix.fr/s/recherche?q=lait+demi+ecreme"),
    ("Leclerc search", "https://www.e.leclerc/search?q=lait+demi+ecreme"),
    ("Monoprix courses", "https://www.monoprix.fr/courses/search?q=lait"),
]

async def fetch(label, url):
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        ctx = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
            locale="fr-FR",
        )
        page = await ctx.new_page()
        try:
            await page.goto(url, wait_until="networkidle", timeout=25000)
            await page.wait_for_timeout(3000)
            for sel in ["button:text('Tout accepter')", "button:text('Accepter')", "button:text('Continuer sans accepter')", "#onetrust-accept-btn-handler"]:
                try:
                    await page.click(sel, timeout=2000)
                    await page.wait_for_timeout(1500)
                    break
                except Exception:
                    pass
            await page.wait_for_timeout(2000)
            content = await page.inner_text("body")
            final_url = page.url
        except Exception as e:
            content = f"ERROR: {e}"
            final_url = url
        finally:
            await browser.close()
    print(f"\n{'='*60}")
    print(f"{label} | {len(content)} chars | {final_url}")
    print(content[:1500])

async def main():
    for label, url in URLS:
        await fetch(label, url)

asyncio.run(main())
