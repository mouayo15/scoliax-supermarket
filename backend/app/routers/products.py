import os, shutil, uuid
from typing import List, Optional
from datetime import datetime
from fastapi import APIRouter, Depends, Query, UploadFile, File, Form, HTTPException
from sqlalchemy import text, func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Product, Price, Store
from app.models.price_report import PriceReport
from app.schemas.product import ProductOut, ProductWithPrice
from app.schemas.price import PriceOut, PriceHistory

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

router = APIRouter(prefix="/products", tags=["products"])


@router.get("/search", response_model=List[ProductWithPrice])
def search_products(
    q: str = Query(default="", description="Search query (empty = all products)"),
    lat: float = Query(...),
    lng: float = Query(...),
    radius: float = Query(5.0, description="Radius in km"),
    category: Optional[str] = None,
    chain: Optional[str] = None,
    db: Session = Depends(get_db),
):
    # National-pricing model: stores are chain-level entries (no location).
    # Include stores that have a location within radius OR have no location at all.
    sql = text("""
        WITH nearby_stores AS (
            SELECT id, chain_name, name,
                   CASE
                     WHEN location IS NOT NULL
                     THEN ST_Distance(location::geography, ST_MakePoint(:lng, :lat)::geography) / 1000
                     ELSE 0.0
                   END AS distance_km
            FROM stores
            WHERE (
                location IS NULL
                OR ST_DWithin(location::geography, ST_MakePoint(:lng, :lat)::geography, :radius_m)
            )
            AND (:chain IS NULL OR chain_name ILIKE :chain)
        ),
        latest_prices AS (
            SELECT DISTINCT ON (p.product_id, p.store_id)
                   p.product_id, p.store_id, p.price, p.is_promotion, p.scraped_at
            FROM prices p
            JOIN nearby_stores ns ON ns.id = p.store_id
            ORDER BY p.product_id, p.store_id, p.scraped_at DESC
        ),
        best_prices AS (
            SELECT lp.product_id,
                   MIN(lp.price)                                          AS cheapest_price,
                   (ARRAY_AGG(ns.chain_name ORDER BY lp.price ASC))[1]   AS cheapest_store,
                   (ARRAY_AGG(ns.id ORDER BY lp.price ASC))[1]           AS cheapest_store_id,
                   (ARRAY_AGG(ns.distance_km ORDER BY lp.price ASC))[1]  AS cheapest_store_distance_km,
                   COUNT(*)                                               AS price_count
            FROM latest_prices lp
            JOIN nearby_stores ns ON ns.id = lp.store_id
            GROUP BY lp.product_id
        )
        SELECT pr.*, bp.cheapest_price, bp.cheapest_store, bp.cheapest_store_id,
               bp.cheapest_store_distance_km, bp.price_count
        FROM products pr
        JOIN best_prices bp ON bp.product_id = pr.id
        WHERE (:query = '' OR pr.name ILIKE :query)
          AND (:category IS NULL OR pr.category = :category)
        ORDER BY bp.cheapest_price ASC
        LIMIT 50
    """)

    rows = db.execute(sql, {
        "lat": lat, "lng": lng, "radius_m": radius * 1000,
        "query": f"%{q}%" if q else "",
        "category": category,
        "chain": chain,
    }).mappings().all()

    return [ProductWithPrice(**dict(row)) for row in rows]


@router.get("/{product_id}/prices", response_model=List[PriceOut])
def get_product_prices(
    product_id: int,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    radius: float = 5.0,
    db: Session = Depends(get_db),
):
    product = db.query(Product).filter(Product.id == product_id).first()

    query = (
        db.query(Price)
        .filter(Price.product_id == product_id)
        .order_by(Price.price.asc(), Price.scraped_at.desc())
    )
    prices = query.all()
    # deduplicate: keep only latest price per store
    seen: set = set()
    unique = []
    for p in prices:
        if p.store_id not in seen:
            seen.add(p.store_id)
            out = PriceOut.model_validate(p)
            if product:
                out.product_name = product.name
                out.product_brand = product.brand
                out.product_image_url = product.image_url
                out.nutriscore_grade = product.nutriscore_grade
            unique.append(out)
    return unique


@router.post("/{product_id}/report-price")
async def report_price(
    product_id: int,
    store_id: int = Form(...),
    current_price: float = Form(...),
    reported_price: float = Form(...),
    photo: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
):
    if reported_price <= 0 or reported_price > 500:
        raise HTTPException(status_code=400, detail="Prix invalide")

    photo_url = None
    if photo and photo.filename:
        ext = os.path.splitext(photo.filename)[1].lower()
        if ext not in (".jpg", ".jpeg", ".png", ".webp"):
            raise HTTPException(status_code=400, detail="Format photo invalide")
        filename = f"{uuid.uuid4().hex}{ext}"
        path = os.path.join(UPLOAD_DIR, filename)
        with open(path, "wb") as f:
            shutil.copyfileobj(photo.file, f)
        photo_url = f"/uploads/{filename}"

    report = PriceReport(
        product_id=product_id,
        store_id=store_id,
        current_price=current_price,
        reported_price=reported_price,
        photo_url=photo_url,
        status="pending",
    )
    db.add(report)
    db.commit()
    return {"ok": True, "id": report.id}


@router.get("/{product_id}/history", response_model=List[PriceHistory])
def get_price_history(
    product_id: int,
    store_id: Optional[int] = None,
    days: int = Query(30, le=90),
    db: Session = Depends(get_db),
):
    sql = text("""
        SELECT p.price, p.scraped_at AS date, s.id AS store_id, s.chain_name AS store_name
        FROM prices p
        JOIN stores s ON s.id = p.store_id
        WHERE p.product_id = :product_id
          AND p.scraped_at >= NOW() - INTERVAL ':days days'
          AND (:store_id IS NULL OR p.store_id = :store_id)
        ORDER BY p.scraped_at ASC
    """)
    rows = db.execute(sql, {"product_id": product_id, "days": days, "store_id": store_id}).mappings().all()
    return [PriceHistory(**dict(row)) for row in rows]
