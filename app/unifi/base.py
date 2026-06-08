from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
import httpx
from config import config

class UniFiProvider(ABC):
    @abstractmethod
    async def get_wan_status(self) -> Dict[str, Any]:
        """
        Fetch the current WAN status from the provider.
        Returns a raw dictionary that will be normalized later.
        Should raise exceptions on network/HTTP errors to allow fallback.
        """
        pass
        
    def get_client(self) -> httpx.AsyncClient:
        if getattr(self, '_client', None) is None:
            self._client = httpx.AsyncClient(
                verify=config.UNIFI_VERIFY_SSL,
                timeout=config.UNIFI_QUERY_TIMEOUT_SECONDS
            )
        return self._client
