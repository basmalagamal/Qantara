from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import auth, client, company, finance, quotes, rfps
from app.web import pages

STATIC = Path(__file__).parent / "static"

app = FastAPI(title="Qantara API", version="0.2.0")
# Legacy stateless tools (no tenant data): quote simulator, scoping workbench, financial engines.
app.include_router(quotes.router, prefix="/api/v1")
app.include_router(rfps.router, prefix="/api/v1")
app.include_router(finance.router, prefix="/api/v1")
# Marketplace
app.include_router(auth.router, prefix="/api/v1")
app.include_router(client.router, prefix="/api/v1")
app.include_router(company.router, prefix="/api/v1")
app.include_router(pages.router)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Field-level errors without echoing submitted values (which may hold RFP text or passwords)."""
    errors = [{"loc": [str(p) for p in e.get("loc", ())], "type": e.get("type"), "msg": e.get("msg")}
              for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if not request.url.path.startswith(("/app", "/docs", "/redoc")):
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; object-src 'none'; "
            "base-uri 'self'; frame-ancestors 'none'; form-action 'self'")
    return response


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app.mount("/static", StaticFiles(directory=STATIC), name="static")
# The original Deal Desk single page (financial workbench), kept working at its old address.
app.mount("/app", StaticFiles(directory=STATIC / "legacy", html=True), name="app")
