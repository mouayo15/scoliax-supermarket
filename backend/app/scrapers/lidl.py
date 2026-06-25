"""Lidl France scraper — uses their search page."""
from playwright.async_api import async_playwright
from app.scrapers.base import BaseScraper, ScrapedProduct


class LidlScraper(BaseScraper):
    chain_name = "Lidl"

    async def scrape_product(self, product_name: str) -> list[ScrapedProduct]:
        keyword = product_name.split()[0]  # e.g. "lait"
        url = f"https://www.lidl.fr/q/search?q={keyword}"
        print(f"[Lidl] Scraping: {url}")

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            ctx = await browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
                locale="fr-FR",
            )
            page = await ctx.new_page()
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                await page.wait_for_timeout(3000)
                for sel in [
                    "button[data-testid='cookie-accept-all']",
                    "#onetrust-accept-btn-handler",
                    "button:text('Tout accepter')",
                ]:
                    try:
                        await page.click(sel, timeout=2000)
                        await page.wait_for_timeout(1000)
                        break
                    except Exception:
                        pass
                await page.wait_for_timeout(2000)
                content = await page.inner_text("body")
            except Exception as e:
                print(f"[Lidl] Error: {e}")
                content = ""
            finally:
                await browser.close()

        if not content or len(content) < 100:
            print("[Lidl] Empty page")
            return []

        print(f"[Lidl] Got {len(content)} chars → Gemini")
        results = await self.extract_products_from_text(content, context=f"Lidl search results for '{product_name}'")

        matching = [r for r in results if keyword.lower() in r.name.lower()]
        print(f"[Lidl] {len(results)} total, {len(matching)} matching '{keyword}'")
        return matching
