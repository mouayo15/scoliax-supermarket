"""
AI Price Scraper — Two-agent pipeline.

Agent 1 (Searcher)  : Gemini + Google Search grounding → raw search results per store
Agent 2 (Extractor) : Gemini (no search) → validates match, computes match_score, returns structured JSON

Only prices with a URL + match_score ≥ 0.70 + confidence ≠ "not_found" are saved.
"""
import json
import re
import asyncio
from datetime import datetime, timezone
from typing import Optional
import google.generativeai as genai

from app.config import settings

genai.configure(api_key=settings.gemini_api_key)

# ── Two model instances ────────────────────────────────────────────────────────
_search_tool = genai.protos.Tool(
    google_search_retrieval=genai.protos.GoogleSearchRetrieval(
        dynamic_retrieval_config=genai.protos.DynamicRetrievalConfig(
            mode=genai.protos.DynamicRetrievalConfig.Mode.MODE_DYNAMIC,
            dynamic_threshold=0.0,  # always trigger search
        )
    )
)

# Agent 1 — uses Google Search grounding
_searcher = genai.GenerativeModel("gemini-2.5-flash", tools=[_search_tool])
# Agent 2 — pure analysis, no search
_extractor = genai.GenerativeModel("gemini-2.5-flash")

STORES = [
    "Carrefour", "Leclerc", "Intermarché", "Auchan",
    "Monoprix", "Casino", "Lidl", "Super U", "Cora",
]

# Default scraping location — change to match your target market
SCRAPE_LOCATION = {"city": "Toulouse", "postal_code": "31000"}

# ── Prompts ────────────────────────────────────────────────────────────────────

SEARCHER_PROMPT = """\
Tu es un agent de recherche de prix pour les supermarchés français.

PRODUIT À RECHERCHER :
  Nom       : {name}
  Marque    : {brand}
  Format    : {unit}
  Barcode   : {barcode}
  Catégorie : {category}
  Localisation : {city} ({postal_code})

PROCESSUS — suis ces étapes dans l'ordre :

1. RECHERCHE PAR BARCODE (priorité absolue, plus précis) :
   Cherche : "{barcode}" site:carrefour.fr
   Cherche : "{barcode}" site:courses.leclerc.com
   Cherche : "{barcode}" site:intermarche.com
   Cherche : "{barcode}" site:auchan.fr
   Cherche : "{barcode}" site:monoprix.fr
   Cherche : "{barcode}" site:casino.fr
   Cherche : "{barcode}" site:lidl.fr
   Cherche : "{barcode}" site:superu.fr
   Cherche : "{barcode}" site:cora.fr

2. SI BARCODE INTROUVABLE — recherche par nom + marque :
   Cherche : "{name}" "{brand}" prix site:carrefour.fr
   Cherche : "{name}" "{brand}" prix site:courses.leclerc.com
   (etc. pour chaque enseigne non trouvée à l'étape 1)

3. VÉRIFICATION pour chaque résultat trouvé :
   - La marque correspond-elle exactement au produit recherché ?
   - Le format/quantité est-il identique ?
   - Le prix est-il clairement affiché sur la page (pas une fourchette) ?

RÈGLES STRICTES — ne jamais déroger :
- Si le produit n'est PAS trouvé → "found": false, pas de prix
- Si le prix n'est PAS clairement visible → "found": false
- INTERDICTION d'inventer ou d'estimer un prix
- Inclus l'URL exacte de la fiche produit (pas la page de résultats)

Réponds UNIQUEMENT avec ce JSON (aucun texte avant ou après) :
{{
  "searches": [
    {{
      "store": "Carrefour",
      "found": true,
      "product_title": "titre exact du produit tel qu'affiché sur le site",
      "price": 2.29,
      "url": "https://www.carrefour.fr/p/produit-xxx",
      "evidence": "extrait textuel exact de la page montrant le prix"
    }},
    {{
      "store": "Leclerc",
      "found": false,
      "reason": "produit non référencé sur le site"
    }}
  ]
}}

Enseignes à chercher : {stores}
"""

EXTRACTOR_PROMPT = """\
Tu es un validateur de données de prix. Ne fais PAS de recherche web.
Analyse uniquement les données brutes fournies ci-dessous.

PRODUIT DE RÉFÉRENCE :
  Nom     : {name}
  Marque  : {brand}
  Format  : {unit}
  Barcode : {barcode}

RÉSULTATS BRUTS DES RECHERCHES :
{search_results}

RAISONNEMENT INTERNE — effectue ces vérifications pour chaque résultat TROUVÉ :
  1. La marque du résultat est-elle identique à "{brand}" ?
  2. Le format/quantité du résultat correspond-il à "{unit}" ?
  3. Le barcode du résultat correspond-il à "{barcode}" ?
  4. Le prix est-il un nombre précis (pas une fourchette) ?
  5. L'URL pointe-t-elle vers une fiche produit (pas une page de recherche) ?

CALCUL DU MATCH_SCORE (0.0 → 1.0) :
  1.00 = barcode + marque + format correspondent parfaitement
  0.95 = marque + format correspondent, légère différence d'emballage
  0.85 = marque correspond, format légèrement différent (ex : 4x125g vs 3x125g)
  0.75 = produit similaire de la même marque, variante non critique
  0.70 = produit proche mais pas identique
  < 0.70 = produit différent → EXCLURE OBLIGATOIREMENT

RÈGLES FINALES :
  - N'inclus que les résultats avec match_score ≥ 0.70
  - Pas d'URL valide → match_score max = 0.50 → EXCLURE
  - confidence = "high"     si URL = fiche produit officielle du site enseigne
  - confidence = "medium"   si URL = comparateur, Google Shopping, capture récente
  - confidence = "not_found" si le produit n'a pas été trouvé → EXCLURE
  - last_seen = "{today}" si non précisé dans les données brutes

Réponds UNIQUEMENT avec ce JSON :
{{
  "product": {{
    "name": "{name}",
    "brand": "{brand}",
    "unit": "{unit}"
  }},
  "results": [
    {{
      "store": "Carrefour",
      "price": 2.29,
      "currency": "EUR",
      "confidence": "high",
      "match_score": 0.98,
      "product_title": "titre exact du produit sur le site",
      "url": "https://www.carrefour.fr/p/...",
      "last_seen": "{today}"
    }}
  ]
}}
"""

# ── Shown in admin dashboard ───────────────────────────────────────────────────
PRICE_SCRAPING_PROMPT = SEARCHER_PROMPT  # alias for admin display


# ── Helpers ────────────────────────────────────────────────────────────────────

def _extract_json(text: str) -> Optional[dict]:
    text = re.sub(r"^```(?:json)?\s*", "", text.strip(), flags=re.MULTILINE)
    text = re.sub(r"\s*```$", "", text.strip(), flags=re.MULTILINE)
    try:
        return json.loads(text.strip())
    except json.JSONDecodeError:
        pass
    match = re.search(r'\{[\s\S]*\}', text)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass
    return None


async def _call_with_retry(model, prompt: str, max_retries: int = 3) -> Optional[str]:
    """Call a Gemini model with exponential backoff."""
    for attempt in range(max_retries):
        try:
            response = await model.generate_content_async(prompt)
            return response.text.strip()
        except Exception as e:
            wait = 5 * (2 ** attempt)
            print(f"[AI] Attempt {attempt+1}/{max_retries} failed: {e} — retry in {wait}s")
            if attempt < max_retries - 1:
                await asyncio.sleep(wait)
    return None


# ── Agent 1 — Searcher ────────────────────────────────────────────────────────

async def _search_product(
    name: str,
    brand: str,
    unit: str,
    barcode: str,
    category: str,
) -> Optional[dict]:
    """Search for product prices across all stores using Google Search grounding."""
    prompt = SEARCHER_PROMPT.format(
        name=name,
        brand=brand,
        unit=unit,
        barcode=barcode,
        category=category,
        city=SCRAPE_LOCATION["city"],
        postal_code=SCRAPE_LOCATION["postal_code"],
        stores=", ".join(STORES),
    )
    raw = await _call_with_retry(_searcher, prompt)
    if not raw:
        return None
    return _extract_json(raw)


# ── Agent 2 — Extractor ───────────────────────────────────────────────────────

async def _extract_prices(
    search_result: dict,
    name: str,
    brand: str,
    unit: str,
    barcode: str,
) -> Optional[dict]:
    """Validate and score raw search results. Returns structured price data."""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    prompt = EXTRACTOR_PROMPT.format(
        name=name,
        brand=brand,
        unit=unit,
        barcode=barcode,
        search_results=json.dumps(search_result, ensure_ascii=False, indent=2),
        today=today,
    )
    raw = await _call_with_retry(_extractor, prompt)
    if not raw:
        return None
    return _extract_json(raw)


# ── Public API ─────────────────────────────────────────────────────────────────

async def get_ai_prices(
    name: str,
    brand: Optional[str],
    unit: Optional[str],
    category: str,
    barcode: Optional[str] = None,
) -> Optional[dict]:
    """
    Two-agent pipeline:
      1. Searcher finds raw prices via Google Search
      2. Extractor validates matches and computes match_score
    Returns extractor output dict or None.
    """
    b = brand or "sans marque"
    u = unit or "non précisé"
    c = barcode or "non disponible"

    # Agent 1
    search_result = await _search_product(name, b, u, c, category)
    if not search_result:
        print(f"[Searcher] No result for '{name}'")
        return None

    # Short pause between agents
    await asyncio.sleep(1.0)

    # Agent 2
    extracted = await _extract_prices(search_result, name, b, u, c)
    if not extracted:
        print(f"[Extractor] No result for '{name}'")
        return None

    return extracted


# ── DB persistence ─────────────────────────────────────────────────────────────

async def scrape_prices_for_products(
    products: list,
    stores_by_chain: dict,
    db,
    on_progress=None,
    batch_delay: float = 2.0,
) -> dict:
    """
    Run the two-agent pipeline for each product and upsert prices to DB.
    Filters:
      - match_score ≥ 0.70
      - URL must be present
      - confidence ≠ "not_found"
      - price > 0 and < 500
    """
    from app.models import Price

    saved = 0
    rejected_score = 0
    rejected_no_url = 0
    errors = 0
    total = len(products)

    for i, product in enumerate(products):
        if on_progress:
            on_progress(i, total, product.name)

        result = await get_ai_prices(
            name=product.name,
            brand=product.brand,
            unit=product.unit,
            category=product.category,
            barcode=getattr(product, "barcode", None),
        )

        if not result or "results" not in result:
            errors += 1
            await asyncio.sleep(batch_delay)
            continue

        now = datetime.utcnow()
        product_saved = 0

        for entry in result["results"]:
            store_name   = entry.get("store", "")
            price_val    = entry.get("price")
            confidence   = entry.get("confidence", "not_found")
            match_score  = entry.get("match_score", 0.0)
            url          = entry.get("url", "")

            # Hard filters — no exceptions
            if confidence in ("not_found", "low"):
                continue
            if not isinstance(price_val, (int, float)) or price_val <= 0 or price_val > 500:
                continue
            if match_score < 0.70:
                rejected_score += 1
                continue
            if not url or len(url) < 10:
                rejected_no_url += 1
                continue

            store = stores_by_chain.get(store_name)
            if not store:
                continue

            existing = db.query(Price).filter(
                Price.product_id == product.id,
                Price.store_id == store.id,
            ).first()

            if existing:
                existing.price      = round(float(price_val), 2)
                existing.scraped_at = now
            else:
                db.add(Price(
                    product_id=product.id,
                    store_id=store.id,
                    price=round(float(price_val), 2),
                    scraped_at=now,
                    is_promotion=False,
                ))
            product_saved += 1

        if product_saved > 0:
            db.commit()
        else:
            errors += 1

        saved += product_saved
        await asyncio.sleep(batch_delay)

    return {
        "saved": saved,
        "rejected_low_match": rejected_score,
        "rejected_no_url": rejected_no_url,
        "errors": errors,
        "total": total,
    }
