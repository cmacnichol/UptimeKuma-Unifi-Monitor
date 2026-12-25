import asyncio
import logging
import sys
import uvicorn
from contextlib import asynccontextmanager

from config import config
from webhook import app
from worker import start_worker, PROVIDERS
from kuma_provisioning import provision_kuma
from kuma import close_kuma_client

# Configure basic logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[logging.StreamHandler(sys.stdout)]
)
# httpx logs every request URL at INFO, and Kuma push URLs contain a secret token.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

# Add lifespan to manage background tasks within FastAPI
@asynccontextmanager
async def lifespan(fastapi_app):
    # Startup
    logger.info("Starting UniFi WAN Monitor Helper...")

    # Auto-provision Kuma if credentials provided. This runs beside the worker, which picks up
    # the push URLs as soon as they are set.
    logger.info("Running Uptime Kuma auto-provisioning check...")
    provisioning_task = asyncio.create_task(provision_kuma())
    worker_task = asyncio.create_task(start_worker())

    yield

    # Shutdown
    logger.info("Shutting down...")
    provisioning_task.cancel()
    worker_task.cancel()
    try:
        await worker_task
    except asyncio.CancelledError:
        pass
    # Close all shared HTTP clients gracefully
    await close_kuma_client()
    for provider in PROVIDERS.values():
        client = getattr(provider, '_client', None)
        if client and not client.is_closed:
            await client.aclose()
    logger.info("All HTTP clients closed.")

app.router.lifespan_context = lifespan

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=config.WEBHOOK_LISTEN_ADDR,
        port=config.WEBHOOK_LISTEN_PORT,
        log_level="info"
    )
