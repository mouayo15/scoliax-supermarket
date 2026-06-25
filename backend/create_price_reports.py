import os
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
from sqlalchemy import create_engine, text

engine = create_engine(os.environ["DATABASE_URL"])

statements = [
    """CREATE TABLE IF NOT EXISTS price_reports (
        id SERIAL PRIMARY KEY,
        product_id INTEGER NOT NULL REFERENCES products(id),
        store_id INTEGER NOT NULL REFERENCES stores(id),
        current_price FLOAT NOT NULL,
        reported_price FLOAT NOT NULL,
        photo_url VARCHAR,
        status VARCHAR NOT NULL DEFAULT 'pending',
        admin_note VARCHAR,
        reviewed_at TIMESTAMP,
        created_at TIMESTAMP NOT NULL DEFAULT NOW()
    )""",
    "CREATE INDEX IF NOT EXISTS ix_pr_product ON price_reports(product_id)",
    "CREATE INDEX IF NOT EXISTS ix_pr_status ON price_reports(status)",
    "CREATE INDEX IF NOT EXISTS ix_pr_created ON price_reports(created_at)",
]

with engine.connect() as conn:
    for sql in statements:
        conn.execute(text(sql))
    conn.commit()

print("price_reports table created OK")
