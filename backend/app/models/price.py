from datetime import datetime
from sqlalchemy import Column, Integer, Float, DateTime, ForeignKey, Boolean
from sqlalchemy.orm import relationship

from app.database import Base


class Price(Base):
    __tablename__ = "prices"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    store_id = Column(Integer, ForeignKey("stores.id"), nullable=False, index=True)
    price = Column(Float, nullable=False)                # price in euros
    original_price = Column(Float, nullable=True)        # before promotion
    is_promotion = Column(Boolean, default=False)
    scraped_at = Column(DateTime, default=datetime.utcnow, index=True)

    product = relationship("Product", backref="prices")
    store = relationship("Store", backref="prices")
