from typing import Dict, Any

def normalize_unifi_status(raw_data: Dict[str, Any], provider_name: str) -> Dict[str, Any]:
    """
    Convert UniFi-specific data into one consistent internal object:
    {
      "internet_status": "up|down|degraded|unknown",
      "wan1_status": "up|down|standby|unknown",
      "wan2_status": "up|down|standby|unknown",
      "active_wan": "wan1|wan2|unknown",
      "failover_active": true|false,
      "public_ip": "x.x.x.x|unknown",
      "provider": "local_internal|local_api_key|site_manager",
      "message": "human-readable summary"
    }
    """
    # This logic heavily depends on how raw_data is structured by different providers.
    # Below is a generic normalization framework that we will adapt.
    
    # Defaults
    status = {
        "internet_status": "unknown",
        "wan1_status": "unknown",
        "wan2_status": "unknown",
        "active_wan": "unknown",
        "failover_active": False,
        "public_ip": "unknown",
        "provider": provider_name,
        "message": "Data normalization pending"
    }
    
    if not raw_data:
        status["message"] = "No data available from provider"
        return status
        
    # Example logic assuming a unified internal format passed from providers:
    # Providers should ideally pre-parse the crazy JSON into this simpler format:
    # { 'wan1': {'up': True, 'ip': '...'}, 'wan2': {'up': False, 'ip': '...'}, 'primary': 'wan1' }
    
    wan1_up = raw_data.get('wan1', {}).get('up', False)
    wan2_up = raw_data.get('wan2', {}).get('up', False)
    primary = raw_data.get('primary', 'wan1')
    active = raw_data.get('active', primary) # which one is currently routing traffic
    
    status["wan1_status"] = "up" if wan1_up else "down"
    status["wan2_status"] = "up" if wan2_up else "down"
    
    status["public_ip"] = raw_data.get(active, {}).get('ip', 'unknown')
    
    if active == 'wan2' and primary == 'wan1' and wan2_up:
        status["failover_active"] = True
        status["active_wan"] = "wan2"
        if not wan1_up:
            status["internet_status"] = "degraded"
            status["message"] = "DEGRADED: WAN1 down, failover to WAN2 active."
        else:
            # Strange state, both up but using secondary?
            status["internet_status"] = "up"
            status["message"] = "Failover to WAN2 is active."
            status["wan1_status"] = "standby" # It's up but not active
    elif active == 'wan1' and wan1_up:
        status["active_wan"] = "wan1"
        status["internet_status"] = "up"
        status["failover_active"] = False
        status["message"] = "Internet is UP on WAN1."
        if wan2_up:
            status["wan2_status"] = "standby"
    else:
        # Both down or unknown
        status["internet_status"] = "down"
        status["active_wan"] = "unknown"
        status["message"] = "Internet is DOWN. All WANs appear offline."

    return status
