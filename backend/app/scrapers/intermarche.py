from playwright.async_api import async_playwright

from app.scrapers.base import BaseScraper, ScrapedProduct


class IntermarcheScraper(BaseScraper):
    chain_name = "Intermarché"
    CATEGORIES_URLS = {
        "produits_laitiers": "https://www.intermarche.com/produits/produits-frais/produits-laitiers",
        "boulangerie": "https://www.intermarche.com/produits/boulangerie-patisserie",
        "boissons": "https://www.intermarche.com/produits/boissons",
        "epicerie": "https://www.intermarche.com/produits/epicerie",
        "fruits_legumes": "https://www.intermarche.com/produits/fruits-legumes",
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
                        await page.click(".didomi-continue-without-agreeing", timeout=3000)
                    except Exception:
                        pass
                    content = await page.inner_text("main")
                    batch = await self.extract_products_from_text(content)
                    for product in batch:
                        if not product.category:
                            product.category = category
                    products.extend(batch)
                except Exception as e:
                    print(f"[Intermarché] error scraping {category}: {e}")

            await browser.close()

        return products
