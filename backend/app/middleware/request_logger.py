import time
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.models.admin_log import RequestLog

SKIP_PATHS = {"/admin", "/admin/stats", "/admin/logs", "/admin/ai-logs",
              "/admin/scraper-logs", "/admin/db", "/ext/poll", "/favicon.ico"}


def _guess_source(path: str, user_agent: str) -> str:
    ua = (user_agent or "").lower()
    if "expo" in ua or "react-native" in ua or "okhttp" in ua:
        return "mobile"
    if "admin" in path:
        return "admin"
    if path.startswith("/docs") or path.startswith("/openapi"):
        return "docs"
    return "external"


class RequestLoggerMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.url.path in SKIP_PATHS or request.url.path.startswith("/static"):
            return await call_next(request)

        start = time.time()
        response = await call_next(request)
        duration_ms = (time.time() - start) * 1000

        try:
            db: Session = SessionLocal()
            log = RequestLog(
                method=request.method,
                path=request.url.path,
                status_code=response.status_code,
                duration_ms=round(duration_ms, 2),
                client_ip=request.client.host if request.client else None,
                user_agent=(request.headers.get("user-agent") or "")[:300],
                query_params=str(request.query_params)[:500] or None,
                source=_guess_source(request.url.path, request.headers.get("user-agent", "")),
            )
            db.add(log)
            db.commit()
            db.close()
        except Exception:
            pass

        return response
