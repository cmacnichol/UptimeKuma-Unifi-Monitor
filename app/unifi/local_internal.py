import logging
import httpx
from typing import Dict, Any
from .base import UniFiProvider
from .uplink import link_is_up, set_active_wan
from config import config

logger = logging.getLogger(__name__)

class LocalInternalProvider(UniFiProvider):
    def __init__(self):
        self.session_cookie = None
        self.csrf_token = None
        self.base_url = config.UNIFI_BASE_URL.rstrip('/')
        
    async def authenticate(self, client: httpx.AsyncClient) -> bool:
        login_url = f"{self.base_url}/api/auth/login"
        payload = {
            "username": config.UNIFI_USERNAME,
            "password": config.UNIFI_PASSWORD
        }
        
        try:
            r = await client.post(login_url, json=payload)
            r.raise_for_status()
            # UniFi often returns CSRF token in header — optional, not all versions send it
            self.csrf_token = r.headers.get('x-csrf-token')
            self.session_cookie = client.cookies
            return True
        except Exception as e:
            logger.error(f"Local Internal authentication failed: {e}")
            self.session_cookie = None
            self.csrf_token = None
            return False

    async def get_wan_status(self) -> Dict[str, Any]:
        client = self.get_client()
        if not self.session_cookie:
            success = await self.authenticate(client)
            if not success:
                raise Exception("Authentication failed")
        else:
            client.cookies = self.session_cookie
            
        # Build headers — CSRF token is optional; include it only when present
        headers = {}
        if self.csrf_token:
            headers['x-csrf-token'] = self.csrf_token

        # The exact endpoint varies by version, but stat/health is the standard choice
        stat_url = f"{self.base_url}/proxy/network/api/s/{config.UNIFI_SITE}/stat"
        health_url = f"{stat_url}/health"

        async def get_devices() -> Dict[str, Any]:
            r = await client.get(f"{stat_url}/device", headers=headers)
            r.raise_for_status()
            return r.json()

        try:
            r = await client.get(health_url, headers=headers)
            if r.status_code in (401, 403):
                # Re-auth and retry once
                logger.info("Session expired, re-authenticating...")
                success = await self.authenticate(client)
                if not success:
                    self.session_cookie = None
                    raise Exception("Re-authentication failed")
                # Refresh headers after re-auth
                headers = {}
                if self.csrf_token:
                    headers['x-csrf-token'] = self.csrf_token
                r = await client.get(health_url, headers=headers)
            r.raise_for_status()
            data = r.json()

            # Parse standard UniFi health payload
            # Usually: { "data": [ { "subsystem": "wan", "status": "ok", "wan_ip": "..." } ] }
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
                    parsed['wan1']['up'] = (status == 'ok' or status == 'good')
                    parsed['wan1']['ip'] = item.get('wan_ip', 'unknown')

                    # Prefer uptime_stats for granular per-WAN availability data
                    uptime_stats = item.get('uptime_stats') or {}
                    if uptime_stats:
                        if 'WAN' in uptime_stats:
                            parsed['wan1']['up'] = link_is_up(uptime_stats['WAN'])
                        if 'WAN2' in uptime_stats:
                            parsed['wan2']['up'] = link_is_up(uptime_stats['WAN2'])
                            if 'wan2_ip' in item:
                                parsed['wan2']['ip'] = item['wan2_ip']
                    elif 'wan2_ip' in item:
                        # Fallback: older firmware without uptime_stats
                        parsed['wan2']['ip'] = item['wan2_ip']
                        parsed['wan2']['up'] = True

            await set_active_wan(parsed, uptime_stats, get_devices)
            return parsed

        except Exception as e:
            logger.error(f"Local Internal WAN query failed: {e}")
            raise
