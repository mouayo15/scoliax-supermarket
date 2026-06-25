from datetime import datetime
from sqlalchemy import Column, Integer, String, Float, DateTime, JSON
from geoalchemy2 import Geography

from app.database import Base


class Store(Base):
    __tablename__ = "stores"

    id = Column(Integer, primary_key=True, index=True)
    chain_name = Column(String, nullable=False)          # "Lidl", "Leclerc", etc.
    name = Column(String, nullable=False)                # store-specific name
    address = Column(String, nullable=True)
    city = Column(String, nullable=True)
    postal_code = Column(String(10), nullable=True)
    lat = Column(Float, nullable=False)
    lng = Column(Float, nullable=False)
    # PostGIS point for geospatial queries
    location = Column(Geography(geometry_type="POINT", srid=4326))
    opening_hours = Column(JSON, nullable=True)          # {"lun": "8h-20h", ...}
    logo_url = Column(String, nullable=True)
    website_url = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
