import logging
from fastapi import FastAPI, Request, HTTPException, Header, status
from typing import Optional
from config import config
import state

logger = logging.getLogger(__name__)

app = FastAPI(title="UniFi WAN Monitor Helper")

@app.post("/webhook/unifi")
async def unifi_webhook(
    request: Request,
    x_webhook_secret: Optional[str] = Header(None)
):
    """
    Receive webhook events from UniFi.
    Sets an in-memory event flag so the worker loop triggers an immediate poll.
    """
    if config.WEBHOOK_SHARED_SECRET:
        if x_webhook_secret != config.WEBHOOK_SHARED_SECRET:
            logger.warning("Webhook received with invalid or missing secret.")
            raise HTTPException(status_code=401, detail="Unauthorized")

    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            payload = {}
    except Exception:
        payload = {}

    # Signal the worker loop to trigger an immediate poll
    state.webhook_pending.set()
    logger.info("Webhook event received — immediate poll triggered.")
    return {"status": "ok", "message": "Event received"}


@app.get("/health")
async def health_check():
    """
    Internet health for outside uptime monitors.
    Returns 200 OK if internet is up, 503 Service Unavailable otherwise.
    Container health checks should use /status, so an outage does not restart the app.
    """
    last_status = state.last_normalized_status

    if not last_status:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No status data available yet"
        )

    net_status = last_status.get("internet_status", "unknown")

    if net_status == "up":
        return {"status": "up", "detail": last_status}
    else:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": net_status, "info": last_status}
        )


@app.get("/status")
async def status_check():
    """
    Returns the full normalized WAN status dictionary regardless of health state.
    Always returns 200. Useful for container health checks, dashboards, scripts, and debugging.
    Returns null for each field if no poll has completed yet.
    """
    return {
        "polled": state.last_normalized_status is not None,
        "status": state.last_normalized_status
    }


@app.get("/")
async def root():
    return {"app": "UniFi WAN Monitor Helper"}
