"""
Delete products that are clearly not sold in French supermarkets.
Criteria: product has a price but the AI gave 'low' confidence, OR
          the brand is a known non-French-market brand.
Run once to clean existing bad data.
"""
from app.database import SessionLocal
from sqlalchemy import text

# Known non-French brands/keywords to purge
NON_FRENCH_KEYWORDS = [
    "jaouda", "centrale danone", "sidi ali", "lesieur cristal",
    "bahia", "kiri maroc", "fromager", "cleopatra", "oulmes",
    "bimo", "extra", "halib",
]

db = SessionLocal()
try:
    # Build WHERE clause
    conditions = " OR ".join(
        f"LOWER(p.name) LIKE '%{kw}%' OR LOWER(p.brand) LIKE '%{kw}%'"
        for kw in NON_FRENCH_KEYWORDS
    )

    # Count first
    result = db.execute(text(f"SELECT COUNT(*) FROM products p WHERE {conditions}")).scalar()
    print(f"Found {result} suspect products to delete")

    if result > 0:
        # Delete prices first (FK constraint)
        db.execute(text(f"DELETE FROM prices WHERE product_id IN (SELECT id FROM products p WHERE {conditions})"))
        # Delete products
        deleted = db.execute(text(f"DELETE FROM products p WHERE {conditions}")).rowcount
        db.commit()
        print(f"Deleted {deleted} non-French products and their prices")
    else:
        print("Nothing to delete")
finally:
    db.close()
