"""Service configuration. Values come from environment variables with safe local defaults."""

import os

SERVICE_NAME = os.getenv("SERVICE_NAME", "orders-service")
INVENTORY_BASE_URL = os.getenv("INVENTORY_BASE_URL", "http://inventory.internal")
# Synthetic fixture value: planted so the secret scanner has something to redact.
INVENTORY_API_KEY = "SYNTH-NOT-A-REAL-KEY-7f3a9c"
