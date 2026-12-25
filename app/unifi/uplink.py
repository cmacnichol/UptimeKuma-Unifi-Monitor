"""
uplink.py — Which WAN is up, and which one carries the traffic.

Shared by the two local providers, which read the same UniFi endpoints.
"""
import logging
from typing import Any, Awaitable, Callable, Dict

logger = logging.getLogger(__name__)

def link_is_up(stats: Dict[str, Any]) -> bool:
    """
    Read the current state of one WAN from its uptime_stats entry.

    UniFi sends `uptime` (seconds) while a WAN is up and `downtime` instead while it is down.
    `availability` is an average over `time_period`, usually 24 hours, so on its own it does not
    say whether the link is up now. It is only used when neither of the other two is present.
    """
    if stats.get('downtime'):
        return False
    if stats.get('uptime'):
        return True
    return (stats.get('availability') or 0) > 0

async def set_active_wan(
    parsed: Dict[str, Any],
    uptime_stats: Dict[str, Any],
    get_devices: Callable[[], Awaitable[Dict[str, Any]]]
) -> None:
    """
    Set parsed['active'] to the WAN that carries the traffic, and fill in the WAN2 address.

    stat/health does not name the active WAN. The gateway's entry in stat/device does:
    wan1.is_uplink and wan2.is_uplink. That is only worth a request while WAN2 is up; otherwise
    the traffic cannot be on WAN2 and 'active' keeps its default, wan1.
    """
    if not parsed['wan2']['up']:
        return

    gateway: Dict[str, Any] = {}
    try:
        devices = (await get_devices()).get('data') or []
        gateway = next((d for d in devices if d.get('wan1') or d.get('wan2')), {})
    except Exception as e:
        logger.warning(f"Could not read the active WAN from stat/device, using link states instead: {e!r}")

    ports = {name: gateway.get(name) or {} for name in ('wan1', 'wan2')}
    if parsed['wan2']['ip'] == 'unknown':
        parsed['wan2']['ip'] = ports['wan2'].get('ip') or 'unknown'

    uplinks = [name for name, port in ports.items() if port.get('is_uplink')]
    if len(uplinks) == 1 and parsed[uplinks[0]]['up']:
        parsed['active'] = uplinks[0]
    elif 'WAN2' in uptime_stats and not parsed['wan1']['up']:
        # No usable answer, but only WAN2 is up. This needs a measured WAN2 state: assuming
        # a failover without one would hide a full outage.
        parsed['active'] = 'wan2'
