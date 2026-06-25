from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class ProductBase(BaseModel):
    name: str
    brand: Optional[str] = None
    category: str
    barcode: Optional[str] = None
    image_url: Optional[str] = None
    unit: Optional[str] = None
    description: Optional[str] = None


class ProductCreate(ProductBase):
    pass


class ProductOut(ProductBase):
    id: int
    created_at: datetime

    class Config:
        from_attributes = True


class ProductWithPrice(ProductOut):
    cheapest_price: Optional[float] = None
    cheapest_store: Optional[str] = None
    cheapest_store_id: Optional[int] = None
    cheapest_store_distance_km: Optional[float] = None
    price_count: int = 0
