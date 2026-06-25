"""One-time migration: add nutriscore_grade, nova_group, ingredients to products table."""
from app.database import engine
from sqlalchemy import text

with engine.connect() as conn:
    # Add columns if they don't exist yet
    for col, typedef in [
        ("nutriscore_grade", "VARCHAR(2)"),
        ("nova_group",       "INTEGER"),
        ("ingredients",      "TEXT"),
    ]:
        try:
            conn.execute(text(f"ALTER TABLE products ADD COLUMN IF NOT EXISTS {col} {typedef}"))
            print(f"  ✓ {col}")
        except Exception as e:
            print(f"  ! {col}: {e}")
    conn.commit()

print("Migration complete.")
