from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class StoreBase(BaseModel):
    chain_name: str
    name: str
    address: Optional[str] = None
    city: Optional[str] = None
    postal_code: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    logo_url: Optional[str] = None
    website_url: Optional[str] = None


class StoreCreate(StoreBase):
    pass


class StoreOut(StoreBase):
    id: int
    distance_km: Optional[float] = None
    opening_hours: Optional[dict] = None
    created_at: datetime

    class Config:
        from_attributes = True
