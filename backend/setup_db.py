import os
from sqlalchemy import create_engine, text

DATABASE_URL = os.environ.get("DATABASE_URL", "")

engine = create_engine(DATABASE_URL)

with engine.connect() as conn:
    print("Enabling PostGIS extension...")
    conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis;"))
    conn.commit()
    print("PostGIS enabled.")

from app.database import Base
from app.models import Store, Product, Price  # noqa

print("Creating tables...")
Base.metadata.create_all(bind=engine)
print("All tables created successfully.")
