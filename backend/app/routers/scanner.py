"""Barcode lookup and AI price-tag OCR."""
import base64
import json
import re
from typing import Optional

import google.generativeai as genai
import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Price, Product, Store

genai.configure(api_key=settings.gemini_api_key)
_vision = genai.GenerativeModel("gemini-2.5-flash")

router = APIRouter(prefix="/scanner", tags=["scanner"])


# ── Barcode lookup ────────────────────────────────────────────────────────────

@router.get("/barcode/{barcode}")
async def lookup_barcode(barcode: str):
    """Look up a product by EAN barcode via Open Food Facts."""
    async with httpx.AsyncClient(timeout=8) as c:
        r = await c.get(
            f"https://world.openfoodfacts.org/api/v0/product/{barcode}.json",
            headers={"User-Agent": "PrixProche/1.0"},
        )
    if r.status_code != 200:
        raise HTTPException(status_code=404, detail="Barcode not found")

    data = r.json()
    if data.get("status") != 1:
        raise HTTPException(status_code=404, detail="Product not in Open Food Facts")

    p = data["product"]
    return {
        "barcode": barcode,
        "name": p.get("product_name_fr") or p.get("product_name") or "Produit inconnu",
        "brand": p.get("brands", "").split(",")[0].strip() or None,
        "quantity": p.get("quantity") or None,
        "nutriscore": p.get("nutriscore_grade", "").upper() or None,
        "ecoscore": p.get("ecoscore_grade", "").upper() or None,
        "nova_group": p.get("nova_group") or None,
        "ingredients": (p.get("ingredients_text_fr") or p.get("ingredients_text") or "")[:300] or None,
        "image_url": p.get("image_front_small_url") or p.get("image_url") or None,
        "categories": p.get("categories_tags", [])[:5],
        "allergens": p.get("allergens_tags", []),
    }


# ── OCR price extraction ───────────────────────────────────────────────────────

class OcrRequest(BaseModel):
    image_base64: str       # JPEG/PNG as base64
    product_name: Optional[str] = None
    store_name: Optional[str] = None


class OcrResult(BaseModel):
    price: Optional[float]
    product_name: Optional[str]
    confidence: str          # "high" | "medium" | "low"
    raw_text: Optional[str]


@router.post("/ocr", response_model=OcrResult)
async def ocr_price(body: OcrRequest):
    """Use Gemini Vision to extract price from a shelf-tag or receipt photo."""
    try:
        img_bytes = base64.b64decode(body.image_base64)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid base64 image")

    context = ""
    if body.product_name:
        context += f"Produit recherché: {body.product_name}. "
    if body.store_name:
        context += f"Magasin: {body.store_name}. "

    prompt = f"""Tu es un assistant expert en lecture d'étiquettes de supermarché.
{context}
Analyse cette image (étiquette de rayon ou ticket de caisse) et extrais:
1. Le prix en euros (ex: 1.89)
2. Le nom du produit si visible
3. Ton niveau de confiance (high/medium/low)

Réponds UNIQUEMENT en JSON valide:
{{"price": 1.89, "product_name": "Nom produit ou null", "confidence": "high", "raw_text": "texte lu"}}
"""

    try:
        response = await _vision.generate_content_async(
            [{"mime_type": "image/jpeg", "data": img_bytes}, prompt]
        )
        text = response.text.strip()
        text = re.sub(r"^```(?:json)?\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
        result = json.loads(text)
        return OcrResult(
            price=float(result["price"]) if result.get("price") else None,
            product_name=result.get("product_name"),
            confidence=result.get("confidence", "low"),
            raw_text=result.get("raw_text"),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"OCR failed: {e}")


# ── Price reporting ────────────────────────────────────────────────────────────

class PriceReportRequest(BaseModel):
    product_id: int
    store_chain: str
    price: float
    image_base64: Optional[str] = None


@router.post("/report-price")
async def report_price(body: PriceReportRequest, db: Session = Depends(get_db)):
    """User reports a price they saw in store — updates DB."""
    store = db.query(Store).filter(Store.chain_name == body.store_chain).first()
    if not store:
        raise HTTPException(status_code=404, detail="Store chain not found")

    product = db.query(Product).filter(Product.id == body.product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    from datetime import datetime
    price = Price(
        product_id=body.product_id,
        store_id=store.id,
        price=body.price,
        scraped_at=datetime.utcnow(),
    )
    db.add(price)
    db.commit()

    # Award 10 points if user is logged in (simplified - no auth check here for speed)
    return {"ok": True, "points_earned": 10, "message": "Prix mis à jour, merci !"}
