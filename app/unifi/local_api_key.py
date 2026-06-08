import logging
import httpx
from typing import Dict, Any
from .base import UniFiProvider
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
        health_url = f"{self.base_url}/proxy/network/api/s/{config.UNIFI_SITE}/stat/health"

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

            items = data.get('data', [])
            for item in items:
                if item.get('subsystem') == 'wan':
                    status = item.get('status', 'unknown')
                    # 'ok' or 'good' generally means the primary link is up
                    parsed['wan1']['up'] = (status == 'ok' or status == 'good')
                    parsed['wan1']['ip'] = item.get('wan_ip', 'unknown')

                    # Parse uptime_stats for granular WAN / WAN2 data
                    uptime_stats = item.get('uptime_stats', {})
                    
                    if 'WAN' in uptime_stats:
                        parsed['wan1']['up'] = uptime_stats['WAN'].get('availability', 0) > 0
                    
                    if 'WAN2' in uptime_stats:
                        parsed['wan2']['up'] = uptime_stats['WAN2'].get('availability', 0) > 0
                        # Try to find WAN2 IP if it exists somewhere else in the payload
                        if 'wan2_ip' in item:
                            parsed['wan2']['ip'] = item['wan2_ip']

            return parsed

        except Exception as e:
            logger.error(f"Local API Key WAN query failed: {e}")
            raise
