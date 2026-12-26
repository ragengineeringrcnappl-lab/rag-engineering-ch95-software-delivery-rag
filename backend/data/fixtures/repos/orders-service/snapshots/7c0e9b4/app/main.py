"""Orders service entry point. Routes live in app/handlers and are mounted here."""

from fastapi import FastAPI

from app.handlers.orders import router as orders_router

app = FastAPI(title="Orders Service", version="2.0.0")
app.include_router(orders_router)


@app.get("/healthz")
def healthz() -> dict:
    """Liveness probe used by the deployment platform."""
    return {"status": "ok"}
