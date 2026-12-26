"""Request and response models for the orders API."""

from pydantic import BaseModel, Field


class OrderCreate(BaseModel):
    sku: str = Field(min_length=3, max_length=32)
    quantity: int = Field(ge=1, le=100)
    customer_ref: str | None = Field(default=None, description="Optional caller reference in v1.")


class OrderOut(BaseModel):
    order_id: str
    sku: str
    quantity: int
    status: str
    reservation_id: str | None = None
