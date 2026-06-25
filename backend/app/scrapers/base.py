import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

import google.generativeai as genai
from sqlalchemy.orm import Session

from app.config import settings

genai.configure(api_key=settings.gemini_api_key)


@dataclass
class ScrapedProduct:
    name: str
    price: float
    unit: Optional[str]
    brand: Optional[str]
    category: Optional[str]
    image_url: Optional[str] = None
    barcode: Optional[str] = None
    is_promotion: bool = False
    original_price: Optional[float] = None


class BaseScraper(ABC):
    chain_name: str = ""
    model = genai.GenerativeModel("gemini-2.5-flash")

    @abstractmethod
    async def scrape_product(self, product_name: str) -> list[ScrapedProduct]:
        """Search for a specific product and return scraped results."""
        ...

    def save_to_db(self, products: list[ScrapedProduct], db: Session) -> int:
        """
        Save scraped products and prices to the database.
        Prices are stored for ALL stores of this chain (national pricing model).
        Returns number of prices saved.
        """
        from app.models import Store, Product, Price

        stores = db.query(Store).filter(Store.chain_name == self.chain_name).all()
        if not stores:
            print(f"[{self.chain_name}] No stores in DB — run store discovery first")
            return 0

        saved = 0
        for scraped in products:
            # Find existing product by name (fuzzy match) or create
            product = (
                db.query(Product)
                .filter(Product.name.ilike(f"%{scraped.name[:20]}%"))
                .first()
            )
            if not product:
                product = Product(
                    name=scraped.name,
                    brand=scraped.brand,
                    category=scraped.category or "epicerie",
                    unit=scraped.unit,
                    image_url=scraped.image_url,
                )
                db.add(product)
                db.flush()
                print(f"[{self.chain_name}] New product: {product.name}")

            # Write one price record per store (Lidl/Carrefour use national pricing)
            now = datetime.utcnow()
            for store in stores:
                price = Price(
                    product_id=product.id,
                    store_id=store.id,
                    price=scraped.price,
                    original_price=scraped.original_price,
                    is_promotion=scraped.is_promotion,
                    scraped_at=now,
                )
                db.add(price)
                saved += 1

        db.commit()
        print(f"[{self.chain_name}] Saved {len(products)} products × {len(stores)} stores = {saved} prices")
        return saved

    async def extract_products_from_text(self, raw_text: str, context: str = "") -> list[ScrapedProduct]:
        prompt = f"""
Tu es un assistant expert en extraction de données de supermarchés français.
Voici du texte provenant d'une page de supermarché{f' ({context})' if context else ''}.
Extrais tous les produits avec leurs prix.

Retourne un tableau JSON avec les champs suivants pour chaque produit:
- name (string): nom exact du produit
- price (number): prix en euros (ex: 1.89)
- unit (string|null): unité (ex: "1L", "500g", "x6", "1kg")
- brand (string|null): marque si mentionnée
- category (string|null): une parmi: produits_laitiers, boulangerie, viandes_poissons, fruits_legumes, boissons, epicerie, surgeles, hygiene_beaute, entretien, bebe
- is_promotion (boolean): true si en promotion
- original_price (number|null): prix avant promotion si en promo

Texte à analyser:
---
{raw_text[:8000]}
---

Réponds UNIQUEMENT avec le JSON valide, sans commentaire ni markdown.
"""
        response = await self.model.generate_content_async(prompt)
        text = response.text.strip()
        text = re.sub(r"^```(?:json)?\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
        data = json.loads(text)
        return [ScrapedProduct(**item) for item in data]
