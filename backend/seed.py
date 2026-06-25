"""
Setup: insert one entry per chain, then scrape real prices.

Usage:
    python seed.py               # chains + prices
    python seed.py --chains      # insert chains only
    python seed.py --prices      # scrape prices only
"""
import asyncio
import sys

from app.database import SessionLocal
from app.models import Store
from app.scrapers.lidl import LidlScraper
from app.scrapers.carrefour import CarrefourScraper

CHAINS = [
    {"chain_name": "Lidl",        "name": "Lidl France"},
    {"chain_name": "Leclerc",     "name": "E.Leclerc France"},
    {"chain_name": "Carrefour",   "name": "Carrefour France"},
    {"chain_name": "Intermarché", "name": "Intermarché France"},
]

PRODUCTS = [
    "lait demi-écrémé",
]


def seed_chains(db):
    print("Inserting chains…")
    for c in CHAINS:
        exists = db.query(Store).filter(Store.chain_name == c["chain_name"]).first()
        if not exists:
            db.add(Store(chain_name=c["chain_name"], name=c["name"]))
            print(f"  + {c['name']}")
        else:
            print(f"  = {c['name']} (already exists)")
    db.commit()


async def scrape_prices(db):
    print("\nScraping prices…")
    scrapers = [LidlScraper(), CarrefourScraper()]
    for scraper in scrapers:
        print(f"\n--- {scraper.chain_name} ---")
        for product_name in PRODUCTS:
            try:
                products = await scraper.scrape_product(product_name)
                if products:
                    scraper.save_to_db(products, db)
                else:
                    print(f"  No results for '{product_name}'")
            except Exception as e:
                print(f"  Error: {e}".encode("ascii", "replace").decode())


async def main():
    args = sys.argv[1:]
    run_chains = "--prices" not in args
    run_prices = "--chains" not in args

    db = SessionLocal()
    try:
        if run_chains:
            seed_chains(db)
        if run_prices:
            await scrape_prices(db)
        print("\nDone.")
    finally:
        db.close()


if __name__ == "__main__":
    asyncio.run(main())
