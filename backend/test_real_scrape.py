"""Quick test: scrape real prices for 2 products via Gemini + Google Search."""
import asyncio
from app.services.ai_price_scraper import get_ai_prices

async def main():
    tests = [
        ("Nutella", "Ferrero", "400g", "epicerie"),
        ("Coca-Cola", "Coca-Cola", "1.5L", "boissons"),
        ("Lait demi-ecrémé", "Lactel", "1L", "produits_laitiers"),
    ]
    for name, brand, unit, cat in tests:
        print(f"\nSearching: {name} {brand} {unit}")
        result = await get_ai_prices(name, brand, unit, cat)
        if result:
            prices = result.get("prices", {})
            confidence = result.get("confidence", "?")
            sources = result.get("sources", [])
            queries = result.get("_search_queries", [])
            print(f"  Confidence: {confidence}")
            print(f"  Search queries: {queries}")
            print(f"  Sources: {sources}")
            for chain, price in sorted(prices.items(), key=lambda x: x[1]):
                print(f"  {chain:<15} {price:.2f} eu")
        else:
            print("  FAILED")

asyncio.run(main())
