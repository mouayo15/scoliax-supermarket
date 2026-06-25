from app.database import engine
from sqlalchemy import inspect

insp = inspect(engine)
cols = insp.get_columns("products")
print("products table columns:")
for c in cols:
    print(f"  {c['name']:<25} {c['type']}")
