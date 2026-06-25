"""
Full Open Food Facts import — fetches all French food products and saves to DB.
Run from the backend directory:  python import_all_products.py
"""
import asyncio
import sys
import os

# Force UTF-8 output on Windows
if sys.stdout.encoding != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault("PYTHONPATH", os.path.dirname(__file__))

from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker
from app.models.product import Product
from app.services.openfoodfacts import import_all_categories

DATABASE_URL = os.environ["DATABASE_URL"]
engine = create_engine(DATABASE_URL)
Session = sessionmaker(bind=engine)

PAGE_SIZE = 200   # products per API request
MAX_PAGES = 50    # pages per category — 50 = get everything OFF has


def log(msg: str):
    print(msg, flush=True)


async def main():
    log("=" * 60)
    log("PrixProche — Import Open Food Facts (France only)")
    log(f"Page size: {PAGE_SIZE}  |  Max pages/category: {MAX_PAGES}")
    log("=" * 60)

    products = await import_all_categories(
        page_size=PAGE_SIZE,
        max_pages=MAX_PAGES,
        on_progress=log,
    )

    log(f"\n{len(products)} produits récupérés depuis OFF. Enregistrement en base...")

    db = Session()
    inserted = updated = skipped = 0

    try:
        for i, p in enumerate(products):
            existing = None
            if p["barcode"]:
                existing = db.query(Product).filter(Product.barcode == p["barcode"]).first()
            if not existing:
                existing = db.query(Product).filter(
                    func.lower(Product.name) == p["name"].lower()
                ).first()

            if existing:
                existing.brand         = p["brand"]         or existing.brand
                existing.image_url     = p["image_url"]     or existing.image_url
                existing.nutriscore_grade = p["nutriscore_grade"] or existing.nutriscore_grade
                existing.nova_group    = p["nova_group"]    or existing.nova_group
                existing.ingredients   = p["ingredients"]   or existing.ingredients
                existing.unit          = p["unit"]          or existing.unit
                updated += 1
            else:
                db.add(Product(**p))
                inserted += 1

            if (i + 1) % 100 == 0:
                db.commit()
                log(f"  {i+1}/{len(products)} traités — {inserted} insérés, {updated} mis à jour")

        db.commit()
        log("\n" + "=" * 60)
        log(f"TERMINÉ — {inserted} insérés  |  {updated} mis à jour")
        log("=" * 60)

    except Exception as e:
        db.rollback()
        log(f"\nERREUR: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    asyncio.run(main())
