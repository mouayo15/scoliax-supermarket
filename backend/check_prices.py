from app.database import SessionLocal
from app.models import Product, Price, Store

db = SessionLocal()

products_to_check = ["Lait demi", "Coca", "Saumon", "Nutella", "Pizza"]
for kw in products_to_check:
    p = db.query(Product).filter(Product.name.ilike(f"%{kw}%")).first()
    if not p:
        continue
    print(f"\n{p.name}")
    rows = (db.query(Price, Store)
            .join(Store, Price.store_id == Store.id)
            .filter(Price.product_id == p.id)
            .order_by(Price.scraped_at.desc())
            .all())
    seen = {}
    for price, store in rows:
        if store.chain_name not in seen:
            seen[store.chain_name] = price.price
    for chain, val in sorted(seen.items(), key=lambda x: x[1]):
        print(f"  {chain:<15} {val:.2f} eu")

print(f"\nTotal produits: {db.query(Product).count()}")
print(f"Total prix:     {db.query(Price).count()}")
db.close()
