import asyncio
import logging
import time
from typing import Dict, Any

from config import config
import state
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
            return normalize_unifi_status(raw_status, provider_name)
        except Exception as e:
            logger.warning(f"Provider {provider_name} failed: {e}")

    # All providers failed
    logger.error("All UniFi providers failed — returning unknown status")
    return normalize_unifi_status({}, "none")

async def start_worker():
    logger.info("Worker loop started")

    last_push_time = 0.0
    last_poll_time = 0.0
    last_heartbeat_time = 0.0
    incident_mode = False
    recovery_count = 0

    async def send_due_reports():
        """Send the heartbeat and the routine push that keep the Kuma monitors alive, if due."""
        nonlocal last_push_time, last_heartbeat_time

        # Per-node heartbeat — throttled by NODE_HEARTBEAT_INTERVAL_SECONDS
        now = time.time()
        if (now - last_heartbeat_time) >= config.NODE_HEARTBEAT_INTERVAL_SECONDS:
            last_heartbeat_time = now
            await kuma.report_node_heartbeat()

        now = time.time()
        force_push_due = (now - last_push_time) >= config.FORCE_PUSH_INTERVAL_SECONDS
        if force_push_due and state.last_normalized_status:
            last_push_time = now
            await kuma.report_normalized_status(state.last_normalized_status, routine=True)

    async def poll_unifi() -> Dict[str, Any]:
        """
        Query UniFi and keep reporting meanwhile. A gateway that does not answer takes up to
        UNIFI_QUERY_TIMEOUT_SECONDS per provider, and Kuma expects a report every 60 seconds.
        """
        poll = asyncio.create_task(query_unifi_status())
        try:
            while not (await asyncio.wait({poll}, timeout=1))[0]:
                await send_due_reports()
            return poll.result()
        finally:
            poll.cancel()

    while True:
        try:
            now = time.time()

            # 1. Determine if we should poll UniFi
            webhook_triggered = state.webhook_pending.is_set()
            if webhook_triggered:
                state.webhook_pending.clear()

            poll_interval = config.INCIDENT_POLL_SECONDS if incident_mode else config.NORMAL_POLL_SECONDS
            poll_due = (now - last_poll_time) >= poll_interval

            if webhook_triggered or poll_due:
                logger.info(f"Polling UniFi (webhook={webhook_triggered}, incident={incident_mode})")
                normalized_status = await poll_unifi()
                last_poll_time = now
                previous_status = state.last_normalized_status

                # Save to in-memory state
                state.last_normalized_status = normalized_status

                # If state changed, immediately push to Kuma
                changed = state_changed(previous_status, normalized_status)
                if changed:
                    logger.info(f"Parsed UniFi Status: {normalized_status}")
                    logger.info("State changed! Pushing immediate update to Kuma.")
                    await kuma.report_normalized_status(normalized_status, routine=False)
                    last_push_time = time.time()

            # 2. Heartbeat and routine push (Keep monitors alive)
            await send_due_reports()

            # 3. Incident Mode Logic (skip until first poll has completed)
            current_status = state.last_normalized_status
            if current_status is not None:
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

            # Smart sleep: block until the next scheduled event or a webhook arrives,
            # whichever comes first. This avoids a tight 1Hz busy loop.
            now = time.time()
            poll_interval = config.INCIDENT_POLL_SECONDS if incident_mode else config.NORMAL_POLL_SECONDS
            sleep_until = min(
                last_heartbeat_time + config.NODE_HEARTBEAT_INTERVAL_SECONDS,
                last_poll_time + poll_interval,
                last_push_time + config.FORCE_PUSH_INTERVAL_SECONDS,
            )
            sleep_for = max(0.5, sleep_until - now)

            try:
                await asyncio.wait_for(state.webhook_pending.wait(), timeout=sleep_for)
            except asyncio.TimeoutError:
                pass  # Normal scheduled wake-up — continue the loop

        except asyncio.CancelledError:
            logger.info("Worker task cancelled, shutting down")
            break
        except Exception as e:
            logger.error(f"Worker loop error: {e}", exc_info=True)
            await asyncio.sleep(5)
