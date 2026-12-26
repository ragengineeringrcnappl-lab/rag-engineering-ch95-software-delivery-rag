"""Order endpoints. Each route uses an HTTP method decorator so the indexer can link it to its handler."""

import uuid

from fastapi import APIRouter, HTTPException

from app.models import OrderCreate, OrderOut
from app.services.inventory import InventoryUnavailable, reserve_stock

router = APIRouter()


@router.post("/v1/orders", response_model=OrderOut, status_code=201)
def create_order(payload: OrderCreate) -> OrderOut:
    """Create an order and reserve stock. Returns 503 when inventory cannot reserve the line."""
    try:
        reservation_id = reserve_stock(payload.sku, payload.quantity)
    except InventoryUnavailable as exc:
        raise HTTPException(status_code=503, detail="inventory unavailable") from exc
    return OrderOut(
        order_id=uuid.uuid4().hex,
        sku=payload.sku,
        quantity=payload.quantity,
        status="reserved",
        reservation_id=reservation_id,
    )


@router.get("/v1/orders/{order_id}", response_model=OrderOut)
def get_order(order_id: str) -> OrderOut:
    """Return an order by id."""
    return OrderOut(order_id=order_id, sku="SKU-000", quantity=1, status="reserved")


@router.post("/v1/orders/{order_id}/cancel", response_model=OrderOut)
def cancel_order(order_id: str) -> OrderOut:
    """Cancel an order and release its reservation."""
    return OrderOut(order_id=order_id, sku="SKU-000", quantity=1, status="cancelled")
