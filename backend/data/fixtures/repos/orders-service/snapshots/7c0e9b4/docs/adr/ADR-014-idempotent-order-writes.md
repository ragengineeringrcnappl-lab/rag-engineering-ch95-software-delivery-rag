# ADR-014: Idempotent order writes

## Status
Accepted (synthetic fixture)

## Context
Clients retry `POST /v1/orders` after timeouts. Without a guard, a retry can reserve stock twice.

## Decision
Every order write carries a caller-supplied `customer_ref`. The service treats a repeated reference as the same order.
In v1 the field is optional, so existing clients keep working while they migrate.

## Consequences
- Duplicate reservations are prevented for clients that send `customer_ref`.
- Clients that omit the field get at-least-once semantics and must accept possible duplicates.
