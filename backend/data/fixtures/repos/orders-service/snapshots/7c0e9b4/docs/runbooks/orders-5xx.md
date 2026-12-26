# Runbook: orders 5xx spike

## Symptoms
- The 5xx rate for `POST /v1/orders` in production rises above 2 percent for more than 5 minutes.

## Steps
1. Open the service dashboard and confirm the route and environment.
2. List the deployments of orders-service in the last 6 hours and note the most recent production deployment.
3. Filter traces for the route with error status and group by `exception.type` and `code.function`.
4. If a single exception type dominates and a deployment lines up with its first occurrence, prepare a rollback to the previous commit.
5. Check inventory-service health before rolling back, because a dependency outage gives the same symptom.

## Validation
- A rollback is validated when the 5xx rate returns below 0.5 percent within 10 minutes.
- Correlation with a deployment is a hypothesis until a trace or log links the failing code path to that deployment.
