"""Payments gateway entry point. Charge capture is exposed through the charges router."""

from fastapi import FastAPI

from app.charges import capture_charge

app = FastAPI(title="Payments Gateway", version="1.4.0")


@app.post("/v1/charges/{charge_id}/capture")
def capture(charge_id: str, amount_cents: int, idempotency_key: str) -> dict:
    """Capture a previously authorised charge."""
    return capture_charge(charge_id, amount_cents, idempotency_key)
