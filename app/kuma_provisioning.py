import asyncio
import logging
import threading
from uptime_kuma_api import UptimeKumaApi, MonitorType
from config import config

logger = logging.getLogger(__name__)

# Logging in to a Kuma with many monitors can take most of the library's default 10 seconds.
KUMA_TIMEOUT_SECONDS = 30
RETRY_SECONDS = 5
MAX_RETRY_SECONDS = 300

class KumaApi(UptimeKumaApi):
    """Client that knows when Uptime Kuma is ready for a login."""

    def __init__(self, *args, **kwargs):
        self.ready = threading.Event()
        super().__init__(*args, **kwargs)

    def _event_info(self, data) -> None:
        self.ready.set()
        super()._event_info(data)

def setup_kuma_monitors() -> bool:
    """
    Synchronously connects to Uptime Kuma, creates a group, creates the push monitors
    if they don't exist, and injects their Push URLs into the configuration.
    Returns False if it failed and should be tried again.
    """
    if not config.KUMA_BASE_URL or not config.KUMA_USERNAME or not config.KUMA_PASSWORD:
        logger.info("Uptime Kuma auto-provisioning credentials not provided. Skipping auto-provisioning.")
        return True

    logger.info(f"Connecting to Uptime Kuma at {config.KUMA_BASE_URL} for auto-provisioning...")
    
    complete = True
    try:
        api = KumaApi(config.KUMA_BASE_URL, timeout=KUMA_TIMEOUT_SECONDS)
        # Kuma 2.x drops a login that arrives before it has sent its first "info" event.
        api.ready.wait(KUMA_TIMEOUT_SECONDS)
        api.login(config.KUMA_USERNAME, config.KUMA_PASSWORD)
        logger.info("Successfully logged into Uptime Kuma.")
        
        monitors = api.get_monitors()
        
        # 1. Find or create group
        group_id = None
        for m in monitors:
            if m['type'] == MonitorType.GROUP and m['name'] == config.KUMA_GROUP_NAME:
                group_id = m['id']
                break
                
        if group_id is None:
            logger.info(f"Creating Uptime Kuma group: '{config.KUMA_GROUP_NAME}'")
            result = api.add_monitor(
                type=MonitorType.GROUP,
                name=config.KUMA_GROUP_NAME
            )
            group_id = result['monitorID']
            
        # 2. Define our desired monitors
        desired_monitors = {
            "Internet Health": "KUMA_INTERNET_PUSH_URL",
            "WAN1 Status": "KUMA_WAN1_PUSH_URL",
            "WAN2 Status": "KUMA_WAN2_PUSH_URL",
            "Failover Active": "KUMA_FAILOVER_PUSH_URL",
            "Node Heartbeat": "KUMA_NODE_HEARTBEAT_PUSH_URL",
            "API Health": "KUMA_API_HEALTH_PUSH_URL"
        }
        
        # Only re-fetch monitor list if we just created the group
        # (so it appears in the list for parent matching below)
        if group_id not in [m['id'] for m in monitors]:
            monitors = api.get_monitors()
        
        for name, config_var in desired_monitors.items():
            # Check if user manually configured it
            manual_val = getattr(config, config_var)
            if manual_val:
                logger.info(f"{name} already has a push URL ({config_var}). Skipping auto-provisioning for this monitor.")
                continue

            # Find existing
            existing = next((m for m in monitors if m['name'] == name and m['parent'] == group_id), None)
            
            push_token = None
            if existing:
                push_token = existing.get('pushToken')
                logger.info(f"Found existing monitor for '{name}'")
            else:
                logger.info(f"Creating new push monitor for '{name}'")
                result = api.add_monitor(
                    type=MonitorType.PUSH,
                    name=name,
                    parent=group_id
                )
                # After creation, we need to fetch the monitor details to get the pushToken
                new_monitors = api.get_monitors()
                new_monitor = next((m for m in new_monitors if m['id'] == result['monitorID']), None)
                if new_monitor:
                    push_token = new_monitor.get('pushToken')
            
            if push_token:
                # Construct URL
                base = config.KUMA_BASE_URL.rstrip('/')
                push_url = f"{base}/api/push/{push_token}?status=up&msg=OK&ping="
                setattr(config, config_var, push_url)
                logger.info(f"Auto-provisioned URL for {name} ({config_var})")
            else:
                logger.error(f"Failed to retrieve push token for '{name}'")
                complete = False

        return complete
    except Exception as e:
        logger.error(f"Failed during Uptime Kuma auto-provisioning: {type(e).__name__}: {e}")
        return False
    finally:
        try:
            if 'api' in locals():
                api.disconnect()
        except Exception:
            pass

async def provision_kuma():
    """Repeats the setup until it succeeds, so a Kuma that starts later is still found."""
    delay = RETRY_SECONDS
    while not await asyncio.to_thread(setup_kuma_monitors):
        logger.warning(f"No reports reach Uptime Kuma yet. Trying again in {delay} seconds.")
        await asyncio.sleep(delay)
        delay = min(delay * 2, MAX_RETRY_SECONDS)
    config.validate()
