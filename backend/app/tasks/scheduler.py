import logging
from datetime import datetime, timezone
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
import pytz

from app.database import SessionLocal
from app.models.admin_log import ScraperLog

logger = logging.getLogger("prixproche.scheduler")
PARIS_TZ = pytz.timezone("Europe/Paris")

scheduler = AsyncIOScheduler(timezone=PARIS_TZ)


SCRAPER_MAP = {
    "Lidl": "app.scrapers.lidl.LidlScraper",
    "Carrefour": "app.scrapers.carrefour.CarrefourScraper",
}

PRODUCTS_TO_SCRAPE = ["lait demi-écrémé"]


async def run_scraper(chain: str, triggered_by: str = "cron"):
    db = SessionLocal()
    log = ScraperLog(chain_name=chain, status="running", triggered_by=triggered_by)
    db.add(log)
    db.commit()
    db.refresh(log)

    start = datetime.now(timezone.utc)
    found = 0
    try:
        logger.info(f"[Scraper] Starting {chain}...")

        scraper_path = SCRAPER_MAP.get(chain)
        if not scraper_path:
            logger.warning(f"[Scraper] No scraper configured for {chain}")
            log.status = "skipped"
        else:
            module_path, class_name = scraper_path.rsplit(".", 1)
            import importlib
            module = importlib.import_module(module_path)
            scraper = getattr(module, class_name)()

            for product_name in PRODUCTS_TO_SCRAPE:
                products = await scraper.scrape_product(product_name)
                if products:
                    saved = scraper.save_to_db(products, db)
                    found += saved

            log.status = "success"
            log.products_found = found
        logger.info(f"[Scraper] {chain} done — {found} prices saved.")
    except Exception as e:
        log.status = "error"
        log.error_message = str(e)[:500]
        logger.error(f"[Scraper] {chain} failed: {e}")
    finally:
        log.duration_ms = (datetime.now(timezone.utc) - start).total_seconds() * 1000
        log.finished_at = datetime.now(timezone.utc)
        db.commit()
        db.close()


async def nightly_scrape():
    logger.info("[Cron] 3am nightly scrape starting…")
    for chain in SCRAPER_MAP:
        await run_scraper(chain, triggered_by="cron")
    logger.info("[Cron] Nightly scrape complete.")


def start_scheduler():
    scheduler.add_job(
        nightly_scrape,
        CronTrigger(hour=3, minute=0, timezone=PARIS_TZ),
        id="nightly_scrape",
        name="Nightly price scraping (3h Paris)",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("[Scheduler] Started — nightly scrape at 03:00 Paris time.")


def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown()
