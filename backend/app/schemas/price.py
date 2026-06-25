from datetime import datetime
from typing import Optional
from pydantic import BaseModel

from app.schemas.store import StoreOut


class PriceBase(BaseModel):
    price: float
    original_price: Optional[float] = None
    is_promotion: bool = False


class PriceCreate(PriceBase):
    product_id: int
    store_id: int


class PriceOut(PriceBase):
    id: int
    product_id: int
    store_id: int
    scraped_at: datetime
    store: Optional[StoreOut] = None
    # Product fields piggy-backed for the detail screen
    product_name: Optional[str] = None
    product_brand: Optional[str] = None
    product_image_url: Optional[str] = None
    nutriscore_grade: Optional[str] = None

    class Config:
        from_attributes = True


class PriceHistory(BaseModel):
    date: datetime
    price: float
    store_id: int
    store_name: str
