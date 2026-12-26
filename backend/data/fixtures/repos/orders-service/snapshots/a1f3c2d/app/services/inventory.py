"""Client for the inventory service. Reservations are synchronous with a 2 second budget."""

import uuid

from app.config import INVENTORY_API_KEY

RESERVATION_TIMEOUT_SECONDS = 2.0


class InventoryUnavailable(Exception):
    """The inventory service did not accept the reservation."""


def _call_inventory(sku: str, quantity: int, timeout: float) -> str | None:
    """Stands in for the HTTP call. Returns a reservation id, or None when the service is down."""
    if not INVENTORY_API_KEY or sku.startswith("OOS"):
        return None
    return uuid.uuid5(uuid.NAMESPACE_URL, f"{sku}:{quantity}").hex


def reserve_stock(sku: str, quantity: int) -> str:
    """Reserve stock for an order line. Raises InventoryUnavailable when the reservation fails."""
    reservation = _call_inventory(sku, quantity, timeout=RESERVATION_TIMEOUT_SECONDS)
    if reservation is None:
        raise InventoryUnavailable(f"no stock reservation for {sku}")
    return reservation
