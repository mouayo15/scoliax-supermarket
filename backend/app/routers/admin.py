import asyncio
import os
import secrets
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy.orm import Session
from sqlalchemy import func, desc
import pytz

from app.database import get_db, SessionLocal
from app.models.store import Store
from app.models.product import Product
from app.models.price import Price
from app.models.admin_log import RequestLog, AILog, ScraperLog
from app.tasks.scheduler import scheduler, run_scraper
from app.services.ai_price_scraper import PRICE_SCRAPING_PROMPT, scrape_prices_for_products
from app.services.openfoodfacts import import_all_categories
from app.services.open_prices import import_prices_from_open_prices

_basic = HTTPBasic()
_ADMIN_USER = os.getenv("ADMIN_USERNAME", "admin")
_ADMIN_PASS = os.getenv("ADMIN_PASSWORD", "")

def _verify_admin(credentials: HTTPBasicCredentials = Depends(_basic)):
    ok_user = secrets.compare_digest(credentials.username.encode(), _ADMIN_USER.encode())
    ok_pass = secrets.compare_digest(credentials.password.encode(), _ADMIN_PASS.encode())
    if not (ok_user and ok_pass):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Accès refusé",
            headers={"WWW-Authenticate": "Basic"},
        )

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(_verify_admin)])
PARIS_TZ = pytz.timezone("Europe/Paris")

# ── Shared in-memory state for long-running background tasks ──────────────────
_import_state: dict = {"running": False, "done": 0, "total": 0, "log": [], "finished_at": None}
_scrape_state: dict = {"running": False, "done": 0, "total": 0, "log": [], "errors": 0, "finished_at": None}
_open_prices_state: dict = {"running": False, "done": 0, "total": 0, "log": [], "errors": 0, "finished_at": None}


# ── Stats ──────────────────────────────────────────────────────────────────────

@router.get("/stats")
def get_stats(db: Session = Depends(get_db)):
    now_paris = datetime.now(PARIS_TZ)
    today_start = now_paris.replace(hour=0, minute=0, second=0, microsecond=0)

    stores_count = db.query(func.count(Store.id)).scalar()
    products_count = db.query(func.count(Product.id)).scalar()
    prices_count = db.query(func.count(Price.id)).scalar()
    ai_calls_today = db.query(func.count(AILog.id)).filter(
        AILog.created_at >= today_start.astimezone(timezone.utc).replace(tzinfo=None)
    ).scalar()
    requests_today = db.query(func.count(RequestLog.id)).filter(
        RequestLog.created_at >= today_start.astimezone(timezone.utc).replace(tzinfo=None)
    ).scalar()
    mobile_requests_today = db.query(func.count(RequestLog.id)).filter(
        RequestLog.source == "mobile",
        RequestLog.created_at >= today_start.astimezone(timezone.utc).replace(tzinfo=None)
    ).scalar()
    avg_response_ms = db.query(func.avg(RequestLog.duration_ms)).filter(
        RequestLog.created_at >= today_start.astimezone(timezone.utc).replace(tzinfo=None)
    ).scalar()

    last_mobile = db.query(RequestLog).filter(
        RequestLog.source == "mobile"
    ).order_by(desc(RequestLog.created_at)).first()

    from datetime import timedelta
    now_utc = datetime.utcnow()
    active_15m = db.query(func.count(func.distinct(RequestLog.client_ip))).filter(
        RequestLog.source == "mobile",
        RequestLog.created_at >= now_utc - timedelta(minutes=15)
    ).scalar()
    active_today = db.query(func.count(func.distinct(RequestLog.client_ip))).filter(
        RequestLog.source == "mobile",
        RequestLog.created_at >= today_start.astimezone(timezone.utc).replace(tzinfo=None)
    ).scalar()

    next_run = None
    job = scheduler.get_job("nightly_scrape") if scheduler.running else None
    if job and job.next_run_time:
        next_run = job.next_run_time.isoformat()

    last_scrape = db.query(ScraperLog).order_by(desc(ScraperLog.created_at)).first()

    return {
        "stores": stores_count,
        "products": products_count,
        "prices": prices_count,
        "ai_calls_today": ai_calls_today,
        "requests_today": requests_today,
        "mobile_requests_today": mobile_requests_today,
        "avg_response_ms": round(avg_response_ms or 0, 1),
        "active_users_15m": active_15m or 0,
        "active_users_today": active_today or 0,
        "last_mobile_request": last_mobile.created_at.isoformat() if last_mobile else None,
        "last_mobile_path": last_mobile.path if last_mobile else None,
        "scheduler_running": scheduler.running,
        "next_scrape": next_run,
        "last_scrape_chain": last_scrape.chain_name if last_scrape else None,
        "last_scrape_status": last_scrape.status if last_scrape else None,
        "last_scrape_at": last_scrape.created_at.isoformat() if last_scrape else None,
        "server_time_paris": now_paris.strftime("%Y-%m-%d %H:%M:%S"),
    }


# ── Logs ───────────────────────────────────────────────────────────────────────

@router.get("/logs")
def get_logs(limit: int = 100, source: str = None, db: Session = Depends(get_db)):
    q = db.query(RequestLog).order_by(desc(RequestLog.created_at))
    if source:
        q = q.filter(RequestLog.source == source)
    logs = q.limit(limit).all()
    return [
        {
            "id": l.id, "method": l.method, "path": l.path,
            "status_code": l.status_code, "duration_ms": l.duration_ms,
            "source": l.source, "client_ip": l.client_ip,
            "query_params": l.query_params, "created_at": l.created_at.isoformat(),
        }
        for l in logs
    ]


@router.get("/ai-logs")
def get_ai_logs(limit: int = 50, db: Session = Depends(get_db)):
    logs = db.query(AILog).order_by(desc(AILog.created_at)).limit(limit).all()
    return [
        {
            "id": l.id, "model": l.model, "task": l.task,
            "prompt_tokens": l.prompt_tokens, "response_tokens": l.response_tokens,
            "prompt_preview": l.prompt_preview, "response_preview": l.response_preview,
            "duration_ms": l.duration_ms, "success": l.success,
            "error_message": l.error_message, "created_at": l.created_at.isoformat(),
        }
        for l in logs
    ]


@router.get("/scraper-logs")
def get_scraper_logs(limit: int = 50, db: Session = Depends(get_db)):
    logs = db.query(ScraperLog).order_by(desc(ScraperLog.created_at)).limit(limit).all()
    return [
        {
            "id": l.id, "chain_name": l.chain_name, "status": l.status,
            "products_found": l.products_found, "products_updated": l.products_updated,
            "duration_ms": l.duration_ms, "error_message": l.error_message,
            "triggered_by": l.triggered_by, "created_at": l.created_at.isoformat(),
            "finished_at": l.finished_at.isoformat() if l.finished_at else None,
        }
        for l in logs
    ]


@router.get("/db")
def get_db_overview(db: Session = Depends(get_db)):
    stores = db.query(Store).all()
    categories = db.query(Product.category, func.count(Product.id)).group_by(Product.category).all()
    promo_count = db.query(func.count(Price.id)).filter(Price.is_promotion == True).scalar()
    latest_prices = db.query(Price).order_by(desc(Price.scraped_at)).limit(5).all()
    return {
        "stores": [{"id": s.id, "name": s.name, "chain": s.chain_name, "city": s.city} for s in stores],
        "categories": [{"name": cat, "count": cnt} for cat, cnt in categories],
        "promo_count": promo_count,
        "latest_prices": [
            {"product_id": p.product_id, "store_id": p.store_id, "price": p.price,
             "is_promo": p.is_promotion, "scraped_at": p.scraped_at.isoformat()}
            for p in latest_prices
        ],
    }


# ── Classic scraper trigger ────────────────────────────────────────────────────

@router.post("/trigger-scrape/{chain}")
async def trigger_scrape(chain: str):
    await run_scraper(chain, triggered_by="manual")
    return {"status": "ok", "chain": chain}


# ── Open Food Facts import ─────────────────────────────────────────────────────

@router.get("/import-status")
def get_import_status():
    return _import_state


async def _run_off_import(page_size: int, max_pages: int):
    global _import_state
    _import_state = {"running": True, "done": 0, "total": 0, "log": [], "finished_at": None}

    def log(msg: str):
        _import_state["log"].append(msg)
        print(f"[OFF Import] {msg}")

    db = SessionLocal()
    try:
        log(f"Connexion a Open Food Facts... ({page_size} produits/page × {max_pages} pages max par catégorie)")
        products = await import_all_categories(page_size=page_size, max_pages=max_pages, on_progress=log)
        _import_state["total"] = len(products)
        log(f"{len(products)} produits recuperes. Enregistrement en base...")

        inserted = updated = 0
        for p in products:
            existing = None
            if p["barcode"]:
                existing = db.query(Product).filter(Product.barcode == p["barcode"]).first()
            if not existing:
                existing = db.query(Product).filter(
                    func.lower(Product.name) == p["name"].lower()
                ).first()

            if existing:
                existing.brand = p["brand"] or existing.brand
                existing.image_url = p["image_url"] or existing.image_url
                existing.nutriscore_grade = p["nutriscore_grade"] or existing.nutriscore_grade
                existing.nova_group = p["nova_group"] or existing.nova_group
                existing.ingredients = p["ingredients"] or existing.ingredients
                existing.unit = p["unit"] or existing.unit
                updated += 1
            else:
                db.add(Product(**p))
                inserted += 1

            _import_state["done"] += 1
            if _import_state["done"] % 50 == 0:
                db.commit()
                log(f"  {_import_state['done']}/{_import_state['total']} traites...")

        db.commit()
        log(f"Termine — {inserted} inseres, {updated} mis a jour.")
    except Exception as e:
        log(f"ERREUR: {e}")
    finally:
        db.close()
        _import_state["running"] = False
        _import_state["finished_at"] = datetime.utcnow().isoformat()


@router.post("/import-openfoodfacts")
async def import_openfoodfacts(background_tasks: BackgroundTasks, page_size: int = 200, max_pages: int = 5):
    if _import_state.get("running"):
        return {"error": "Import already running"}
    background_tasks.add_task(_run_off_import, page_size, max_pages)
    return {"status": "started"}


# ── Open Prices import ─────────────────────────────────────────────────────────

@router.get("/open-prices-status")
def get_open_prices_status():
    return _open_prices_state


async def _run_open_prices_import(limit: int):
    global _open_prices_state
    _open_prices_state = {"running": True, "done": 0, "total": 0, "log": [], "errors": 0, "finished_at": None}

    def log(msg: str):
        _open_prices_state["log"].append(msg)
        if len(_open_prices_state["log"]) > 300:
            _open_prices_state["log"].pop(0)
        print(f"[OpenPrices] {msg}")

    db = SessionLocal()
    try:
        from sqlalchemy import outerjoin
        from app.models import Price as PriceModel

        # Prioritize products without any price, then the rest
        priced_ids = db.query(PriceModel.product_id).distinct().subquery()
        unpriced = db.query(Product).filter(~Product.id.in_(priced_ids)).filter(Product.barcode.isnot(None)).limit(limit).all()
        remaining = limit - len(unpriced)
        if remaining > 0:
            priced = db.query(Product).filter(Product.id.in_(priced_ids)).filter(Product.barcode.isnot(None)).limit(remaining).all()
        else:
            priced = []
        products = unpriced + priced

        stores = db.query(Store).all()
        stores_by_chain = {s.chain_name: s for s in stores}

        _open_prices_state["total"] = len(products)
        log(f"Début — {len(products)} produits ({len(unpriced)} sans prix) | enseignes : {', '.join(stores_by_chain.keys())}")

        def on_progress(i: int, total: int, name: str):
            _open_prices_state["done"] = i
            log(f"[{i+1}/{total}] {name}")

        result = await import_prices_from_open_prices(
            products=products,
            stores_by_chain=stores_by_chain,
            db=db,
            on_progress=on_progress,
            request_delay=0.5,
        )

        _open_prices_state["done"] = result["total"]
        _open_prices_state["errors"] = result["errors"]
        log(
            f"Terminé — {result['saved']} prix sauvegardés | "
            f"{result['not_found']} produits introuvables | "
            f"{result['no_barcode']} sans barcode | "
            f"{result['errors']} erreurs"
        )
    except Exception as e:
        log(f"ERREUR CRITIQUE: {e}")
    finally:
        db.close()
        _open_prices_state["running"] = False
        _open_prices_state["finished_at"] = datetime.utcnow().isoformat()


@router.post("/import-open-prices")
async def import_open_prices(background_tasks: BackgroundTasks, limit: int = 9999):
    if _open_prices_state.get("running"):
        return {"error": "Import Open Prices already running"}
    background_tasks.add_task(_run_open_prices_import, limit)
    return {"status": "started"}


# ── AI Price Scraping ──────────────────────────────────────────────────────────

@router.get("/ai-scrape-status")
def get_ai_scrape_status():
    return _scrape_state


@router.get("/ai-scrape-prompt")
def get_ai_scrape_prompt():
    return {"prompt": PRICE_SCRAPING_PROMPT}


async def _run_ai_price_scrape(limit: int):
    global _scrape_state
    _scrape_state = {"running": True, "done": 0, "total": 0, "log": [], "errors": 0, "finished_at": None}

    def log(msg: str):
        _scrape_state["log"].append(msg)
        if len(_scrape_state["log"]) > 200:
            _scrape_state["log"].pop(0)
        print(f"[AI Scrape] {msg}")

    db = SessionLocal()
    try:
        # Prioritize products with no prices yet, then oldest scraped
        from sqlalchemy import func as sqlfunc, outerjoin
        priced_ids = db.query(Price.product_id).distinct().subquery()
        unpriced = db.query(Product).filter(~Product.id.in_(priced_ids)).limit(limit).all()
        remaining = limit - len(unpriced)
        if remaining > 0:
            priced = db.query(Product).filter(Product.id.in_(priced_ids)).limit(remaining).all()
        else:
            priced = []
        products = unpriced + priced

        stores = db.query(Store).all()
        stores_by_chain = {s.chain_name: s for s in stores}

        _scrape_state["total"] = len(products)
        log(f"Debut — {len(products)} produits ({len(unpriced)} sans prix) x {len(stores_by_chain)} enseignes")
        log(f"Enseignes : {', '.join(stores_by_chain.keys())}")

        def on_progress(i: int, total: int, name: str):
            _scrape_state["done"] = i
            log(f"[{i+1}/{total}] {name}")

        result = await scrape_prices_for_products(
            products=products,
            stores_by_chain=stores_by_chain,
            db=db,
            on_progress=on_progress,
            batch_delay=1.5,
        )

        _scrape_state["done"] = result["total"]
        _scrape_state["errors"] = result["errors"]
        log(
            f"Termine — {result['saved']} prix sauvegardés | "
            f"{result['rejected_low_match']} rejetés (match<0.70) | "
            f"{result['rejected_no_url']} rejetés (sans URL) | "
            f"{result['errors']} erreurs"
        )
    except Exception as e:
        log(f"ERREUR CRITIQUE: {e}")
    finally:
        db.close()
        _scrape_state["running"] = False
        _scrape_state["finished_at"] = datetime.utcnow().isoformat()


@router.post("/ai-price-scrape")
async def ai_price_scrape(background_tasks: BackgroundTasks, limit: int = 500):
    if _scrape_state.get("running"):
        return {"error": "AI scraping already running"}
    background_tasks.add_task(_run_ai_price_scrape, limit)
    return {"status": "started"}


# ── Products list for admin ────────────────────────────────────────────────────

@router.get("/products")
def list_products(
    limit: int = 50,
    offset: int = 0,
    q: str = "",
    no_price: bool = False,
    db: Session = Depends(get_db),
):
    from sqlalchemy import func as sqlfunc

    price_count_sub = (
        db.query(Price.product_id, sqlfunc.count(Price.id).label("cnt"))
        .group_by(Price.product_id)
        .subquery()
    )

    query = db.query(Product, price_count_sub.c.cnt).outerjoin(
        price_count_sub, Product.id == price_count_sub.c.product_id
    )
    if q:
        query = query.filter(Product.name.ilike(f"%{q}%"))
    if no_price:
        query = query.filter(price_count_sub.c.cnt == None)  # noqa: E711

    total = query.count()
    rows = query.order_by(desc(Product.id)).offset(offset).limit(limit).all()

    # counts for summary
    total_no_price = db.query(Product).filter(
        ~Product.id.in_(db.query(Price.product_id).distinct())
    ).count()

    return {
        "total": total,
        "total_no_price": total_no_price,
        "products": [
            {
                "id": p.id, "name": p.name, "brand": p.brand,
                "category": p.category, "unit": p.unit,
                "barcode": p.barcode, "image_url": p.image_url,
                "nutriscore_grade": p.nutriscore_grade,
                "nova_group": p.nova_group,
                "price_count": cnt or 0,
            }
            for p, cnt in rows
        ],
    }


@router.post("/scrape-product/{product_id}")
async def scrape_single_product(product_id: int, db: Session = Depends(get_db)):
    """Run AI price scraping for a single product. Returns immediately with result."""
    from app.services.ai_price_scraper import get_ai_prices
    from datetime import datetime

    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        return {"error": "Produit introuvable"}

    result = await get_ai_prices(
        name=product.name,
        brand=product.brand,
        unit=product.unit,
        category=product.category,
        barcode=getattr(product, "barcode", None),
    )

    if not result or "results" not in result:
        return {"saved": 0, "error": "Aucun résultat IA"}

    stores = db.query(Store).all()
    stores_by_chain = {s.chain_name: s for s in stores}
    now = datetime.utcnow()
    saved = 0

    for entry in result.get("results", []):
        store_name  = entry.get("store", "")
        price_val   = entry.get("price")
        confidence  = entry.get("confidence", "not_found")
        match_score = entry.get("match_score", 0.0)
        url         = entry.get("url", "")

        if confidence in ("not_found", "low"):
            continue
        if not isinstance(price_val, (int, float)) or price_val <= 0 or price_val > 500:
            continue
        if match_score < 0.70:
            continue
        if not url or len(url) < 10:
            continue

        store = stores_by_chain.get(store_name)
        if not store:
            continue

        existing = db.query(Price).filter(
            Price.product_id == product.id,
            Price.store_id == store.id,
        ).first()

        if existing:
            existing.price = round(float(price_val), 2)
            existing.scraped_at = now
        else:
            db.add(Price(
                product_id=product.id,
                store_id=store.id,
                price=round(float(price_val), 2),
                scraped_at=now,
                is_promotion=False,
            ))
        saved += 1

    if saved > 0:
        db.commit()

    return {"saved": saved, "chains": [e.get("store") for e in result.get("results", []) if e.get("price")]}


# ── Admin HTML dashboard ───────────────────────────────────────────────────────

@router.get("/price-reports")
def list_price_reports(status: str = "pending", db: Session = Depends(get_db)):
    from app.models.price_report import PriceReport
    reports = (
        db.query(PriceReport)
        .filter(PriceReport.status == status)
        .order_by(desc(PriceReport.created_at))
        .limit(100)
        .all()
    )
    return [
        {
            "id": r.id,
            "product_id": r.product_id,
            "product_name": r.product.name if r.product else "?",
            "product_image": r.product.image_url if r.product else None,
            "store_id": r.store_id,
            "store_name": r.store.chain_name if r.store else "?",
            "current_price": r.current_price,
            "reported_price": r.reported_price,
            "photo_url": r.photo_url,
            "status": r.status,
            "admin_note": r.admin_note,
            "created_at": r.created_at.isoformat(),
        }
        for r in reports
    ]


@router.post("/price-reports/{report_id}/accept")
def accept_price_report(report_id: int, price: Optional[float] = None, db: Session = Depends(get_db)):
    from app.models.price_report import PriceReport
    report = db.query(PriceReport).filter(PriceReport.id == report_id).first()
    if not report:
        return {"error": "Signalement introuvable"}

    final_price = price if price is not None else report.reported_price
    existing = db.query(Price).filter(
        Price.product_id == report.product_id,
        Price.store_id == report.store_id,
    ).first()
    if existing:
        existing.price = round(final_price, 2)
        existing.scraped_at = datetime.utcnow()
    else:
        db.add(Price(
            product_id=report.product_id,
            store_id=report.store_id,
            price=round(final_price, 2),
            scraped_at=datetime.utcnow(),
            is_promotion=False,
        ))

    report.status = "accepted"
    report.reviewed_at = datetime.utcnow()
    db.commit()
    return {"ok": True, "price_saved": final_price}


@router.post("/price-reports/{report_id}/reject")
def reject_price_report(report_id: int, note: str = "", db: Session = Depends(get_db)):
    from app.models.price_report import PriceReport
    report = db.query(PriceReport).filter(PriceReport.id == report_id).first()
    if not report:
        return {"error": "Signalement introuvable"}
    report.status = "rejected"
    report.admin_note = note or None
    report.reviewed_at = datetime.utcnow()
    db.commit()
    return {"ok": True}


@router.get("/", response_class=HTMLResponse)
def admin_dashboard():
    return HTMLResponse(ADMIN_HTML)


ADMIN_HTML = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>PrixProche Admin</title>
<style>
  *{margin:0;padding:0;box-sizing:border-box}
  body{font-family:'Segoe UI',system-ui,sans-serif;background:#0f172a;color:#e2e8f0;min-height:100vh}
  ::-webkit-scrollbar{width:6px;height:6px}::-webkit-scrollbar-track{background:#1e293b}::-webkit-scrollbar-thumb{background:#334155;border-radius:3px}
  .header{background:#1e293b;border-bottom:1px solid #334155;padding:16px 24px;display:flex;align-items:center;justify-content:space-between;position:sticky;top:0;z-index:100}
  .logo{display:flex;align-items:center;gap:10px;font-size:20px;font-weight:800;color:#fff}
  .logo-badge{background:#00A651;color:#fff;padding:4px 10px;border-radius:6px;font-size:12px;font-weight:700}
  .header-right{display:flex;align-items:center;gap:16px;font-size:13px;color:#94a3b8}
  .status-dot{width:8px;height:8px;border-radius:50%;background:#00A651;display:inline-block;margin-right:6px;box-shadow:0 0 6px #00A651}
  .status-dot.offline{background:#ef4444;box-shadow:0 0 6px #ef4444}
  .tabs{display:flex;gap:2px;background:#0f172a;padding:0 24px;border-bottom:1px solid #1e293b;overflow-x:auto}
  .tab{padding:12px 20px;font-size:13px;font-weight:600;color:#64748b;cursor:pointer;border-bottom:2px solid transparent;transition:.2s;white-space:nowrap}
  .tab.active{color:#00A651;border-bottom-color:#00A651}
  .tab:hover:not(.active){color:#94a3b8}
  .page{display:none;padding:24px;max-width:1400px;margin:0 auto}
  .page.active{display:block}
  .grid-4{display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin-bottom:24px}
  .grid-2{display:grid;grid-template-columns:2fr 1fr;gap:16px;margin-bottom:24px}
  .grid-3{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin-bottom:24px}
  @media(max-width:1100px){.grid-4{grid-template-columns:repeat(2,1fr)}.grid-2{grid-template-columns:1fr}}
  @media(max-width:600px){.grid-4{grid-template-columns:1fr}.grid-3{grid-template-columns:1fr}}
  .card{background:#1e293b;border-radius:12px;padding:20px;border:1px solid #334155}
  .card-title{font-size:11px;font-weight:700;color:#64748b;text-transform:uppercase;letter-spacing:.8px;margin-bottom:12px}
  .stat-value{font-size:36px;font-weight:900;color:#fff;line-height:1}
  .stat-label{font-size:12px;color:#64748b;margin-top:4px}
  .stat-sub{font-size:11px;color:#00A651;margin-top:6px}
  .stat-icon{font-size:24px;margin-bottom:8px}
  .badge{display:inline-flex;align-items:center;padding:2px 8px;border-radius:20px;font-size:11px;font-weight:700}
  .badge-green{background:#052e16;color:#4ade80}
  .badge-red{background:#450a0a;color:#f87171}
  .badge-yellow{background:#422006;color:#fb923c}
  .badge-blue{background:#0c1a2e;color:#60a5fa}
  .badge-purple{background:#1e0a3c;color:#c084fc}
  .badge-gray{background:#1e293b;color:#94a3b8;border:1px solid #334155}
  table{width:100%;border-collapse:collapse;font-size:13px}
  th{text-align:left;padding:10px 12px;font-size:11px;font-weight:700;color:#64748b;text-transform:uppercase;letter-spacing:.5px;border-bottom:1px solid #334155}
  td{padding:10px 12px;border-bottom:1px solid #1e293b;color:#cbd5e1}
  tr:last-child td{border-bottom:none}
  .method{font-weight:700;font-size:11px;font-family:monospace}
  .method.GET{color:#4ade80}.method.POST{color:#60a5fa}.method.PUT{color:#fb923c}.method.DELETE{color:#f87171}
  .path{font-family:monospace;font-size:12px;color:#94a3b8;max-width:280px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .section-header{display:flex;align-items:center;justify-content:space-between;margin-bottom:16px;flex-wrap:wrap;gap:8px}
  .section-title{font-size:16px;font-weight:700;color:#fff}
  .refresh-btn{background:#00A651;color:#fff;border:none;padding:6px 14px;border-radius:8px;font-size:12px;font-weight:600;cursor:pointer}
  .refresh-btn:hover{background:#007A3D}
  .refresh-btn:disabled{background:#334155;color:#64748b;cursor:not-allowed}
  .action-btn{border:none;padding:10px 22px;border-radius:10px;font-size:13px;font-weight:700;cursor:pointer;transition:.15s}
  .action-btn:disabled{opacity:.5;cursor:not-allowed}
  .btn-green{background:#00A651;color:#fff}.btn-green:hover:not(:disabled){background:#007A3D}
  .btn-purple{background:#7c3aed;color:#fff}.btn-purple:hover:not(:disabled){background:#6d28d9}
  .trigger-btn{background:#1e293b;color:#60a5fa;border:1px solid #334155;padding:5px 12px;border-radius:6px;font-size:11px;font-weight:600;cursor:pointer;margin-right:4px}
  .trigger-btn:hover{background:#0f172a}
  .chain-pill{padding:2px 8px;border-radius:4px;font-size:11px;font-weight:700}
  .chain-Lidl{background:#0050AA22;color:#60a5fa}
  .chain-Leclerc{background:#003DA522;color:#818cf8}
  .chain-Carrefour{background:#1A56DB22;color:#93c5fd}
  .chain-Intermarch{background:#E0242422;color:#f87171}
  .progress-bar{height:8px;background:#0f172a;border-radius:4px;overflow:hidden;margin-top:8px}
  .progress-fill{height:100%;background:linear-gradient(90deg,#00A651,#4ade80);border-radius:4px;transition:.4s}
  .empty-state{text-align:center;padding:40px;color:#475569}
  .countdown{font-size:28px;font-weight:900;color:#00A651;font-variant-numeric:tabular-nums}
  .preview-text{font-size:11px;color:#64748b;font-family:monospace;max-height:60px;overflow:hidden;white-space:pre-wrap;word-break:break-all}
  #refresh-indicator{width:8px;height:8px;border-radius:50%;background:#334155;display:inline-block;transition:.3s}
  #refresh-indicator.active{background:#00A651}
  .prompt-box{background:#0f172a;border:1px solid #334155;border-radius:8px;padding:16px;font-family:monospace;font-size:12px;color:#a5f3fc;white-space:pre-wrap;word-break:break-all;max-height:480px;overflow-y:auto;line-height:1.7}
  .log-box{background:#0f172a;border:1px solid #334155;border-radius:8px;padding:12px;font-family:monospace;font-size:11px;white-space:pre-wrap;max-height:220px;overflow-y:auto;line-height:1.8;color:#64748b}
  .nutri-A{background:#038141;color:#fff;padding:1px 6px;border-radius:3px;font-size:10px;font-weight:800}
  .nutri-B{background:#85BB2F;color:#fff;padding:1px 6px;border-radius:3px;font-size:10px;font-weight:800}
  .nutri-C{background:#FECF00;color:#000;padding:1px 6px;border-radius:3px;font-size:10px;font-weight:800}
  .nutri-D{background:#EE8100;color:#fff;padding:1px 6px;border-radius:3px;font-size:10px;font-weight:800}
  .nutri-E{background:#E63312;color:#fff;padding:1px 6px;border-radius:3px;font-size:10px;font-weight:800}
  .nova-1{color:#74B943;font-weight:700;font-size:11px}.nova-2{color:#FECF00;font-weight:700;font-size:11px}
  .nova-3{color:#EE8100;font-weight:700;font-size:11px}.nova-4{color:#E63312;font-weight:700;font-size:11px}
  .prod-img{width:36px;height:36px;object-fit:contain;border-radius:4px;background:#0f172a}
  .ms{color:#94a3b8;font-size:11px}
</style>
</head>
<body>

<div class="header">
  <div class="logo">🛒 <span>PrixProche</span><span class="logo-badge">ADMIN</span></div>
  <div class="header-right">
    <span><span class="status-dot" id="api-dot"></span><span id="api-status">Connexion...</span></span>
    <span id="server-time">--:--:--</span>
    <span><span id="refresh-indicator"></span> Auto-refresh</span>
  </div>
</div>

<div class="tabs">
  <div class="tab active" onclick="showTab('overview',this)">Vue d'ensemble</div>
  <div class="tab" onclick="showTab('import',this)">💶 Prix &amp; IA Scraping</div>
  <div class="tab" onclick="showTab('products',this)">Produits</div>
  <div class="tab" onclick="showTab('logs',this)">Requêtes API</div>
  <div class="tab" onclick="showTab('ai',this)">IA Gemini</div>
  <div class="tab" onclick="showTab('scraper',this)">Scraper</div>
  <div class="tab" onclick="showTab('db',this)">Base de données</div>
  <div class="tab" onclick="showTab('reports',this)">🚩 Signalements <span id="reports-badge" style="background:#ef4444;color:#fff;border-radius:10px;padding:1px 7px;font-size:11px;margin-left:4px;display:none">0</span></div>
</div>

<!-- OVERVIEW -->
<div id="tab-overview" class="page active">
  <div class="grid-4">
    <div class="card"><div class="stat-icon">🏪</div><div class="stat-value" id="s-stores">—</div><div class="stat-label">Magasins</div></div>
    <div class="card"><div class="stat-icon">🥛</div><div class="stat-value" id="s-products">—</div><div class="stat-label">Produits</div></div>
    <div class="card"><div class="stat-icon">💶</div><div class="stat-value" id="s-prices">—</div><div class="stat-label">Prix enregistrés</div></div>
    <div class="card"><div class="stat-icon">📱</div><div class="stat-value" id="s-mobile">—</div><div class="stat-label">Requêtes mobile</div><div class="stat-sub" id="s-mobile-last">—</div></div>
  </div>
  <div class="grid-2">
    <div class="card">
      <div class="section-header"><span class="section-title">Activité en temps réel</span><span class="badge badge-green" id="reqs-badge">0 req/min</span></div>
      <table><thead><tr><th>Méthode</th><th>Endpoint</th><th>Statut</th><th>Durée</th><th>Source</th><th>Heure</th></tr></thead>
      <tbody id="overview-logs-body"><tr><td colspan="6" class="empty-state">Chargement...</td></tr></tbody></table>
    </div>
    <div class="card">
      <div class="card-title">Système</div>
      <div style="display:flex;flex-direction:column;gap:12px">
        <div><div style="display:flex;justify-content:space-between;font-size:13px"><span style="color:#94a3b8">Temps réponse moyen</span><span id="s-avg-ms" style="color:#4ade80;font-weight:700">—</span></div></div>
        <div style="border-top:1px solid #334155;padding-top:12px"><div class="card-title">👥 Utilisateurs actifs</div><div style="display:flex;gap:24px;margin-top:6px"><div><div style="font-size:28px;font-weight:900;color:#4ade80" id="s-active-15m">—</div><div style="font-size:11px;color:#64748b">15 dernières min</div></div><div><div style="font-size:28px;font-weight:900;color:#fff" id="s-active-today">—</div><div style="font-size:11px;color:#64748b">aujourd'hui</div></div></div></div>
        <div style="border-top:1px solid #334155;padding-top:12px"><div class="card-title">Dernier import Open Prices</div><div style="font-size:13px" id="s-last-scrape">—</div></div>
        <div style="border-top:1px solid #334155;padding-top:12px"><div class="card-title">Requêtes aujourd'hui</div><div style="font-size:28px;font-weight:900;color:#fff" id="s-reqs-today">—</div><div style="font-size:11px;color:#64748b">dont <span id="s-ai-today">—</span> appels IA</div></div>
      </div>
    </div>
  </div>
</div>

<!-- IMPORT & AI SCRAPING -->
<div id="tab-import" class="page">
  <div class="grid-2" style="margin-bottom:24px">
    <!-- Open Prices Import -->
    <div class="card">
      <div class="card-title">💶 Importer les prix depuis Open Prices</div>
      <p style="font-size:13px;color:#94a3b8;margin-bottom:16px;line-height:1.6">
        Récupère les prix réels depuis <strong style="color:#e2e8f0">prices.openfoodfacts.org</strong>
        pour chaque produit du catalogue (par code-barres). Gratuit, sans IA, données crowdsourcées.
      </p>
      <div style="display:flex;align-items:center;gap:12px;margin-bottom:16px;flex-wrap:wrap">
        <label style="font-size:12px;color:#64748b">Limite produits :</label>
        <select id="op-limit" style="background:#0f172a;color:#e2e8f0;border:1px solid #334155;padding:5px 10px;border-radius:6px;font-size:12px">
          <option value="50">50 (test)</option>
          <option value="500">500</option>
          <option value="9999" selected>Tous</option>
        </select>
        <button class="action-btn btn-green" id="btn-import-op" onclick="startOpenPricesImport()">⬇ Lancer l'import</button>
      </div>
      <div id="op-progress-wrap" style="display:none">
        <div style="display:flex;justify-content:space-between;font-size:12px;color:#64748b;margin-bottom:4px">
          <span id="op-prog-label">En cours…</span><span id="op-prog-pct">0%</span>
        </div>
        <div class="progress-bar"><div class="progress-fill" id="op-prog-bar" style="width:0%"></div></div>
        <div class="log-box" id="op-log" style="margin-top:10px"></div>
      </div>
    </div>
    <!-- AI Scrape -->
    <div class="card">
      <div class="card-title">🤖 Scraping IA des prix (Gemini 2.5 Flash)</div>
      <p style="font-size:13px;color:#94a3b8;margin-bottom:16px;line-height:1.6">
        Pour chaque produit, envoie le prompt ci-dessous à <strong style="color:#e2e8f0">Gemini</strong>
        pour obtenir des prix réalistes chez Lidl, Leclerc, Carrefour et Intermarché.
      </p>
      <div style="display:flex;align-items:center;gap:12px;margin-bottom:16px;flex-wrap:wrap">
        <label style="font-size:12px;color:#64748b">Limite produits :</label>
        <select id="scrape-limit" style="background:#0f172a;color:#e2e8f0;border:1px solid #334155;padding:5px 10px;border-radius:6px;font-size:12px">
          <option value="20">20 (test)</option><option value="100" selected>100</option><option value="500">500</option><option value="9999">Tous</option>
        </select>
        <button class="action-btn btn-purple" id="btn-ai-scrape" onclick="startAIScrape()">✨ Lancer le scraping IA</button>
      </div>
      <div id="scrape-progress-wrap" style="display:none">
        <div style="display:flex;justify-content:space-between;font-size:12px;color:#64748b;margin-bottom:4px">
          <span id="scrape-prog-label">En cours…</span><span id="scrape-prog-pct">0%</span>
        </div>
        <div class="progress-bar"><div class="progress-fill" id="scrape-prog-bar" style="width:0%"></div></div>
        <div class="log-box" id="scrape-log" style="margin-top:10px"></div>
      </div>
    </div>
  </div>
  <!-- Prompt display -->
  <div class="card">
    <div class="section-header">
      <span class="section-title">📝 Prompt envoyé à Gemini pour chaque produit</span>
      <button class="refresh-btn" onclick="loadPrompt()">Actualiser</button>
    </div>
    <p style="font-size:12px;color:#64748b;margin-bottom:12px">
      Les variables <code style="color:#c084fc">{name}</code> <code style="color:#c084fc">{brand}</code>
      <code style="color:#c084fc">{unit}</code> <code style="color:#c084fc">{category}</code>
      sont remplacées par les données réelles de chaque produit avant l'envoi.
    </p>
    <div class="prompt-box" id="prompt-display">Chargement…</div>
  </div>
</div>

<!-- PRODUCTS -->
<div id="tab-products" class="page">
  <div class="section-header">
    <span class="section-title">Catalogue produits</span>
    <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
      <input id="prod-search" type="text" placeholder="Rechercher un produit…"
        style="background:#1e293b;color:#e2e8f0;border:1px solid #334155;padding:6px 12px;border-radius:8px;font-size:12px;width:220px"
        oninput="_prodOffset=0;loadProducts()" />
      <button id="btn-no-price" class="action-btn" onclick="toggleNoPrice()"
        style="background:#1e293b;border:1px solid #334155;color:#94a3b8;padding:5px 12px;font-size:12px;border-radius:6px;cursor:pointer">
        Sans prix uniquement
      </button>
      <button class="refresh-btn" onclick="loadProducts()">Actualiser</button>
    </div>
  </div>
  <div class="card">
    <div style="display:flex;gap:16px;font-size:12px;color:#64748b;margin-bottom:12px;align-items:center">
      <span>Total : <strong style="color:#e2e8f0" id="prod-total">—</strong> produits</span>
      <span style="color:#f87171">Sans prix : <strong id="prod-no-price-count">—</strong></span>
    </div>
    <table>
      <thead><tr><th></th><th>Nom</th><th>Marque</th><th>Catégorie</th><th>Unité</th><th>Nutri</th><th>Nova</th><th>Barcode</th><th>Prix</th><th>Action</th></tr></thead>
      <tbody id="products-body"><tr><td colspan="10" class="empty-state">Chargement…</td></tr></tbody>
    </table>
    <div style="display:flex;gap:8px;margin-top:12px;align-items:center">
      <button class="refresh-btn" id="prod-prev" onclick="prodPage(-1)" style="background:#334155">&#9664; Précédent</button>
      <span id="prod-page-info" style="font-size:12px;color:#64748b">Page 1</span>
      <button class="refresh-btn" id="prod-next" onclick="prodPage(1)">Suivant &#9654;</button>
    </div>
  </div>
</div>

<!-- LOGS -->
<div id="tab-logs" class="page">
  <div class="section-header">
    <span class="section-title">Journal des requêtes API</span>
    <div>
      <select id="log-source-filter" onchange="loadLogs()" style="background:#1e293b;color:#e2e8f0;border:1px solid #334155;padding:6px 10px;border-radius:8px;font-size:12px;margin-right:8px">
        <option value="">Toutes les sources</option><option value="mobile">Mobile</option><option value="external">External</option>
      </select>
      <button class="refresh-btn" onclick="loadLogs()">Actualiser</button>
    </div>
  </div>
  <div class="card">
    <table><thead><tr><th>#</th><th>Méthode</th><th>Endpoint</th><th>Params</th><th>Statut</th><th>Durée</th><th>Source</th><th>IP</th><th>Heure</th></tr></thead>
    <tbody id="logs-body"><tr><td colspan="9" class="empty-state">Chargement...</td></tr></tbody></table>
  </div>
</div>

<!-- AI -->
<div id="tab-ai" class="page">
  <div class="section-header"><span class="section-title">Appels Gemini AI</span><button class="refresh-btn" onclick="loadAILogs()">Actualiser</button></div>
  <div class="grid-3">
    <div class="card"><div class="card-title">Appels total</div><div class="stat-value" id="ai-total">0</div></div>
    <div class="card"><div class="card-title">Succès</div><div class="stat-value" style="color:#4ade80" id="ai-success">0</div></div>
    <div class="card"><div class="card-title">Erreurs</div><div class="stat-value" style="color:#f87171" id="ai-errors">0</div></div>
  </div>
  <div class="card">
    <table><thead><tr><th>#</th><th>Modèle</th><th>Tâche</th><th>Tokens in/out</th><th>Durée</th><th>Statut</th><th>Réponse</th><th>Heure</th></tr></thead>
    <tbody id="ai-body"><tr><td colspan="8" class="empty-state">Aucun appel IA</td></tr></tbody></table>
  </div>
</div>

<!-- SCRAPER -->
<div id="tab-scraper" class="page">
  <div class="section-header">
    <span class="section-title">Scraper Playwright</span>
    <div>
      <button class="trigger-btn" onclick="triggerScrape('Lidl')">&#9654; Lidl</button>
      <button class="trigger-btn" onclick="triggerScrape('Leclerc')">&#9654; Leclerc</button>
      <button class="trigger-btn" onclick="triggerScrape('Carrefour')">&#9654; Carrefour</button>
      <button class="trigger-btn" onclick="triggerScrape('Intermarch')">&#9654; Intermarché</button>
    </div>
  </div>
  <div class="grid-3" style="margin-bottom:24px">
    <div class="card"><div class="card-title">Cron — 03:00 Paris</div><div class="countdown" id="sc-countdown">—</div><div style="font-size:12px;color:#64748b;margin-top:6px" id="sc-next">—</div><div style="font-size:12px;margin-top:8px" id="sc-scheduler-status">—</div></div>
    <div class="card"><div class="card-title">Total exécutions</div><div class="stat-value" id="sc-total-runs">—</div><div class="stat-label">dont <span id="sc-errors">0</span> erreurs</div></div>
    <div class="card"><div class="card-title">Dernière exécution</div><div style="font-size:13px" id="sc-last">—</div></div>
  </div>
  <div class="card">
    <div class="section-header"><span class="section-title">Historique</span><button class="refresh-btn" onclick="loadScraperLogs()">Actualiser</button></div>
    <table><thead><tr><th>#</th><th>Chaîne</th><th>Statut</th><th>Trouvés</th><th>MàJ</th><th>Durée</th><th>Par</th><th>Début</th><th>Fin</th></tr></thead>
    <tbody id="scraper-body"><tr><td colspan="9" class="empty-state">Aucune exécution</td></tr></tbody></table>
  </div>
</div>

<!-- SIGNALEMENTS -->
<div id="tab-reports" class="page">
  <div class="section-header">
    <span class="section-title">🚩 Signalements de prix</span>
    <div style="display:flex;gap:8px;align-items:center">
      <select id="reports-filter" onchange="loadReports()" style="background:#1e293b;color:#e2e8f0;border:1px solid #334155;padding:5px 10px;border-radius:6px;font-size:12px">
        <option value="pending">En attente</option>
        <option value="accepted">Acceptés</option>
        <option value="rejected">Refusés</option>
      </select>
      <button class="refresh-btn" onclick="loadReports()">Actualiser</button>
    </div>
  </div>
  <div id="reports-list" style="display:flex;flex-direction:column;gap:12px">
    <div class="card"><div class="empty-state">Chargement…</div></div>
  </div>
</div>

<!-- DB -->
<div id="tab-db" class="page">
  <div class="section-header"><span class="section-title">Base de données</span><button class="refresh-btn" onclick="loadDB()">Actualiser</button></div>
  <div class="grid-2">
    <div class="card"><div class="card-title">Magasins</div><table><thead><tr><th>ID</th><th>Chaîne</th><th>Nom</th><th>Ville</th></tr></thead><tbody id="db-stores-body"></tbody></table></div>
    <div class="card"><div class="card-title">Produits par catégorie</div><div id="db-categories">Chargement...</div></div>
  </div>
  <div class="card"><div class="card-title">Derniers prix</div><table><thead><tr><th>Produit</th><th>Magasin</th><th>Prix</th><th>Promo</th><th>Scraped at</th></tr></thead><tbody id="db-prices-body"></tbody></table></div>
</div>

<script>
let stats = {};
let nextRunTime = null;
let _prodOffset = 0;
const PROD_LIMIT = 50;
let _importPoll = null;
let _scrapePoll = null;

function showTab(name, el) {
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.getElementById('tab-' + name).classList.add('active');
  if (el) el.classList.add('active');
  if (name === 'logs') loadLogs();
  if (name === 'ai') loadAILogs();
  if (name === 'scraper') loadScraperLogs();
  if (name === 'db') loadDB();
  if (name === 'products') { _prodOffset=0; loadProducts(); }
  if (name === 'import') { loadPrompt(); resumePolls(); }
  if (name === 'reports') loadReports();
}

const fmt = iso => { if(!iso)return'—'; const d=new Date(iso); return isNaN(d)?'—':d.toLocaleTimeString('fr-FR',{hour:'2-digit',minute:'2-digit',second:'2-digit'}); };
const fmtFull = iso => { if(!iso)return'—'; const d=new Date(iso); return isNaN(d)?'—':d.toLocaleString('fr-FR'); };
const statusBadge = c => `<span class="badge ${c<300?'badge-green':c<500?'badge-yellow':'badge-red'}">${c}</span>`;
const sourceBadge = s => { const m={mobile:'badge-blue',admin:'badge-gray',external:'badge-gray',docs:'badge-gray'}; return `<span class="badge ${m[s]||'badge-gray'}">${s||'?'}</span>`; };
const chainBadge = c => `<span class="chain-pill chain-${c}">${c}</span>`;
const msFormat = ms => !ms?'—':ms<1000?`${Math.round(ms)}ms`:`${(ms/1000).toFixed(1)}s`;
const nutriBadge = g => !g?'—':`<span class="nutri-${g.toUpperCase()}">${g.toUpperCase()}</span>`;
const novaBadge = n => !n?'—':`<span class="nova-${n}">NOVA ${n}</span>`;

async function loadStats() {
  try {
    const r = await fetch('/admin/stats'); stats = await r.json();
    document.getElementById('api-dot').className='status-dot';
    document.getElementById('api-status').textContent='API en ligne';
    document.getElementById('server-time').textContent=stats.server_time_paris;
    document.getElementById('s-stores').textContent=stats.stores;
    document.getElementById('s-products').textContent=stats.products;
    document.getElementById('s-prices').textContent=stats.prices;
    document.getElementById('s-mobile').textContent=stats.mobile_requests_today;
    document.getElementById('s-mobile-last').textContent=stats.last_mobile_path?'Dernier: '+stats.last_mobile_path:'Aucune requête mobile';
    document.getElementById('s-avg-ms').textContent=stats.avg_response_ms+' ms';
    document.getElementById('s-active-15m').textContent=stats.active_users_15m;
    document.getElementById('s-active-today').textContent=stats.active_users_today;
    document.getElementById('s-reqs-today').textContent=stats.requests_today;
    document.getElementById('s-ai-today').textContent=stats.ai_calls_today;
    // Show last Open Prices import status
    fetch('/admin/open-prices-status').then(r=>r.json()).then(op=>{
      const el=document.getElementById('s-last-scrape');
      if(!el) return;
      if(op.running) {
        el.innerHTML=`<span class="badge badge-yellow">⟳ En cours — ${op.done}/${op.total}</span>`;
      } else if(op.finished_at) {
        const saved=op.log.length?op.log[op.log.length-1]:'';
        el.innerHTML=`<span class="badge badge-green">✓ Terminé</span> ${fmtFull(op.finished_at)}<br><span style="font-size:11px;color:#64748b">${saved}</span>`;
      } else {
        el.textContent='Aucun import lancé';
      }
    }).catch(()=>{});
    const ind=document.getElementById('refresh-indicator'); ind.classList.add('active'); setTimeout(()=>ind.classList.remove('active'),300);
  } catch(e) { document.getElementById('api-dot').className='status-dot offline'; document.getElementById('api-status').textContent='API hors ligne'; }
}

function updateCountdown() {
  const ids=['s-countdown','sc-countdown'];
  if(!nextRunTime){ids.forEach(id=>{const e=document.getElementById(id);if(e)e.textContent='—';});return;}
  const diff=nextRunTime-Date.now();
  if(diff<0){ids.forEach(id=>{const e=document.getElementById(id);if(e)e.textContent='En cours...';});return;}
  const h=Math.floor(diff/3600000),m=Math.floor((diff%3600000)/60000),s=Math.floor((diff%60000)/1000);
  const str=`${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`;
  ids.forEach(id=>{const e=document.getElementById(id);if(e)e.textContent=str;});
}

async function loadLogs() {
  const source=document.getElementById('log-source-filter')?.value||'';
  const r=await fetch('/admin/logs?limit=100'+(source?'&source='+source:''));
  const logs=await r.json();
  const row=(l,full)=>`<tr>
    <td style="color:#475569;font-size:11px">${l.id}</td>
    <td><span class="method ${l.method}">${l.method}</span></td>
    <td class="path" title="${l.path}">${l.path}</td>
    ${full?`<td class="path" style="font-size:11px">${(l.query_params||'').substring(0,40)||'—'}</td>`:''}
    <td>${statusBadge(l.status_code)}</td><td class="ms">${msFormat(l.duration_ms)}</td>
    <td>${sourceBadge(l.source)}</td>
    ${full?`<td class="ms">${l.client_ip||'—'}</td>`:''}
    <td class="ms">${fmt(l.created_at)}</td></tr>`;
  const ob=document.getElementById('overview-logs-body');
  if(ob) ob.innerHTML=logs.slice(0,20).map(l=>row(l,false)).join('')||'<tr><td colspan="6" class="empty-state">Aucune requête</td></tr>';
  const lb=document.getElementById('logs-body');
  if(lb) lb.innerHTML=logs.map(l=>row(l,true)).join('')||'<tr><td colspan="9" class="empty-state">Aucune requête</td></tr>';
  const oneMinAgo=Date.now()-60000;
  const recent=logs.filter(l=>new Date(l.created_at+'Z')>oneMinAgo).length;
  const badge=document.getElementById('reqs-badge'); if(badge) badge.textContent=recent+' req/min';
}

async function loadAILogs() {
  const r=await fetch('/admin/ai-logs?limit=50'); const logs=await r.json();
  document.getElementById('ai-total').textContent=logs.length;
  document.getElementById('ai-success').textContent=logs.filter(l=>l.success).length;
  document.getElementById('ai-errors').textContent=logs.filter(l=>!l.success).length;
  document.getElementById('ai-body').innerHTML=logs.length?logs.map(l=>`<tr>
    <td style="color:#475569;font-size:11px">${l.id}</td>
    <td style="font-size:12px;color:#94a3b8">${l.model||'—'}</td>
    <td><span class="badge badge-blue">${l.task||'—'}</span></td>
    <td class="ms">${l.prompt_tokens||'?'}/${l.response_tokens||'?'}</td>
    <td class="ms">${msFormat(l.duration_ms)}</td>
    <td>${l.success?'<span class="badge badge-green">✓ OK</span>':'<span class="badge badge-red">✗ ERR</span>'}</td>
    <td><div class="preview-text">${(l.response_preview||l.error_message||'—').substring(0,120)}</div></td>
    <td class="ms">${fmt(l.created_at)}</td></tr>`).join('')
    :'<tr><td colspan="8" class="empty-state">Aucun appel IA</td></tr>';
}

async function loadScraperLogs() {
  const r=await fetch('/admin/scraper-logs?limit=50'); const logs=await r.json();
  document.getElementById('sc-total-runs').textContent=logs.length;
  document.getElementById('sc-errors').textContent=logs.filter(l=>l.status==='error').length;
  document.getElementById('sc-scheduler-status').innerHTML=stats.scheduler_running
    ?'<span class="badge badge-green">&#9200; Scheduler actif</span>'
    :'<span class="badge badge-red">&#9888; Scheduler inactif</span>';
  if(stats.next_scrape) document.getElementById('sc-next').textContent='Prochain: '+fmtFull(stats.next_scrape);
  const last=logs[0];
  document.getElementById('sc-last').innerHTML=last
    ?`${chainBadge(last.chain_name)} ${last.status==='success'?'<span class="badge badge-green">Succès</span>':'<span class="badge badge-red">Erreur</span>'} — ${fmtFull(last.created_at)}`:'—';
  document.getElementById('scraper-body').innerHTML=logs.length?logs.map(l=>`<tr>
    <td style="color:#475569;font-size:11px">${l.id}</td><td>${chainBadge(l.chain_name)}</td>
    <td>${l.status==='success'?'<span class="badge badge-green">✓</span>':l.status==='running'?'<span class="badge badge-yellow">⟳</span>':'<span class="badge badge-red">✗</span>'}</td>
    <td style="text-align:center">${l.products_found??'—'}</td><td style="text-align:center">${l.products_updated??'—'}</td>
    <td class="ms">${msFormat(l.duration_ms)}</td>
    <td><span class="badge ${l.triggered_by==='cron'?'badge-blue':'badge-gray'}">${l.triggered_by}</span></td>
    <td class="ms">${fmt(l.created_at)}</td><td class="ms">${fmt(l.finished_at)}</td></tr>`).join('')
    :'<tr><td colspan="9" class="empty-state">Aucune exécution</td></tr>';
}

async function loadDB() {
  const r=await fetch('/admin/db'); const data=await r.json();
  document.getElementById('db-stores-body').innerHTML=data.stores.map(s=>`<tr><td style="color:#475569">${s.id}</td><td>${chainBadge(s.chain)}</td><td>${s.name}</td><td class="ms">${s.city||'—'}</td></tr>`).join('');
  document.getElementById('db-categories').innerHTML=data.categories.map(c=>`
    <div style="display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px solid #1e293b">
      <span style="font-size:13px;color:#94a3b8">${c.name}</span><span style="font-weight:700">${c.count}</span>
    </div><div class="progress-bar"><div class="progress-fill" style="width:${Math.min(100,c.count)}%"></div></div>`).join('');
  document.getElementById('db-prices-body').innerHTML=data.latest_prices.map(p=>`<tr>
    <td style="color:#475569">${p.product_id}</td><td style="color:#475569">${p.store_id}</td>
    <td style="color:#4ade80;font-weight:700">${p.price.toFixed(2)} €</td>
    <td>${p.is_promo?'<span class="badge badge-yellow">PROMO</span>':'—'}</td>
    <td class="ms">${fmtFull(p.scraped_at)}</td></tr>`).join('');
}

let _noPriceFilter=false;
function toggleNoPrice(){
  _noPriceFilter=!_noPriceFilter;_prodOffset=0;
  const btn=document.getElementById('btn-no-price');
  btn.style.background=_noPriceFilter?'#7c3aed':'#1e293b';
  btn.style.color=_noPriceFilter?'#fff':'#94a3b8';
  btn.style.borderColor=_noPriceFilter?'#7c3aed':'#334155';
  loadProducts();
}

function priceBadge(count){
  if(count===0) return '<span class="badge badge-red" style="font-size:10px">Aucun</span>';
  return `<span class="badge badge-green" style="font-size:10px">${count} enseigne${count>1?'s':''}</span>`;
}

async function scrapeProduct(id, btn){
  const orig=btn.textContent;
  btn.disabled=true; btn.textContent='⟳';
  try {
    const r=await fetch(`/admin/scrape-product/${id}`,{method:'POST'});
    const d=await r.json();
    if(d.error){ btn.textContent='✗'; btn.style.color='#f87171'; setTimeout(()=>{btn.textContent=orig;btn.style.color='';btn.disabled=false;},2000); return; }
    if(d.saved>0){
      btn.textContent='✓'; btn.style.color='#4ade80';
      setTimeout(()=>{ loadProducts(); },1500);
    } else {
      btn.textContent='0'; btn.style.color='#f59e0b';
      setTimeout(()=>{btn.textContent=orig;btn.style.color='';btn.disabled=false;},2000);
    }
  } catch(e){ btn.textContent='✗'; btn.disabled=false; }
}

async function loadProducts() {
  const q=document.getElementById('prod-search')?.value||'';
  const noPriceParam=_noPriceFilter?'&no_price=true':'';
  const r=await fetch(`/admin/products?limit=${PROD_LIMIT}&offset=${_prodOffset}&q=${encodeURIComponent(q)}${noPriceParam}`);
  const data=await r.json();
  document.getElementById('prod-total').textContent=data.total;
  document.getElementById('prod-no-price-count').textContent=data.total_no_price??'—';
  document.getElementById('products-body').innerHTML=data.products.length?data.products.map(p=>`<tr>
    <td>${p.image_url?`<img src="${p.image_url}" class="prod-img" onerror="this.style.display='none'">`:'<span style="color:#334155;font-size:20px">📦</span>'}</td>
    <td style="color:#e2e8f0;font-weight:500;max-width:180px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${p.name}">${p.name}</td>
    <td style="color:#94a3b8;font-size:12px">${p.brand||'—'}</td>
    <td><span class="badge badge-gray" style="font-size:10px">${p.category}</span></td>
    <td style="color:#64748b;font-size:12px">${p.unit||'—'}</td>
    <td>${nutriBadge(p.nutriscore_grade)}</td><td>${novaBadge(p.nova_group)}</td>
    <td style="font-family:monospace;font-size:11px;color:#475569">${p.barcode||'—'}</td>
    <td>${priceBadge(p.price_count)}</td>
    <td><button onclick="scrapeProduct(${p.id},this)" style="background:#1e293b;border:1px solid #334155;color:#c084fc;padding:3px 10px;border-radius:5px;font-size:11px;cursor:pointer" title="Scraper avec Gemini IA">✨ IA</button></td>
    </tr>`).join('')
    :`<tr><td colspan="10" class="empty-state">Aucun produit trouvé</td></tr>`;
  document.getElementById('prod-page-info').textContent=`Page ${Math.floor(_prodOffset/PROD_LIMIT)+1} / ${Math.ceil(data.total/PROD_LIMIT)||1}`;
  document.getElementById('prod-prev').disabled=_prodOffset===0;
  document.getElementById('prod-next').disabled=_prodOffset+PROD_LIMIT>=data.total;
}
function prodPage(dir){_prodOffset=Math.max(0,_prodOffset+dir*PROD_LIMIT);loadProducts();}

async function loadPrompt() {
  const el=document.getElementById('prompt-display'); if(!el) return;
  try { const r=await fetch('/admin/ai-scrape-prompt'); const d=await r.json(); el.textContent=d.prompt; }
  catch { el.textContent='Erreur de chargement.'; }
}

async function startOpenPricesImport() {
  const lim=document.getElementById('op-limit').value;
  const btn=document.getElementById('btn-import-op');
  btn.disabled=true; btn.textContent='⟳ Import en cours…';
  document.getElementById('op-progress-wrap').style.display='block';
  document.getElementById('op-log').textContent='';
  const r=await fetch(`/admin/import-open-prices?limit=${lim}`,{method:'POST'});
  const d=await r.json();
  if(d.error){document.getElementById('op-log').textContent=d.error;btn.disabled=false;btn.textContent='⬇ Lancer l\'import';return;}
  startOpenPricesPoll();
}

function startOpenPricesPoll() {
  if(_importPoll) clearInterval(_importPoll);
  _importPoll=setInterval(async()=>{
    const r=await fetch('/admin/open-prices-status'); const s=await r.json();
    const logEl=document.getElementById('op-log');
    if(logEl) logEl.textContent=s.log.slice(-60).join('\n');
    if(logEl) logEl.scrollTop=logEl.scrollHeight;
    const pct=s.total>0?Math.round(s.done/s.total*100):0;
    const bar=document.getElementById('op-prog-bar'); if(bar) bar.style.width=pct+'%';
    document.getElementById('op-prog-label').textContent=s.running?`Traitement ${s.done}/${s.total}…`:'Terminé';
    document.getElementById('op-prog-pct').textContent=pct+'%';
    if(!s.running){
      clearInterval(_importPoll);
      const btn=document.getElementById('btn-import-op');
      if(btn){btn.disabled=false;btn.textContent='⬇ Lancer l\'import';}
      loadStats();
    }
  },1500);
}

async function startAIScrape() {
  const lim=document.getElementById('scrape-limit').value;
  const btn=document.getElementById('btn-ai-scrape');
  btn.disabled=true; btn.textContent='✨ Scraping en cours…';
  document.getElementById('scrape-progress-wrap').style.display='block';
  document.getElementById('scrape-log').textContent='';
  const r=await fetch(`/admin/ai-price-scrape?limit=${lim}`,{method:'POST'});
  const d=await r.json();
  if(d.error){document.getElementById('scrape-log').textContent=d.error;btn.disabled=false;btn.textContent='✨ Lancer le scraping IA';return;}
  startScrapePoll();
}

function startScrapePoll() {
  if(_scrapePoll) clearInterval(_scrapePoll);
  _scrapePoll=setInterval(async()=>{
    const r=await fetch('/admin/ai-scrape-status'); const s=await r.json();
    const logEl=document.getElementById('scrape-log');
    if(logEl) logEl.textContent=s.log.slice(-40).join('\n');
    if(logEl) logEl.scrollTop=logEl.scrollHeight;
    const pct=s.total>0?Math.round(s.done/s.total*100):0;
    const bar=document.getElementById('scrape-prog-bar'); if(bar) bar.style.width=pct+'%';
    document.getElementById('scrape-prog-label').textContent=s.running?`Traitement ${s.done}/${s.total}…`:'Terminé';
    document.getElementById('scrape-prog-pct').textContent=pct+'%';
    if(!s.running){
      clearInterval(_scrapePoll);
      const btn=document.getElementById('btn-ai-scrape');
      if(btn){btn.disabled=false;btn.textContent='✨ Lancer le scraping IA';}
      loadStats();
    }
  },2000);
}

function resumePolls() {
  fetch('/admin/import-status').then(r=>r.json()).then(s=>{if(s.running){document.getElementById('import-progress-wrap').style.display='block';startImportPoll();}});
  fetch('/admin/ai-scrape-status').then(r=>r.json()).then(s=>{if(s.running){document.getElementById('scrape-progress-wrap').style.display='block';startScrapePoll();}});
}

async function triggerScrape(chain) {
  const btn=event.target; btn.disabled=true; btn.textContent='⟳ '+chain;
  try{await fetch('/admin/trigger-scrape/'+encodeURIComponent(chain),{method:'POST'});await loadScraperLogs();}
  finally{btn.disabled=false;btn.textContent='&#9654; '+chain;}
}

async function loadReports() {
  const status = document.getElementById('reports-filter')?.value || 'pending';
  const r = await fetch(`/admin/price-reports?status=${status}`);
  const reports = await r.json();
  // update badge
  if (status === 'pending') {
    const badge = document.getElementById('reports-badge');
    if (badge) { badge.textContent = reports.length; badge.style.display = reports.length ? 'inline' : 'none'; }
  }
  const container = document.getElementById('reports-list');
  if (!container) return;
  if (!reports.length) {
    container.innerHTML = '<div class="card"><div class="empty-state">Aucun signalement ' + status + '</div></div>';
    return;
  }
  container.innerHTML = reports.map(rep => `
    <div class="card" style="display:flex;gap:16px;align-items:flex-start" id="rep-${rep.id}">
      ${rep.product_image ? `<img src="${rep.product_image}" style="width:56px;height:56px;border-radius:8px;object-fit:contain;background:#1e293b;flex-shrink:0" onerror="this.style.display='none'">` : '<div style="width:56px;height:56px;border-radius:8px;background:#1e293b;display:flex;align-items:center;justify-content:center;font-size:24px;flex-shrink:0">📦</div>'}
      <div style="flex:1;min-width:0">
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:6px">
          <span style="color:#e2e8f0;font-weight:600;font-size:14px">${rep.product_name}</span>
          <span class="chain-pill chain-${rep.store_name}">${rep.store_name}</span>
          <span style="font-size:11px;color:#64748b">${fmtFull(rep.created_at)}</span>
        </div>
        <div style="display:flex;gap:16px;align-items:center;margin-bottom:10px;flex-wrap:wrap">
          <div style="font-size:13px;color:#94a3b8">Prix actuel : <strong style="color:#e2e8f0">${rep.current_price.toFixed(2)} €</strong></div>
          <div style="font-size:13px;color:#94a3b8">Prix signalé : <strong style="color:#4ade80;font-size:16px">${rep.reported_price.toFixed(2)} €</strong></div>
        </div>
        ${rep.photo_url ? `<a href="${rep.photo_url}" target="_blank"><img src="${rep.photo_url}" style="max-height:160px;max-width:280px;border-radius:8px;border:1px solid #334155;margin-bottom:10px;display:block" onerror="this.style.display='none'"></a>` : '<div style="font-size:12px;color:#475569;margin-bottom:10px">Pas de photo jointe</div>'}
        ${rep.status === 'pending' ? `
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
          <input id="price-input-${rep.id}" type="number" step="0.01" value="${rep.reported_price.toFixed(2)}"
            style="width:90px;background:#0f172a;color:#e2e8f0;border:1px solid #334155;padding:5px 8px;border-radius:6px;font-size:13px">
          <button onclick="acceptReport(${rep.id})" class="action-btn btn-green" style="padding:5px 14px;font-size:12px">✓ Accepter</button>
          <button onclick="rejectReport(${rep.id})" class="action-btn" style="background:#7f1d1d;border-color:#991b1b;padding:5px 14px;font-size:12px">✗ Refuser</button>
        </div>` : `<span class="badge ${rep.status==='accepted'?'badge-green':'badge-red'}">${rep.status==='accepted'?'Accepté':'Refusé'}</span>${rep.admin_note?`<span style="font-size:11px;color:#64748b;margin-left:8px">${rep.admin_note}</span>`:''}`}
      </div>
    </div>`).join('');
}

async function acceptReport(id) {
  const priceEl = document.getElementById('price-input-' + id);
  const price = parseFloat(priceEl?.value);
  if (isNaN(price) || price <= 0) { alert('Prix invalide'); return; }
  const r = await fetch(`/admin/price-reports/${id}/accept?price=${price}`, {method:'POST'});
  const d = await r.json();
  if (d.ok) loadReports();
}

async function rejectReport(id) {
  const note = prompt('Raison du refus (optionnel) :') ?? '';
  const r = await fetch(`/admin/price-reports/${id}/reject?note=${encodeURIComponent(note)}`, {method:'POST'});
  const d = await r.json();
  if (d.ok) loadReports();
}

loadStats(); loadLogs(); fetch('/admin/price-reports?status=pending').then(r=>r.json()).then(d=>{const b=document.getElementById('reports-badge');if(b&&d.length){b.textContent=d.length;b.style.display='inline';}});
setInterval(()=>{loadStats();loadLogs();},5000);
setInterval(updateCountdown,1000);
</script>
</body>
</html>"""
