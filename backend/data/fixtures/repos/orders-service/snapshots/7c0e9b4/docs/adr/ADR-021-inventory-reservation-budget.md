# ADR-021: Inventory reservation budget

## Status
Accepted (synthetic fixture)

## Context
Checkout p99 latency exceeded the target. Reservation calls were the largest contributor.

## Decision
Reservations get a 200 ms budget. A reservation that exceeds the budget is reported to the client as 503, so the client can retry.

## Consequences
- Checkout latency falls within target for healthy inventory.
- Implementation must map reservation timeouts to 503. Tracked as ORD-412; until it ships, timeouts may surface as 500.
