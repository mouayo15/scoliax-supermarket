from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Store, Product, Price
from app.schemas.store import StoreOut
from app.schemas.product import ProductWithPrice

router = APIRouter(prefix="/stores", tags=["stores"])


@router.get("/nearby", response_model=List[StoreOut])
def get_nearby_stores(
    lat: float = Query(..., description="Latitude"),
    lng: float = Query(..., description="Longitude"),
    radius: float = Query(5.0, description="Radius in km"),
    db: Session = Depends(get_db),
):
    # Include stores with no GPS (chain-level entries) so the app always shows something
    sql = text("""
        SELECT
            s.*,
            CASE
              WHEN s.location IS NOT NULL
              THEN ST_Distance(s.location::geography, ST_MakePoint(:lng, :lat)::geography) / 1000
              ELSE 0.5
            END AS distance_km
        FROM stores s
        WHERE (
            s.location IS NULL
            OR ST_DWithin(s.location::geography, ST_MakePoint(:lng, :lat)::geography, :radius_m)
        )
        ORDER BY distance_km ASC
        LIMIT 50
    """)
    rows = db.execute(sql, {"lat": lat, "lng": lng, "radius_m": radius * 1000}).mappings().all()
    return [StoreOut(**dict(row)) for row in rows]


@router.get("/{store_id}", response_model=StoreOut)
def get_store(store_id: int, db: Session = Depends(get_db)):
    store = db.query(Store).filter(Store.id == store_id).first()
    return store


@router.get("/{store_id}/products", response_model=List[ProductWithPrice])
def get_store_products(
    store_id: int,
    category: Optional[str] = None,
    db: Session = Depends(get_db),
):
    from sqlalchemy import func

    query = (
        db.query(Product, func.min(Price.price).label("cheapest_price"))
        .join(Price, Price.product_id == Product.id)
        .filter(Price.store_id == store_id)
    )
    if category:
        query = query.filter(Product.category == category)

    results = query.group_by(Product.id).all()

    output = []
    for product, cheapest_price in results:
        p = ProductWithPrice.model_validate(product)
        p.cheapest_price = cheapest_price
        output.append(p)
    return output
