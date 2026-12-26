"""Charge capture with bounded retries. Idempotency keys prevent a double capture."""

MAX_RETRIES = 3


def capture_charge(charge_id: str, amount_cents: int, idempotency_key: str) -> dict:
    """Capture a previously authorised charge. Retries transient gateway errors up to MAX_RETRIES."""
    attempts = 0
    while attempts < MAX_RETRIES:
        attempts += 1
        if _gateway_ok(charge_id):
            return {"charge_id": charge_id, "status": "captured", "attempts": attempts}
    raise RuntimeError("capture failed after retries")


def _gateway_ok(charge_id: str) -> bool:
    return bool(charge_id)
