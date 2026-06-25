from datetime import datetime
from sqlalchemy import Column, Integer, String, Float, Text, DateTime, Boolean
from app.database import Base


class RequestLog(Base):
    __tablename__ = "request_logs"

    id = Column(Integer, primary_key=True, index=True)
    method = Column(String(10), nullable=False)
    path = Column(String(500), nullable=False)
    status_code = Column(Integer, nullable=False)
    duration_ms = Column(Float, nullable=False)
    client_ip = Column(String(50), nullable=True)
    user_agent = Column(String(300), nullable=True)
    query_params = Column(String(500), nullable=True)
    source = Column(String(50), nullable=True)  # "mobile", "admin", "external"
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class AILog(Base):
    __tablename__ = "ai_logs"

    id = Column(Integer, primary_key=True, index=True)
    model = Column(String(100), nullable=False)
    task = Column(String(100), nullable=True)        # "extract_prices", "vision", etc.
    prompt_tokens = Column(Integer, nullable=True)
    response_tokens = Column(Integer, nullable=True)
    prompt_preview = Column(Text, nullable=True)
    response_preview = Column(Text, nullable=True)
    duration_ms = Column(Float, nullable=True)
    success = Column(Boolean, default=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class ScraperLog(Base):
    __tablename__ = "scraper_logs"

    id = Column(Integer, primary_key=True, index=True)
    chain_name = Column(String(50), nullable=False)
    status = Column(String(20), nullable=False)      # "running", "success", "error"
    products_found = Column(Integer, default=0)
    products_updated = Column(Integer, default=0)
    duration_ms = Column(Float, nullable=True)
    error_message = Column(Text, nullable=True)
    triggered_by = Column(String(50), default="cron")  # "cron", "manual"
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    finished_at = Column(DateTime, nullable=True)
