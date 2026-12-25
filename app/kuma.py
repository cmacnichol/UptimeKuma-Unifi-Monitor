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
        _kuma_client = httpx.AsyncClient(verify=config.KUMA_VERIFY_SSL, timeout=5.0)
    return _kuma_client

async def close_kuma_client():
    """Called during graceful shutdown to release the shared client."""
    global _kuma_client
    if _kuma_client and not _kuma_client.is_closed:
        await _kuma_client.aclose()
        logger.debug("Kuma HTTP client closed.")

def describe_error(e: Exception) -> str:
    """Describe a failed push without its URL, which contains the monitor's secret token."""
    if isinstance(e, httpx.HTTPStatusError):
        return f"HTTP {e.response.status_code}"
    if isinstance(e, httpx.TransportError):
        return f"{type(e).__name__}: {e}".rstrip(": ")  # Timeouts have no text
    return type(e).__name__

async def push_to_kuma(name: str, url: str, status: str, msg: str = "", ping: str = "", routine: bool = False):
    """
    Push status to Uptime Kuma push URL.
    name identifies the monitor in the log. The URL must not be logged.
    status should be 'up' or 'down'.
    If url is empty or None, the push is silently skipped.
    Set routine=True for periodic heartbeat pushes to log at DEBUG instead of INFO.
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
        log = logger.debug if routine else logger.info
        log(f"Kuma push OK [{status}]: {name}")
    except Exception as e:
        logger.error(f"Failed to push '{name}' to Uptime Kuma: {describe_error(e)}")

async def report_normalized_status(status_dict: dict, routine: bool = False):
    """
    Map the normalized status dictionary to Uptime Kuma pushes.
    Uses asyncio.gather to perform all updates concurrently.
    Skips any monitor whose URL is not configured.
    Set routine=True for periodic force-pushes to suppress INFO log noise.
    """
    strict_unknown = config.STRICT_UNKNOWN_FAILURE
    tasks = []

    # Internet Health
    net_status = status_dict.get('internet_status', 'unknown')
    msg = status_dict.get('message', '')
    if net_status in ('up', 'degraded'):
        # 'degraded' (failover active) still pushes 'up' here; the Failover monitor
        # below provides the granular alert. This keeps Internet Health green when
        # connectivity exists, just via a secondary WAN.
        tasks.append(push_to_kuma("Internet Health", config.KUMA_INTERNET_PUSH_URL, 'up', msg, routine=routine))
    elif net_status == 'down':
        tasks.append(push_to_kuma("Internet Health", config.KUMA_INTERNET_PUSH_URL, 'down', msg, routine=routine))
    else:  # unknown
        k_status = 'down' if strict_unknown else 'up'
        tasks.append(push_to_kuma("Internet Health", config.KUMA_INTERNET_PUSH_URL, k_status, msg, routine=routine))

    # WAN1
    wan1 = status_dict.get('wan1_status', 'unknown')
    if wan1 in ('up', 'standby'):
        tasks.append(push_to_kuma("WAN1 Status", config.KUMA_WAN1_PUSH_URL, 'up', f"WAN1 is {wan1}", routine=routine))
    elif wan1 == 'down':
        tasks.append(push_to_kuma("WAN1 Status", config.KUMA_WAN1_PUSH_URL, 'down', "WAN1 is down", routine=routine))
    else:
        k_status = 'down' if strict_unknown else 'up'
        tasks.append(push_to_kuma("WAN1 Status", config.KUMA_WAN1_PUSH_URL, k_status, "WAN1 status unknown", routine=routine))

    # WAN2
    wan2 = status_dict.get('wan2_status', 'unknown')
    if wan2 in ('up', 'standby'):
        tasks.append(push_to_kuma("WAN2 Status", config.KUMA_WAN2_PUSH_URL, 'up', f"WAN2 is {wan2}", routine=routine))
    elif wan2 == 'down':
        tasks.append(push_to_kuma("WAN2 Status", config.KUMA_WAN2_PUSH_URL, 'down', "WAN2 is down", routine=routine))
    else:
        k_status = 'down' if strict_unknown else 'up'
        tasks.append(push_to_kuma("WAN2 Status", config.KUMA_WAN2_PUSH_URL, k_status, "WAN2 status unknown", routine=routine))

    # Failover Active
    failover = status_dict.get('failover_active', False)
    if failover:
        k_status = 'down' if config.FAILOVER_ALERTS_AS_DOWN else 'up'
        tasks.append(push_to_kuma("Failover Active", config.KUMA_FAILOVER_PUSH_URL, k_status, "Failover is active", routine=routine))
    else:
        tasks.append(push_to_kuma("Failover Active", config.KUMA_FAILOVER_PUSH_URL, 'up', "Failover not active", routine=routine))

    # API Provider Health — reports which provider is currently serving data
    provider = status_dict.get('provider', 'none')
    if provider != 'none':
        tasks.append(push_to_kuma("API Health", config.KUMA_API_HEALTH_PUSH_URL, 'up', f"Provider: {provider}", routine=routine))
    else:
        tasks.append(push_to_kuma("API Health", config.KUMA_API_HEALTH_PUSH_URL, 'down', "All UniFi providers failed", routine=routine))

    if tasks:
        await asyncio.gather(*tasks)

async def report_node_heartbeat():
    """Push a node heartbeat to Uptime Kuma."""
    await push_to_kuma("Node Heartbeat", config.KUMA_NODE_HEARTBEAT_PUSH_URL, 'up', f"Heartbeat from {config.NODE_NAME}", routine=True)
