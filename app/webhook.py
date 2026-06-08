import logging
from fastapi import FastAPI, Request, HTTPException, Header, status
from typing import Optional
from config import config
import db

logger = logging.getLogger(__name__)

app = FastAPI(title="UniFi WAN Monitor Helper")

@app.post("/webhook/unifi")
async def unifi_webhook(
    request: Request,
    x_webhook_secret: Optional[str] = Header(None)
):
    """
    Receive webhook events from UniFi.
    """
    if config.WEBHOOK_SHARED_SECRET:
        if x_webhook_secret != config.WEBHOOK_SHARED_SECRET:
            logger.warning("Webhook received with invalid or missing secret.")
            raise HTTPException(status_code=401, detail="Unauthorized")
            
    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            logger.warning(f"Webhook payload was not a JSON object (received {type(payload)}). Defaulting to empty.")
            payload = {}
    except Exception:
        payload = {}
        
    # Store event in DB. The worker loop will pick this up.
    await db.insert_event("unifi_webhook", "webhook_trigger", payload)
    logger.info("Webhook event received and stored.")
    return {"status": "ok", "message": "Event received"}


@app.get("/health")
async def health_check():
    """
    Standard HTTP status endpoint.
    Response code depends on the status of the UniFi connection.
    200 OK if Internet is up.
    503 Service Unavailable if down or degraded or unknown.
    """
    last_status = await db.read_status("last_normalized_status")
    
    if not last_status:
        # No data yet
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, 
            detail="No status data available yet"
        )
        
    net_status = last_status.get("internet_status", "unknown")
    
    if net_status == "up":
        return {"status": "up", "detail": last_status}
    else:
        # net_status is down, degraded, or unknown
        # The user requested standard response codes depending on unifi connection status.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": net_status, "info": last_status}
        )

@app.get("/")
async def root():
    return {"app": "UniFi WAN Monitor Helper", "role": config.APP_ROLE_MODE}
