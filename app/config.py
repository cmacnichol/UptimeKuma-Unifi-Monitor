import os
from pathlib import Path
from dotenv import load_dotenv
import logging

logger = logging.getLogger(__name__)

# Load .env file if present
load_dotenv()

def get_env_or_secret(env_name: str, default: str = "") -> str:
    """
    Load a configuration value, prioritizing *_FILE secrets, then direct env vars, then default.
    """
    file_env_name = f"{env_name}_FILE"
    file_path = os.environ.get(file_env_name)
    
    if file_path:
        path = Path(file_path)
        if path.is_file():
            try:
                return path.read_text().strip()
            except Exception as e:
                logger.error(f"Failed to read secret file {file_path} for {env_name}: {e}")
        else:
            logger.warning(f"Secret file {file_path} specified for {env_name} does not exist.")
            
    return os.environ.get(env_name, default)

def get_env_int(env_name: str, default: int) -> int:
    """
    Load an integer configuration value. Falls back to default on missing or invalid values.
    """
    raw = get_env_or_secret(env_name, str(default))
    try:
        return int(raw)
    except (ValueError, TypeError):
        logger.error(f"Config '{env_name}' has invalid integer value '{raw}'. Using default: {default}")
        return default

class Config:
    # Node Identifier
    NODE_NAME = get_env_or_secret("NODE_NAME", "unknown_node")

    # Webhook & Server
    WEBHOOK_LISTEN_ADDR = get_env_or_secret("WEBHOOK_LISTEN_ADDR", "0.0.0.0")
    WEBHOOK_LISTEN_PORT = get_env_int("WEBHOOK_LISTEN_PORT", 8080)
    WEBHOOK_SHARED_SECRET = get_env_or_secret("WEBHOOK_SHARED_SECRET")

    # UniFi Mode
    UNIFI_API_MODE = get_env_or_secret("UNIFI_API_MODE", "local_internal")
    UNIFI_API_FALLBACK_ORDER = get_env_or_secret("UNIFI_API_FALLBACK_ORDER", "local_internal,local_api_key,site_manager")

    # Shared UniFi Local
    UNIFI_BASE_URL = get_env_or_secret("UNIFI_BASE_URL", "https://192.168.1.1")
    UNIFI_SITE = get_env_or_secret("UNIFI_SITE", "default")
    UNIFI_VERIFY_SSL = get_env_or_secret("UNIFI_VERIFY_SSL", "false").lower() in ("true", "1", "yes")
    
    # UniFi Local Internal
    UNIFI_USERNAME = get_env_or_secret("UNIFI_USERNAME")
    UNIFI_PASSWORD = get_env_or_secret("UNIFI_PASSWORD")

    # UniFi Local API Key
    UNIFI_API_KEY = get_env_or_secret("UNIFI_API_KEY")


    # UniFi Site Manager
    UNIFI_SITE_MANAGER_BASE_URL = get_env_or_secret("UNIFI_SITE_MANAGER_BASE_URL", "https://api.ui.com")
    UNIFI_SITE_MANAGER_API_KEY = get_env_or_secret("UNIFI_SITE_MANAGER_API_KEY")
    UNIFI_SITE_MANAGER_HOST_ID = get_env_or_secret("UNIFI_SITE_MANAGER_HOST_ID")
    UNIFI_SITE_MANAGER_SITE_ID = get_env_or_secret("UNIFI_SITE_MANAGER_SITE_ID")
    UNIFI_SM_WAN_STATUS_PATH = get_env_or_secret("UNIFI_SM_WAN_STATUS_PATH", "/ea/sites/{site_id}/wan")

    # Polling config
    NORMAL_POLL_SECONDS = get_env_int("NORMAL_POLL_SECONDS", 300)
    INCIDENT_POLL_SECONDS = get_env_int("INCIDENT_POLL_SECONDS", 30)
    RECOVERY_CONFIRMATION_COUNT = get_env_int("RECOVERY_CONFIRMATION_COUNT", 3)
    FORCE_PUSH_INTERVAL_SECONDS = get_env_int("FORCE_PUSH_INTERVAL_SECONDS", 50)
    UNIFI_QUERY_TIMEOUT_SECONDS = get_env_int("UNIFI_QUERY_TIMEOUT_SECONDS", 10)
    NODE_HEARTBEAT_INTERVAL_SECONDS = get_env_int("NODE_HEARTBEAT_INTERVAL_SECONDS", 60)

    # Kuma API Credentials
    KUMA_BASE_URL = get_env_or_secret("KUMA_BASE_URL")
    KUMA_USERNAME = get_env_or_secret("KUMA_USERNAME")
    KUMA_PASSWORD = get_env_or_secret("KUMA_PASSWORD")
    KUMA_GROUP_NAME = get_env_or_secret("KUMA_GROUP_NAME", "UniFi Status")
    KUMA_VERIFY_SSL = get_env_or_secret("KUMA_VERIFY_SSL", "false").lower() in ("true", "1", "yes")

    # Kuma Push URLs (Regular env vars or auto-provisioned)
    KUMA_INTERNET_PUSH_URL = get_env_or_secret("KUMA_INTERNET_PUSH_URL")
    KUMA_WAN1_PUSH_URL = get_env_or_secret("KUMA_WAN1_PUSH_URL")
    KUMA_WAN2_PUSH_URL = get_env_or_secret("KUMA_WAN2_PUSH_URL")
    KUMA_FAILOVER_PUSH_URL = get_env_or_secret("KUMA_FAILOVER_PUSH_URL")
    KUMA_NODE_HEARTBEAT_PUSH_URL = get_env_or_secret("KUMA_NODE_HEARTBEAT_PUSH_URL")
    KUMA_API_HEALTH_PUSH_URL = get_env_or_secret("KUMA_API_HEALTH_PUSH_URL")

    STRICT_UNKNOWN_FAILURE = get_env_or_secret("STRICT_UNKNOWN_FAILURE", "false").lower() in ("true", "1", "yes")
    FAILOVER_ALERTS_AS_DOWN = get_env_or_secret("FAILOVER_ALERTS_AS_DOWN", "true").lower() in ("true", "1", "yes")

    def validate(self):

        # Kuma Push URL validation
        urls = [
            self.KUMA_INTERNET_PUSH_URL, self.KUMA_WAN1_PUSH_URL, self.KUMA_WAN2_PUSH_URL,
            self.KUMA_FAILOVER_PUSH_URL,
            self.KUMA_NODE_HEARTBEAT_PUSH_URL, self.KUMA_API_HEALTH_PUSH_URL
        ]
        if not any(urls):
            logger.error("No Kuma Push URLs are set. The monitor will not report status to Uptime Kuma.")
        else:
            if self.KUMA_INTERNET_PUSH_URL: logger.info("Configured KUMA_INTERNET_PUSH_URL")
            if self.KUMA_WAN1_PUSH_URL: logger.info("Configured KUMA_WAN1_PUSH_URL")
            if self.KUMA_WAN2_PUSH_URL: logger.info("Configured KUMA_WAN2_PUSH_URL")
            if self.KUMA_FAILOVER_PUSH_URL: logger.info("Configured KUMA_FAILOVER_PUSH_URL")
            if self.KUMA_NODE_HEARTBEAT_PUSH_URL: logger.info("Configured KUMA_NODE_HEARTBEAT_PUSH_URL")
            if self.KUMA_API_HEALTH_PUSH_URL: logger.info("Configured KUMA_API_HEALTH_PUSH_URL")
        


config = Config()
