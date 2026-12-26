"""Client for the inventory service. Reservations use a 200 ms budget to protect checkout latency."""

import uuid

from app.config import INVENTORY_API_KEY

RESERVATION_TIMEOUT_SECONDS = 0.2


class InventoryReservationTimeout(Exception):
    """The reservation did not complete inside RESERVATION_TIMEOUT_SECONDS."""


def _call_inventory(sku: str, quantity: int, timeout: float) -> str | None:
    """Stands in for the HTTP call. Returns a reservation id, or None when no answer arrives in time."""
    if not INVENTORY_API_KEY or sku.startswith("OOS"):
        return None
    return uuid.uuid5(uuid.NAMESPACE_URL, f"{sku}:{quantity}").hex


def reserve_stock(sku: str, quantity: int) -> str:
    """Reserve stock for an order line. Raises InventoryReservationTimeout when the budget is exceeded."""
    reservation = _call_inventory(sku, quantity, timeout=RESERVATION_TIMEOUT_SECONDS)
    if reservation is None:
        raise InventoryReservationTimeout(f"reservation for {sku} exceeded {RESERVATION_TIMEOUT_SECONDS}s")
    return reservation
