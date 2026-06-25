"""Open Prices (Open Food Facts) — fetch real crowdsourced prices by barcode."""
import asyncio
from datetime import datetime
from typing import Optional
import httpx

OPEN_PRICES_API = "https://prices.openfoodfacts.org/api/v1/prices"

# Map Open Prices osm_brand → our stores.chain_name
BRAND_TO_CHAIN: dict[str, str] = {
    "Auchan": "Auchan",
    "E.Leclerc": "Leclerc",
    "Leclerc": "Leclerc",
    "Centre Commercial E.Leclerc": "Leclerc",
    "Carrefour": "Carrefour",
    "Carrefour Market": "Carrefour",
    "Carrefour City": "Carrefour",
    "Carrefour Contact": "Carrefour",
    "Carrefour express": "Carrefour",
    "Intermarché": "Intermarché",
    "Intermarché Express": "Intermarché",
    "Intermarché Contact": "Intermarché",
    "Intermarché Super": "Intermarché",
    "Lidl": "Lidl",
    "Monoprix": "Monoprix",
    "Monop'": "Monoprix",
    "Super U": "Super U",
    "U Express": "Super U",
    "Utile": "Super U",
    "Casino": "Casino",
    "Casino Shop": "Casino",
    "Géant Casino": "Casino",
    "Cora": "Cora",
}


async def fetch_prices_for_barcode(
    barcode: str,
    max_prices: int = 100,
) -> list[dict]:
    """
    Query Open Prices API for a product barcode.
    Returns list of price entries sorted newest first.
    """
    params = {
        "product_code": barcode,
        "size": max_prices,
        "order_by": "-date",
    }
    for attempt in range(3):
        try:
            async with httpx.AsyncClient(
                timeout=20,
                headers={"User-Agent": "PrixProche/1.0 (contact: admin@prixproche.fr)"},
            ) as client:
                r = await client.get(OPEN_PRICES_API, params=params)
                r.raise_for_status()
                return r.json().get("items", [])
        except Exception as e:
            if attempt < 2:
                await asyncio.sleep(3 * (attempt + 1))
            else:
                print(f"[OpenPrices] Failed for barcode {barcode}: {e}")
    return []


def _best_price_per_chain(items: list[dict]) -> dict[str, dict]:
    """
    From a list of Open Prices entries (sorted newest first),
    return the most recent price per chain name.
    """
    seen: dict[str, dict] = {}
    for item in items:
        location = item.get("location") or {}
        osm_brand = location.get("osm_brand") or location.get("osm_name") or ""
        chain = BRAND_TO_CHAIN.get(osm_brand)
        if not chain:
            continue
        price_val = item.get("price")
        if not isinstance(price_val, (int, float)) or price_val <= 0:
            continue
        if chain not in seen:
            seen[chain] = {
                "price": float(price_val),
                "currency": item.get("currency", "EUR"),
                "date": item.get("date"),
                "store_name": location.get("osm_name"),
                "address": location.get("osm_display_name"),
                "lat": location.get("osm_lat"),
                "lon": location.get("osm_lon"),
            }
    return seen


async def import_prices_from_open_prices(
    products: list,
    stores_by_chain: dict,
    db,
    on_progress=None,
    request_delay: float = 0.5,
) -> dict:
    """
    For every product with a barcode, fetch real prices from Open Prices
    and upsert them into the prices table.
    """
    from app.models import Price

    saved = 0
    no_barcode = 0
    not_found = 0
    errors = 0
    total = len(products)

    for i, product in enumerate(products):
        if on_progress:
            on_progress(i, total, product.name)

        barcode = getattr(product, "barcode", None)
        if not barcode:
            no_barcode += 1
            continue

        try:
            items = await fetch_prices_for_barcode(barcode)
        except Exception as e:
            print(f"[OpenPrices] Error for {product.name}: {e}")
            errors += 1
            continue

        if not items:
            not_found += 1
            await asyncio.sleep(request_delay)
            continue

        best = _best_price_per_chain(items)
        if not best:
            not_found += 1
            await asyncio.sleep(request_delay)
            continue

        now = datetime.utcnow()
        product_saved = 0

        for chain_name, entry in best.items():
            store = stores_by_chain.get(chain_name)
            if not store:
                continue

            existing = db.query(Price).filter(
                Price.product_id == product.id,
                Price.store_id == store.id,
            ).first()

            if existing:
                existing.price = round(entry["price"], 2)
                existing.scraped_at = now
            else:
                db.add(Price(
                    product_id=product.id,
                    store_id=store.id,
                    price=round(entry["price"], 2),
                    scraped_at=now,
                    is_promotion=False,
                ))
            product_saved += 1

        if product_saved > 0:
            db.commit()
            saved += product_saved

        await asyncio.sleep(request_delay)

    return {
        "saved": saved,
        "no_barcode": no_barcode,
        "not_found": not_found,
        "errors": errors,
        "total": total,
    }
