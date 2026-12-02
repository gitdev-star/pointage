# main.py (collector service)
# Receives ADMS pushes from the biometric devices and exposes device admin
# routes. This service is the only writer of the `attendance` table.
import logging
import os

import sentry_sdk
from fastapi import FastAPI
from sentry_sdk.integrations.fastapi import FastApiIntegration

from app.routers import adms_routes, device_admin_routes, devices

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))

# Silence noisy third-party library internals
for noisy_logger in ("httpx", "httpcore", "asyncio", "urllib3"):
    logging.getLogger(noisy_logger).setLevel(logging.WARNING)

GLITCHTIP_DSN = os.environ.get("GLITCHTIP_DSN")
if GLITCHTIP_DSN:
    sentry_sdk.init(
        dsn=GLITCHTIP_DSN,
        integrations=[FastApiIntegration()],
        environment="collector",
        traces_sample_rate=0.1,
        send_default_pii=False,
        ca_certs="/etc/ssl/glitchtip/fullchain.pem",
    )

logger = logging.getLogger(__name__)

app = FastAPI(title="Collector service", version="1.0.0")

app.include_router(devices.router)
app.include_router(adms_routes.router)
app.include_router(device_admin_routes.router)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "collector"}
