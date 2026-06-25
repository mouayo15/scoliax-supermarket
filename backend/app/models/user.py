from datetime import datetime
from sqlalchemy import Column, Integer, String, Boolean, Float, DateTime
from app.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    full_name = Column(String, nullable=True)
    is_guest = Column(Boolean, default=False)
    points = Column(Integer, default=0)
    home_lat = Column(Float, nullable=True)
    home_lng = Column(Float, nullable=True)
    radius_km = Column(Integer, default=5)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_login = Column(DateTime, nullable=True)
