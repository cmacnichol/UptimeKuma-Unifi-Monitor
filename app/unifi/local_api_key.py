import logging
import httpx
from typing import Dict, Any
from .base import UniFiProvider
from .uplink import link_is_up, set_active_wan
from config import config

logger = logging.getLogger(__name__)

class LocalApiKeyProvider(UniFiProvider):
    def __init__(self):
        self.base_url = config.UNIFI_BASE_URL.rstrip('/')
        
    async def get_wan_status(self) -> Dict[str, Any]:
        client = self.get_client()
        headers = {
            "X-API-KEY": config.UNIFI_API_KEY,
            "Accept": "application/json"
        }

        # We discovered that the official X-API-KEY works seamlessly on the internal stat/health endpoint,
        # which provides far better granular WAN data than the v1/devices integration endpoint.
        stat_url = f"{self.base_url}/proxy/network/api/s/{config.UNIFI_SITE}/stat"
        health_url = f"{stat_url}/health"

        async def get_devices() -> Dict[str, Any]:
            r = await client.get(f"{stat_url}/device", headers=headers)
            r.raise_for_status()
            return r.json()

        try:
            r = await client.get(health_url, headers=headers)
            r.raise_for_status()
            data = r.json()

            parsed = {
                'wan1': {'up': False, 'ip': 'unknown'},
                'wan2': {'up': False, 'ip': 'unknown'},
                'primary': 'wan1',
                'active': 'wan1'
            }

            uptime_stats = {}
            items = data.get('data', [])
            for item in items:
                if item.get('subsystem') == 'wan':
                    status = item.get('status', 'unknown')
                    # 'ok' or 'good' generally means the primary link is up
                    parsed['wan1']['up'] = (status == 'ok' or status == 'good')
                    parsed['wan1']['ip'] = item.get('wan_ip', 'unknown')

                    # Parse uptime_stats for granular WAN / WAN2 data
                    uptime_stats = item.get('uptime_stats') or {}
                    
                    if 'WAN' in uptime_stats:
                        parsed['wan1']['up'] = link_is_up(uptime_stats['WAN'])
                    
                    if 'WAN2' in uptime_stats:
                        parsed['wan2']['up'] = link_is_up(uptime_stats['WAN2'])
                        # Try to find WAN2 IP if it exists somewhere else in the payload
                        if 'wan2_ip' in item:
                            parsed['wan2']['ip'] = item['wan2_ip']

            await set_active_wan(parsed, uptime_stats, get_devices)
            return parsed

        except Exception as e:
            logger.error(f"Local API Key WAN query failed: {e}")
            raise
