import asyncio
import logging
import time
from typing import Dict, Any

from config import config
import db
import kuma
from unifi.normalize import normalize_unifi_status
from unifi.local_internal import LocalInternalProvider
from unifi.local_api_key import LocalApiKeyProvider
from unifi.site_manager import SiteManagerProvider

logger = logging.getLogger(__name__)

PROVIDERS = {
    "local_internal": LocalInternalProvider(),
    "local_api_key": LocalApiKeyProvider(),
    "site_manager": SiteManagerProvider()
}

def state_changed(old_state: Dict[str, Any], new_state: Dict[str, Any]) -> bool:
    if not old_state:
        return True

    keys_to_check = [
        "internet_status", "wan1_status", "wan2_status",
        "active_wan", "failover_active", "provider"
    ]
    for k in keys_to_check:
        if old_state.get(k) != new_state.get(k):
            return True

    return False

async def query_unifi_status() -> Dict[str, Any]:
    fallback_order = [p.strip() for p in config.UNIFI_API_FALLBACK_ORDER.split(',') if p.strip()]

    # Place the primary provider first, then the rest in order
    primary = config.UNIFI_API_MODE
    if primary in fallback_order:
        fallback_order.remove(primary)
    order = [primary] + fallback_order

    for provider_name in order:
        if provider_name not in PROVIDERS:
            logger.warning(f"Unknown provider: {provider_name}")
            continue

        provider = PROVIDERS[provider_name]
        try:
            raw_status = await provider.get_wan_status()
            logger.debug(f"Provider {provider_name} returned data")
            await db.update_api_health(provider_name, "up")
            return normalize_unifi_status(raw_status, provider_name)
        except Exception as e:
            logger.warning(f"Provider {provider_name} failed: {e}")
            await db.update_api_health(provider_name, "down", str(e))

    # All providers failed
    return normalize_unifi_status({}, "none")

async def start_worker():
    await db.init_db()
    logger.info("Worker loop started")

    last_push_time = 0.0
    last_poll_time = 0.0
    last_heartbeat_time = 0.0
    last_owner_push_time = 0.0
    incident_mode = False
    recovery_count = 0

    while True:
        try:
            now = time.time()

            # 1. Per-node heartbeat — throttled by NODE_HEARTBEAT_INTERVAL_SECONDS
            if (now - last_heartbeat_time) >= config.NODE_HEARTBEAT_INTERVAL_SECONDS:
                await kuma.report_node_heartbeat()
                last_heartbeat_time = now

            # 2. HA Ownership
            is_active = await db.acquire_or_renew_lease()
            if not is_active:
                logger.debug("Node is standby, waiting...")
                await asyncio.sleep(config.LEASE_RENEW_SECONDS)
                continue

            # We are the active owner
            if (now - last_owner_push_time) >= config.ACTIVE_OWNER_PUSH_INTERVAL_SECONDS:
                await kuma.report_active_owner("up", f"Active on {config.NODE_NAME}")
                last_owner_push_time = now

            # 3. Determine if we should poll UniFi
            now = time.time()  # refresh after potential lease wait
            webhook_triggered = await db.get_unprocessed_webhooks()
            poll_interval = config.INCIDENT_POLL_SECONDS if incident_mode else config.NORMAL_POLL_SECONDS
            poll_due = (now - last_poll_time) >= poll_interval

            if webhook_triggered or poll_due:
                logger.info(f"Polling UniFi (webhook={webhook_triggered}, incident={incident_mode})")
                normalized_status = await query_unifi_status()
                last_poll_time = now
                previous_status = await db.read_status("last_normalized_status")
                
                # Save State
                await db.write_status("last_normalized_status", normalized_status)

                # If state changed, immediately push to Kuma
                changed = state_changed(previous_status, normalized_status)
                if changed:
                    logger.info(f"Parsed UniFi Status: {normalized_status}")
                    logger.info("State changed! Pushing immediate update to Kuma.")
                    await kuma.report_normalized_status(normalized_status)
                    last_push_time = now

            # 4. Routine Kuma Push (Keep monitors alive)
            now = time.time()
            force_push_due = (now - last_push_time) >= config.FORCE_PUSH_INTERVAL_SECONDS
            if force_push_due:
                cached_status = await db.read_status("last_normalized_status")
                if cached_status:
                    # Push the cached state to satisfy Kuma's 60s heartbeat window
                    await kuma.report_normalized_status(cached_status)
                    last_push_time = now

            # 5. Incident Mode Logic
            # Read from DB so we always have the latest known state even if we didn't poll this loop
            current_status = await db.read_status("last_normalized_status") or {}
            net_status = current_status.get("internet_status", "unknown")
            failover = current_status.get("failover_active", False)
            provider = current_status.get("provider", "none")

            is_healthy = net_status == "up" and not failover and provider != "none"

            if not is_healthy:
                if not incident_mode:
                    logger.warning(f"Entering INCIDENT MODE — internet_status={net_status}, failover={failover}, provider={provider}")
                incident_mode = True
                recovery_count = 0
            else:
                if incident_mode:
                    recovery_count += 1
                    logger.info(f"Recovery check {recovery_count}/{config.RECOVERY_CONFIRMATION_COUNT}")
                    if recovery_count >= config.RECOVERY_CONFIRMATION_COUNT:
                        logger.info("Exiting INCIDENT MODE after stable recovery")
                        incident_mode = False
                        recovery_count = 0

            # Short sleep to prevent tight loops
            await asyncio.sleep(1)

        except asyncio.CancelledError:
            logger.info("Worker task cancelled, shutting down")
            await db.release_lease()
            break
        except Exception as e:
            logger.error(f"Worker loop error: {e}", exc_info=True)
            await asyncio.sleep(5)
