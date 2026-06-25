import asyncio
from datetime import datetime

from app.tasks.celery_app import celery_app
from app.database import SessionLocal
from app.models import Store, Product, Price


SCRAPERS = {
    "lidl": ("app.scrapers.lidl", "LidlScraper"),
    "leclerc": ("app.scrapers.leclerc", "LeclercScraper"),
    "carrefour": ("app.scrapers.carrefour", "CarrefourScraper"),
    "intermarche": ("app.scrapers.intermarche", "IntermarcheScraper"),
}


@celery_app.task(name="app.tasks.scrape.scrape_chain", bind=True, max_retries=2)
def scrape_chain(self, chain_name: str):
    if chain_name not in SCRAPERS:
        raise ValueError(f"Unknown chain: {chain_name}")

    module_path, class_name = SCRAPERS[chain_name]
    import importlib
    module = importlib.import_module(module_path)
    ScraperClass = getattr(module, class_name)
    scraper = ScraperClass()

    db = SessionLocal()
    try:
        stores = db.query(Store).filter(Store.chain_name.ilike(f"%{chain_name}%")).all()
        if not stores:
            print(f"[{chain_name}] No stores found in DB, skipping.")
            return

        for store in stores:
            try:
                products = asyncio.run(scraper.scrape(store.id))
                _upsert_products(db, store.id, products)
                print(f"[{chain_name}] store {store.id}: {len(products)} products upserted")
            except Exception as e:
                print(f"[{chain_name}] store {store.id} error: {e}")
    finally:
        db.close()


def _upsert_products(db, store_id: int, scraped_products):
    for sp in scraped_products:
        # Find or create product
        product = db.query(Product).filter(Product.name.ilike(sp.name)).first()
        if not product:
            product = Product(
                name=sp.name,
                brand=sp.brand,
                category=sp.category or "epicerie",
                image_url=sp.image_url,
                unit=sp.unit,
                barcode=sp.barcode,
            )
            db.add(product)
            db.flush()

        price = Price(
            product_id=product.id,
            store_id=store_id,
            price=sp.price,
            original_price=sp.original_price,
            is_promotion=sp.is_promotion,
            scraped_at=datetime.utcnow(),
        )
        db.add(price)

    db.commit()
