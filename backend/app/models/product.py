from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, Text

from app.database import Base


CATEGORIES = [
    "produits_laitiers",
    "boulangerie",
    "viandes_poissons",
    "fruits_legumes",
    "boissons",
    "epicerie",
    "surgeles",
    "hygiene_beaute",
    "entretien",
    "bebe",
]


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False, index=True)
    brand = Column(String, nullable=True)
    category = Column(String, nullable=False)
    barcode = Column(String(30), nullable=True, unique=True, index=True)
    image_url = Column(String, nullable=True)
    unit = Column(String(60), nullable=True)             # "1L", "500g", "6 x 125 g", etc.
    description = Column(String, nullable=True)
    nutriscore_grade = Column(String(20), nullable=True)  # A B C D E (or not-applicable)
    nova_group = Column(Integer, nullable=True)            # 1 2 3 4
    ingredients = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
