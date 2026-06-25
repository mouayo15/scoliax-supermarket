from playwright.async_api import async_playwright

from app.scrapers.base import BaseScraper, ScrapedProduct


class LeclercScraper(BaseScraper):
    """
    E.Leclerc France scraper.
    Strategy: search for a product category on drive.leclerc.com,
    extract product listing text and send to Gemini.
    """

    chain_name = "Leclerc"
    BASE_URL = "https://www.e.leclerc"
    CATEGORIES_URLS = {
        "produits_laitiers": "https://www.e.leclerc/cat/produits-laitiers-oeufs-fromagerie",
        "boulangerie": "https://www.e.leclerc/cat/pain-viennoiseries-patisseries",
        "boissons": "https://www.e.leclerc/cat/boissons",
        "epicerie": "https://www.e.leclerc/cat/epicerie",
        "fruits_legumes": "https://www.e.leclerc/cat/fruits-et-legumes",
    }

    async def scrape(self, store_id: int) -> list[ScrapedProduct]:
        products: list[ScrapedProduct] = []
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            )
            for category, url in self.CATEGORIES_URLS.items():
                try:
                    await page.goto(url, wait_until="networkidle", timeout=30000)
                    await page.wait_for_timeout(2000)
                    try:
                        await page.click("[data-testid='popin_tc_privacy_button_2']", timeout=3000)
                    except Exception:
                        pass
                    content = await page.inner_text("main")
                    batch = await self.extract_products_from_text(content)
                    for product in batch:
                        if not product.category:
                            product.category = category
                    products.extend(batch)
                except Exception as e:
                    print(f"[Leclerc] error scraping {category}: {e}")

            await browser.close()

        return products
