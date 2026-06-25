"""Open Food Facts API importer — fetches real French food products."""
import asyncio
from typing import Optional
import httpx

OFF_SEARCH = "https://fr.openfoodfacts.org/cgi/search.pl"

# Valid single-letter Nutri-Score grades
_VALID_NUTRI = {"A", "B", "C", "D", "E"}

# OFF category tag → (our slug, priority for dedup)
CATEGORY_MAP = {
    # Dairy
    "en:dairy-products":        ("produits_laitiers", 90),
    "en:dairy":                 ("produits_laitiers", 80),
    "en:cheeses":               ("produits_laitiers", 75),
    "en:yogurts":               ("produits_laitiers", 75),
    "en:milks":                 ("produits_laitiers", 70),
    "en:butters":               ("produits_laitiers", 65),
    "en:creams":                ("produits_laitiers", 65),
    "en:fermented-milk-products":("produits_laitiers", 60),
    # Bakery
    "en:breads":                ("boulangerie", 80),
    "en:pastries":              ("boulangerie", 70),
    "en:biscuits-and-cakes":    ("boulangerie", 65),
    "en:crackers":              ("boulangerie", 55),
    "en:viennoiseries":         ("boulangerie", 60),
    # Meat / Fish
    "en:meats":                 ("viandes_poissons", 80),
    "en:meats-and-their-products": ("viandes_poissons", 75),
    "en:poultry":               ("viandes_poissons", 70),
    "en:processed-meats":       ("viandes_poissons", 65),
    "en:fish":                  ("viandes_poissons", 70),
    "en:fishes":                ("viandes_poissons", 70),
    "en:seafood":               ("viandes_poissons", 60),
    "en:fish-and-seafood":      ("viandes_poissons", 65),
    "en:smoked-fish":           ("viandes_poissons", 55),
    # Fruits & Vegetables
    "en:fruits":                ("fruits_legumes", 80),
    "en:vegetables":            ("fruits_legumes", 80),
    "en:fresh-fruits":          ("fruits_legumes", 75),
    "en:fresh-vegetables":      ("fruits_legumes", 75),
    "en:plant-based-foods":     ("fruits_legumes", 50),
    # Beverages
    "en:beverages":             ("boissons", 80),
    "en:fruit-juices":          ("boissons", 75),
    "en:waters":                ("boissons", 70),
    "en:sodas":                 ("boissons", 65),
    "en:nectars":               ("boissons", 60),
    "en:teas-and-herbal-teas":  ("boissons", 55),
    "en:coffees":               ("boissons", 55),
    "en:hot-beverages":         ("boissons", 50),
    # Grocery / Staples
    "en:pastas":                ("epicerie", 80),
    "en:cereals-and-their-products": ("epicerie", 75),
    "en:breakfast-cereals":     ("epicerie", 70),
    "en:rice":                  ("epicerie", 70),
    "en:legumes-and-their-products": ("epicerie", 65),
    "en:snacks":                ("epicerie", 65),
    "en:sweet-snacks":          ("epicerie", 65),
    "en:salty-snacks":          ("epicerie", 65),
    "en:condiments":            ("epicerie", 60),
    "en:sauces":                ("epicerie", 60),
    "en:spreads":               ("epicerie", 60),
    "en:chocolate-spreads":     ("epicerie", 55),
    "en:sugars":                ("epicerie", 55),
    "en:sweeteners":            ("epicerie", 50),
    "en:confectioneries":       ("epicerie", 60),
    "en:chocolate-products":    ("epicerie", 60),
    "en:chocolates":            ("epicerie", 60),
    "en:jams-and-marmalades":   ("epicerie", 55),
    "en:plant-based-oils":      ("epicerie", 55),
    "en:olive-oils":            ("epicerie", 55),
    "en:sunflower-oils":        ("epicerie", 50),
    "en:vinegars":              ("epicerie", 45),
    "en:soups":                 ("epicerie", 55),
    "en:canned-foods":          ("epicerie", 55),
    "en:prepared-meals":        ("epicerie", 50),
    "en:desserts":              ("epicerie", 60),
    "en:ice-creams-and-sorbets":("epicerie", 55),
    # Frozen
    "en:frozen-foods":          ("surgeles", 80),
    "en:frozen-meals":          ("surgeles", 70),
    "en:frozen-vegetables":     ("surgeles", 65),
    "en:frozen-fish":           ("surgeles", 65),
    # Baby
    "en:baby-foods":            ("bebe", 80),
    "en:baby-milks":            ("bebe", 75),
    # Hygiene / Beauty
    "en:hygiene-products":      ("hygiene_beaute", 70),
    "en:cosmetics":             ("hygiene_beaute", 65),
    "en:deodorants":            ("hygiene_beaute", 60),
    "en:shampoos":              ("hygiene_beaute", 55),
    # Cleaning
    "en:cleaning-products":     ("entretien", 70),
    "en:detergents":            ("entretien", 60),
}

FIELDS = (
    "product_name,product_name_fr,brands,quantity,categories_tags,"
    "countries_tags,nutriscore_grade,nova_group,ingredients_text,"
    "image_front_small_url,code"
)


def _map_category(tags: list[str]) -> str:
    for tag, (cat, _) in CATEGORY_MAP.items():
        if tag in tags:
            return cat
    return "epicerie"


def _parse_nutriscore(raw: str) -> Optional[str]:
    """Return single uppercase letter A-E, or None for unknown/not-applicable."""
    v = (raw or "").upper().strip()
    return v if v in _VALID_NUTRI else None


async def fetch_category_products(off_tag: str, page_size: int = 200, page: int = 1) -> list[dict]:
    """Fetch one page with up to 3 retries and exponential backoff on 503."""
    params = {
        "action": "process",
        # Filter 1: category
        "tagtype_0": "categories",
        "tag_contains_0": "contains",
        "tag_0": off_tag,
        # Filter 2: sold in France (pre-filtered by OFF — far more efficient)
        "tagtype_1": "countries",
        "tag_contains_1": "contains",
        "tag_1": "en:france",
        "json": 1,
        "page_size": page_size,
        "page": page,
        "fields": FIELDS,
        "sort_by": "unique_scans_n",
        "lc": "fr",
    }
    for attempt in range(4):
        try:
            async with httpx.AsyncClient(
                timeout=60,
                headers={"User-Agent": "PrixProche/1.0 (contact: admin@prixproche.fr)"},
            ) as client:
                r = await client.get(OFF_SEARCH, params=params)
                if r.status_code == 503:
                    await asyncio.sleep(5 * (2 ** attempt))
                    continue
                r.raise_for_status()
                return r.json().get("products", [])
        except httpx.TimeoutException:
            await asyncio.sleep(5 * (attempt + 1))
        except Exception:
            if attempt < 3:
                await asyncio.sleep(5 * (attempt + 1))
    return []


def parse_product(raw: dict) -> Optional[dict]:
    # Prefer French product name, fall back to generic name
    name = (raw.get("product_name_fr", "") or raw.get("product_name", "") or "").strip()[:120]
    if not name or len(name) < 2:
        return None

    barcode = ((raw.get("code", "") or "").strip() or None)
    if barcode:
        barcode = barcode[:30]
    brand = ((raw.get("brands", "") or "").split(",")[0].strip() or None)
    if brand:
        brand = brand[:100]
    unit = ((raw.get("quantity", "") or "").strip()[:60]) or None
    category_tags = raw.get("categories_tags") or []
    category = _map_category(category_tags)
    nutriscore = _parse_nutriscore(raw.get("nutriscore_grade", ""))
    nova = raw.get("nova_group")
    nova = int(nova) if nova and str(nova).isdigit() else None
    ingredients = ((raw.get("ingredients_text", "") or "").strip()[:500]) or None
    image = raw.get("image_front_small_url") or None

    return {
        "name": name,
        "brand": brand,
        "category": category,
        "barcode": barcode,
        "unit": unit,
        "image_url": image,
        "nutriscore_grade": nutriscore,
        "nova_group": nova,
        "ingredients": ingredients,
    }


async def import_all_categories(
    page_size: int = 200,
    max_pages: int = 5,
    on_progress=None,
) -> list[dict]:
    """Fetch products from all mapped categories, paginating up to max_pages per tag."""
    all_products: list[dict] = []
    seen_barcodes: set[str] = set()
    seen_names: set[str] = set()

    tags = list(CATEGORY_MAP.keys())
    for i, tag in enumerate(tags):
        tag_total = 0
        for page in range(1, max_pages + 1):
            if on_progress:
                on_progress(f"[{i+1}/{len(tags)}] {tag} — page {page}/{max_pages}…")
            try:
                raws = await fetch_category_products(tag, page_size, page)
                added = 0
                for raw in raws:
                    p = parse_product(raw)
                    if not p:
                        continue
                    key_name = p["name"].lower()
                    if p["barcode"] and p["barcode"] in seen_barcodes:
                        continue
                    if key_name in seen_names:
                        continue
                    if p["barcode"]:
                        seen_barcodes.add(p["barcode"])
                    seen_names.add(key_name)
                    all_products.append(p)
                    added += 1
                tag_total += added
                await asyncio.sleep(1.5)  # polite delay — OFF rate-limits ~1 req/s
                # If we got fewer results than page_size, we've hit the end
                if len(raws) < page_size:
                    break
            except Exception as e:
                if on_progress:
                    on_progress(f"ERREUR {tag} page {page}: {str(e)[:120]}")
                break
        if on_progress:
            on_progress(f"  → {tag_total} produits retenus")

    return all_products
