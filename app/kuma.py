import httpx
import logging
import urllib.parse
import asyncio
from config import config

logger = logging.getLogger(__name__)

# Shared HTTP client for all Kuma pushes — created once, reused for the lifetime of the app.
_kuma_client: httpx.AsyncClient | None = None

def get_kuma_client() -> httpx.AsyncClient:
    global _kuma_client
    if _kuma_client is None or _kuma_client.is_closed:
        _kuma_client = httpx.AsyncClient(verify=False, timeout=5.0)
    return _kuma_client

async def close_kuma_client():
    """Called during graceful shutdown to release the shared client."""
    global _kuma_client
    if _kuma_client and not _kuma_client.is_closed:
        await _kuma_client.aclose()
        logger.debug("Kuma HTTP client closed.")

async def push_to_kuma(url: str, status: str, msg: str = "", ping: str = ""):
    """
    Push status to Uptime Kuma push URL.
    status should be 'up' or 'down'.
    If url is empty or None, the push is silently skipped.
    """
    if not url:
        return

    try:
        parsed = urllib.parse.urlparse(url)
        params = dict(urllib.parse.parse_qsl(parsed.query))

        params['status'] = status
        if msg:
            params['msg'] = msg
        if ping:
            params['ping'] = ping

        query_string = urllib.parse.urlencode(params)
        final_url = urllib.parse.urlunparse((
            parsed.scheme, parsed.netloc, parsed.path,
            parsed.params, query_string, parsed.fragment
        ))

        r = await get_kuma_client().get(final_url)
        r.raise_for_status()
        logger.info(f"Kuma push OK [{status}]: {final_url}")
    except Exception as e:
        logger.error(f"Failed to push to Uptime Kuma ({url}): {e}")

async def report_normalized_status(status_dict: dict):
    """
    Map the normalized status dictionary to Uptime Kuma pushes.
    Uses asyncio.gather to perform all updates concurrently.
    Skips any monitor whose URL is not configured.
    """
    strict_unknown = config.STRICT_UNKNOWN_FAILURE
    tasks = []

    # Internet Health
    net_status = status_dict.get('internet_status', 'unknown')
    msg = status_dict.get('message', '')
    if net_status in ('up', 'degraded'):
        tasks.append(push_to_kuma(config.KUMA_INTERNET_PUSH_URL, 'up', msg))
    elif net_status == 'down':
        tasks.append(push_to_kuma(config.KUMA_INTERNET_PUSH_URL, 'down', msg))
    else:  # unknown
        k_status = 'down' if strict_unknown else 'up'
        tasks.append(push_to_kuma(config.KUMA_INTERNET_PUSH_URL, k_status, msg))

    # WAN1
    wan1 = status_dict.get('wan1_status', 'unknown')
    if wan1 in ('up', 'standby'):
        tasks.append(push_to_kuma(config.KUMA_WAN1_PUSH_URL, 'up', f"WAN1 is {wan1}"))
    elif wan1 == 'down':
        tasks.append(push_to_kuma(config.KUMA_WAN1_PUSH_URL, 'down', "WAN1 is down"))
    else:
        k_status = 'down' if strict_unknown else 'up'
        tasks.append(push_to_kuma(config.KUMA_WAN1_PUSH_URL, k_status, "WAN1 status unknown"))

    # WAN2
    wan2 = status_dict.get('wan2_status', 'unknown')
    if wan2 in ('up', 'standby'):
        tasks.append(push_to_kuma(config.KUMA_WAN2_PUSH_URL, 'up', f"WAN2 is {wan2}"))
    elif wan2 == 'down':
        tasks.append(push_to_kuma(config.KUMA_WAN2_PUSH_URL, 'down', "WAN2 is down"))
    else:
        k_status = 'down' if strict_unknown else 'up'
        tasks.append(push_to_kuma(config.KUMA_WAN2_PUSH_URL, k_status, "WAN2 status unknown"))

    # Failover Active
    failover = status_dict.get('failover_active', False)
    if failover:
        k_status = 'down' if config.FAILOVER_ALERTS_AS_DOWN else 'up'
        tasks.append(push_to_kuma(config.KUMA_FAILOVER_PUSH_URL, k_status, "Failover is active"))
    else:
        tasks.append(push_to_kuma(config.KUMA_FAILOVER_PUSH_URL, 'up', "Failover not active"))

    # API Provider Health — reports which provider is currently serving data
    provider = status_dict.get('provider', 'none')
    if provider != 'none':
        tasks.append(push_to_kuma(config.KUMA_API_HEALTH_PUSH_URL, 'up', f"Provider: {provider}"))
    else:
        tasks.append(push_to_kuma(config.KUMA_API_HEALTH_PUSH_URL, 'down', "All UniFi providers failed"))

    if tasks:
        await asyncio.gather(*tasks)

async def report_active_owner(status: str, msg: str):
    """Report which node currently holds the HA lease."""
    await push_to_kuma(config.KUMA_ACTIVE_OWNER_PUSH_URL, status, msg)

async def report_node_heartbeat():
    """Per-node heartbeat push — every replica sends this regardless of HA ownership."""
    await push_to_kuma(config.KUMA_NODE_HEARTBEAT_PUSH_URL, 'up', f"Heartbeat from {config.NODE_NAME}")
