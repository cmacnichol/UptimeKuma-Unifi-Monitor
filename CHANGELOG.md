# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - Initial Release

### Added
- **Multi-API UniFi Support:** Connect to UniFi gateways using the Local Internal (username/password), Local API Key, or Site Manager Cloud API.
- **Dynamic Fallback:** Automatically cascade through configured UniFi API providers if the primary endpoint goes down.
- **Uptime Kuma Integration:** Reports Internet Health, WAN1, WAN2, Failover state, API Health, and Node Heartbeats to Uptime Kuma.
- **Uptime Kuma Auto-Provisioning:** Ability to automatically authenticate with Uptime Kuma, create a dedicated group, and generate all required push monitors on the fly.
- **High Availability (HA) Leasing:** Support for global Docker Swarm deployments. Containers negotiate an active lease via an underlying SQLite WAL database to ensure only one node polls the UniFi router and pushes authoritative state.
- **Incident Polling:** Automatically drops from a `NORMAL_POLL_SECONDS` interval to a faster `INCIDENT_POLL_SECONDS` interval when WAN instability is detected.
- **FastAPI Webhooks:** Exposes `/webhook/unifi` to accept real-time pushes directly from the UniFi console to circumvent standard polling intervals.
- **Healthcheck Endpoint:** Standard HTTP `/health` endpoint reflecting the normalized status of the UniFi internet connection.
- **Docker Secrets:** Secure initialization of credentials via standard Docker Swarm `*_FILE` secrets mappings.
