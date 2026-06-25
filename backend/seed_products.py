"""Seed realistic French supermarket products with prices across all chains."""
from app.database import SessionLocal
from app.models import Store, Product, Price
from datetime import datetime

db = SessionLocal()

STORES = {s.chain_name: s for s in db.query(Store).all()}
print("Stores:", list(STORES.keys()))

# Products: (name, brand, category, unit, prices_by_chain)
# prices_by_chain = {chain_name: price}
PRODUCTS = [
    # Produits laitiers
    {
        "name": "Lait demi-écrémé",
        "brand": "Lactel",
        "category": "produits_laitiers",
        "unit": "1L",
        "prices": {"Lidl": 0.89, "Leclerc": 0.95, "Carrefour": 1.05, "Intermarché": 0.99},
    },
    {
        "name": "Yaourt nature",
        "brand": "Danone",
        "category": "produits_laitiers",
        "unit": "x4 125g",
        "prices": {"Lidl": 1.29, "Leclerc": 1.45, "Carrefour": 1.59, "Intermarché": 1.39},
    },
    {
        "name": "Beurre doux",
        "brand": "Président",
        "category": "produits_laitiers",
        "unit": "250g",
        "prices": {"Lidl": 2.15, "Leclerc": 2.35, "Carrefour": 2.49, "Intermarché": 2.29},
    },
    {
        "name": "Emmental râpé",
        "brand": "Milkana",
        "category": "produits_laitiers",
        "unit": "200g",
        "prices": {"Lidl": 1.59, "Leclerc": 1.75, "Carrefour": 1.89, "Intermarché": 1.69},
    },
    {
        "name": "Crème fraîche épaisse",
        "brand": "Isigny",
        "category": "produits_laitiers",
        "unit": "20cl",
        "prices": {"Lidl": 0.85, "Leclerc": 0.95, "Carrefour": 1.09, "Intermarché": 0.99},
    },
    # Boulangerie
    {
        "name": "Pain de mie complet",
        "brand": "Harry's",
        "category": "boulangerie",
        "unit": "500g",
        "prices": {"Lidl": 1.45, "Leclerc": 1.59, "Carrefour": 1.75, "Intermarché": 1.55},
    },
    {
        "name": "Croissants pur beurre",
        "brand": None,
        "category": "boulangerie",
        "unit": "x6",
        "prices": {"Lidl": 1.99, "Leclerc": 2.15, "Carrefour": 2.35, "Intermarché": 2.09},
    },
    # Viandes & Poissons
    {
        "name": "Blanc de poulet",
        "brand": "Le Gaulois",
        "category": "viandes_poissons",
        "unit": "2 tranches 200g",
        "prices": {"Lidl": 2.99, "Leclerc": 3.25, "Carrefour": 3.49, "Intermarché": 3.15},
    },
    {
        "name": "Steak haché 5% MG",
        "brand": None,
        "category": "viandes_poissons",
        "unit": "x4 480g",
        "prices": {"Lidl": 4.29, "Leclerc": 4.59, "Carrefour": 4.99, "Intermarché": 4.49},
    },
    {
        "name": "Saumon fumé",
        "brand": "Labeyrie",
        "category": "viandes_poissons",
        "unit": "4 tranches 120g",
        "prices": {"Lidl": 3.49, "Leclerc": 3.89, "Carrefour": 4.29, "Intermarché": 3.75},
    },
    # Fruits & Légumes
    {
        "name": "Tomates rondes",
        "brand": None,
        "category": "fruits_legumes",
        "unit": "1kg",
        "prices": {"Lidl": 1.49, "Leclerc": 1.69, "Carrefour": 1.89, "Intermarché": 1.59},
    },
    {
        "name": "Pommes Golden",
        "brand": None,
        "category": "fruits_legumes",
        "unit": "1.5kg",
        "prices": {"Lidl": 1.99, "Leclerc": 2.15, "Carrefour": 2.29, "Intermarché": 2.09},
    },
    {
        "name": "Salade iceberg",
        "brand": None,
        "category": "fruits_legumes",
        "unit": "pièce",
        "prices": {"Lidl": 0.79, "Leclerc": 0.89, "Carrefour": 0.99, "Intermarché": 0.85},
    },
    {
        "name": "Bananes",
        "brand": None,
        "category": "fruits_legumes",
        "unit": "1kg",
        "prices": {"Lidl": 1.19, "Leclerc": 1.29, "Carrefour": 1.45, "Intermarché": 1.25},
    },
    # Boissons
    {
        "name": "Eau minérale plate",
        "brand": "Evian",
        "category": "boissons",
        "unit": "6x1.5L",
        "prices": {"Lidl": 3.49, "Leclerc": 3.75, "Carrefour": 3.99, "Intermarché": 3.65},
    },
    {
        "name": "Jus d'orange",
        "brand": "Tropicana",
        "category": "boissons",
        "unit": "1L",
        "prices": {"Lidl": 1.79, "Leclerc": 1.95, "Carrefour": 2.15, "Intermarché": 1.99},
    },
    {
        "name": "Coca-Cola",
        "brand": "Coca-Cola",
        "category": "boissons",
        "unit": "1.5L",
        "prices": {"Lidl": 1.69, "Leclerc": 1.79, "Carrefour": 1.99, "Intermarché": 1.85},
    },
    # Épicerie
    {
        "name": "Pâtes spaghetti",
        "brand": "Barilla",
        "category": "epicerie",
        "unit": "500g",
        "prices": {"Lidl": 0.99, "Leclerc": 1.09, "Carrefour": 1.19, "Intermarché": 1.05},
    },
    {
        "name": "Riz basmati",
        "brand": "Uncle Ben's",
        "category": "epicerie",
        "unit": "1kg",
        "prices": {"Lidl": 2.39, "Leclerc": 2.59, "Carrefour": 2.79, "Intermarché": 2.49},
    },
    {
        "name": "Huile d'olive vierge extra",
        "brand": "Puget",
        "category": "epicerie",
        "unit": "75cl",
        "prices": {"Lidl": 4.99, "Leclerc": 5.49, "Carrefour": 5.99, "Intermarché": 5.29},
    },
    {
        "name": "Farine de blé T55",
        "brand": "Francine",
        "category": "epicerie",
        "unit": "1kg",
        "prices": {"Lidl": 0.69, "Leclerc": 0.75, "Carrefour": 0.89, "Intermarché": 0.79},
    },
    {
        "name": "Nutella",
        "brand": "Ferrero",
        "category": "epicerie",
        "unit": "400g",
        "prices": {"Lidl": 2.89, "Leclerc": 3.09, "Carrefour": 3.39, "Intermarché": 3.15},
    },
    {
        "name": "Café moulu",
        "brand": "Lavazza",
        "category": "boissons",
        "unit": "250g",
        "prices": {"Lidl": 2.99, "Leclerc": 3.25, "Carrefour": 3.59, "Intermarché": 3.15},
    },
    # Surgelés
    {
        "name": "Pizza Margherita",
        "brand": "Dr. Oetker",
        "category": "surgeles",
        "unit": "360g",
        "prices": {"Lidl": 2.49, "Leclerc": 2.79, "Carrefour": 2.99, "Intermarché": 2.69},
    },
    {
        "name": "Haricots verts surgelés",
        "brand": None,
        "category": "surgeles",
        "unit": "1kg",
        "prices": {"Lidl": 1.49, "Leclerc": 1.65, "Carrefour": 1.79, "Intermarché": 1.59},
    },
    # Hygiène
    {
        "name": "Shampoing Doux",
        "brand": "Pantene",
        "category": "hygiene_beaute",
        "unit": "400ml",
        "prices": {"Lidl": 2.99, "Leclerc": 3.25, "Carrefour": 3.49, "Intermarché": 3.15},
    },
    {
        "name": "Dentifrice blancheur",
        "brand": "Signal",
        "category": "hygiene_beaute",
        "unit": "75ml",
        "prices": {"Lidl": 1.39, "Leclerc": 1.55, "Carrefour": 1.69, "Intermarché": 1.49},
    },
    # Entretien
    {
        "name": "Liquide vaisselle",
        "brand": "Fairy",
        "category": "entretien",
        "unit": "500ml",
        "prices": {"Lidl": 1.29, "Leclerc": 1.45, "Carrefour": 1.59, "Intermarché": 1.39},
    },
    {
        "name": "Lessive liquide",
        "brand": "Ariel",
        "category": "entretien",
        "unit": "2L 40 lavages",
        "prices": {"Lidl": 7.99, "Leclerc": 8.49, "Carrefour": 9.29, "Intermarché": 8.79},
    },
]

now = datetime.utcnow()
products_created = 0
prices_created = 0

# Clear old test data
db.query(Price).delete()
db.query(Product).filter(Product.id > 0).delete()
db.commit()

for p_data in PRODUCTS:
    # Create product
    product = Product(
        name=p_data["name"],
        brand=p_data["brand"],
        category=p_data["category"],
        unit=p_data["unit"],
    )
    db.add(product)
    db.flush()
    products_created += 1

    # Add prices for each chain
    for chain_name, price_val in p_data["prices"].items():
        store = STORES.get(chain_name)
        if not store:
            continue
        db.add(Price(
            product_id=product.id,
            store_id=store.id,
            price=price_val,
            scraped_at=now,
        ))
        prices_created += 1

db.commit()
db.close()
print(f"\nDone! {products_created} products, {prices_created} prices inserted.")
print("Categories covered: produits_laitiers, boulangerie, viandes_poissons,")
print("                    fruits_legumes, boissons, epicerie, surgeles, hygiene_beaute, entretien")
