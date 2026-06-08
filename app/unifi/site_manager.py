import logging
import httpx
from typing import Dict, Any
from .base import UniFiProvider
from config import config

logger = logging.getLogger(__name__)

class SiteManagerProvider(UniFiProvider):
    def __init__(self):
        self.base_url = config.UNIFI_SITE_MANAGER_BASE_URL.rstrip('/')
        
    async def get_wan_status(self) -> Dict[str, Any]:
        client = self.get_client()
        headers = {
            "X-Api-Key": config.UNIFI_SITE_MANAGER_API_KEY,
            "Accept": "application/json"
        }

        path = config.UNIFI_SM_WAN_STATUS_PATH.replace('{site_id}', config.UNIFI_SITE_MANAGER_SITE_ID)
        url = f"{self.base_url}{path}"

        try:
            r = await client.get(url, headers=headers)
            r.raise_for_status()
            data = r.json()

            parsed = {
                'wan1': {'up': False, 'ip': 'unknown'},
                'wan2': {'up': False, 'ip': 'unknown'},
                'primary': 'wan1',
                'active': 'wan1'
            }

            # Adapt based on Site Manager response layout
            # Assume a 'data' array containing metrics for each WAN port
            interfaces = data.get('data', [])
            for iface in interfaces:
                port_idx = iface.get('port_idx', 1)
                target = 'wan1' if port_idx == 1 else 'wan2'

                parsed[target]['up'] = (iface.get('status') == 'active' or iface.get('status') == 'connected')
                parsed[target]['ip'] = iface.get('ip', 'unknown')

                if iface.get('is_active_route', False):
                    parsed['active'] = target

            return parsed

        except Exception as e:
            logger.error(f"Site Manager WAN query failed: {e}")
            raise
