import logging
from uptime_kuma_api import UptimeKumaApi, MonitorType
from config import config

logger = logging.getLogger(__name__)

def setup_kuma_monitors():
    """
    Synchronously connects to Uptime Kuma, creates a group, creates the push monitors
    if they don't exist, and injects their Push URLs into the configuration.
    """
    if not config.KUMA_BASE_URL or not config.KUMA_USERNAME or not config.KUMA_PASSWORD:
        logger.info("Uptime Kuma auto-provisioning credentials not provided. Skipping auto-provisioning.")
        return

    logger.info(f"Connecting to Uptime Kuma at {config.KUMA_BASE_URL} for auto-provisioning...")
    
    try:
        api = UptimeKumaApi(config.KUMA_BASE_URL)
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
                logger.info(f"Manual override detected for {name} ({config_var}). Skipping auto-provisioning for this monitor.")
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
                
    except Exception as e:
        logger.error(f"Failed during Uptime Kuma auto-provisioning: {e}")
    finally:
        try:
            if 'api' in locals():
                api.disconnect()
        except Exception:
            pass
