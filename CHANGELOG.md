# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.1] - Uptime Kuma 2.x Support

### Fixed
- **No Reports After a Restart:** The app tried to log in to Uptime Kuma once, at startup. If that failed, it stayed healthy but never reported. It now retries in the background until it succeeds, waiting 5 seconds at first and at most 5 minutes.
- **Login Lost With Uptime Kuma 2.x:** The login could arrive before Kuma was listening for it. The app now waits for Kuma's first `info` event, and allows 30 seconds for a slow login instead of 10.
- **Monitors Not Created on Uptime Kuma 2.x:** Kuma 2.x rejected every new monitor, because `uptime-kuma-api` does not send a field it requires.
- **Push Tokens in the Log:** Push URLs, which contain a secret token, were logged with every report. The log now names the monitor instead. Logs written by earlier versions still contain the tokens.
- **Container Unhealthy During an Outage:** The Docker healthcheck used `/health`, which returns 503 when the internet is down, so an orchestrator could restart the app during an outage. It now uses `/status`.
- **Late Reports While the Gateway Hangs:** The app sent nothing while it waited for UniFi, up to 10 seconds per provider, so all monitors could show as "pending" during an outage. Reports now continue during a poll.
- **Failover Reported as an Outage:** The local UniFi providers never detected a failover to WAN2, so an outage of WAN1 was reported as a full internet outage. They now ask the gateway which WAN carries the traffic.
- **Recent Outages Missed:** The local UniFi providers judged each WAN by its `availability`, which UniFi averages over a longer period, usually 24 hours. A WAN that had just gone down could still be reported as up. They now use its current state.

### Changed
- **Startup No Longer Waits for Uptime Kuma:** UniFi polling, `/health` and `/status` work while the app is still logging in.
- **Client Library:** Replaced `uptime-kuma-api`, which has had no release since 2023, with its maintained fork `uptime-kuma-api2`. Tested with Uptime Kuma 1.23.16, 2.4.0 and 2.5.12.
- **Node Heartbeat Interval:** `NODE_HEARTBEAT_INTERVAL_SECONDS` now defaults to 50 instead of 60. Uptime Kuma expects a report every 60 seconds, so a slightly late one showed as "pending". If you set this variable yourself, lower it too.

## [1.1.0] - Architecture Simplification

### Added
- **`/status` Endpoint:** New `GET /status` endpoint that always returns 200 with the full normalized WAN state dictionary. Useful for dashboards, scripts, and debugging without binary 200/503 behavior.
- **`KUMA_VERIFY_SSL`:** Dedicated environment variable to control SSL certificate verification for Uptime Kuma push requests. Defaults to `false` for self-signed/local instances.
- **Multi-platform Docker Images:** GitHub Actions workflow now builds and publishes images for both `linux/amd64` and `linux/arm64` (Raspberry Pi, Apple Silicon Swarm nodes).
- **GitHub Actions Layer Cache:** Build cache enabled for faster CI rebuild times.

### Changed
- **Stateless Architecture:** Removed SQLite/aiosqlite entirely. All state (last WAN status, webhook signals) is now held in-memory via plain Python objects and `asyncio.Event`. No volume mount or database file required.
- **Smart Worker Sleep:** Replaced the 1Hz `asyncio.sleep(1)` busy loop with `asyncio.wait_for(event.wait(), timeout=next_scheduled_event)`. The worker now wakes instantly when a UniFi webhook arrives instead of waiting up to 1 second.
- **Reduced Log Noise:** Routine Kuma force-push confirmations are now logged at `DEBUG` level instead of `INFO`. State-change pushes remain `INFO`.
- **Python Base Image:** Upgraded from `python:3.11-slim` to `python:3.12-slim`.
- **Healthcheck Start Period:** Docker healthcheck `--start-period` increased from 15s to 60s to allow time for the first UniFi poll to complete before the orchestrator considers the container unhealthy.

### Fixed
- **False INCIDENT MODE on Startup:** The worker no longer enters INCIDENT MODE on first boot before the first poll completes.
- **Session Cookie Not Cleared on Auth Failure:** `LocalInternalProvider` now clears its session cookie and CSRF token when authentication fails, preventing an infinite re-auth loop on stale credentials.
- **WAN2 Detection in `local_internal`:** Now uses `uptime_stats` (same as `local_api_key`) for accurate per-WAN availability, with fallback to `wan2_ip` presence for older firmware.
- **Kuma Push URLs Ignored `_FILE` Secrets:** All Kuma push URL config vars now use `get_env_or_secret()` consistently, enabling Docker Secrets support.
- **Missing Push URLs Logged at WARNING:** Promoted to `ERROR` level so misconfigured deployments are impossible to miss.

### Removed
- **High Availability Lease Negotiation:** Removed the SQLite-based HA lease system (`acquire_or_renew_lease`, `release_lease`, `get_lease_owner`). The app runs as a single replica managed by Docker Swarm or Compose.
- **Active Owner Kuma Monitor:** Removed the `Active Owner` push monitor from auto-provisioning; it was only meaningful in a multi-replica context.
- **`APP_ROLE_MODE` / `APP_DEPLOYMENT_MODE`:** Removed HA mode environment variables.
- **`DB_PATH` / `aiosqlite`:** No database path configuration or volume mount needed.
- **`UNIFI_QUERY_RETRIES` / `UNIFI_RETRY_BACKOFF_SECONDS`:** Removed unimplemented config variables.
- **`UNIFI_SM_HOSTS_PATH` / `UNIFI_SM_SITES_PATH`:** Removed unused Site Manager path variables.

---

## [1.0.0] - Initial Release

### Added
- **Multi-API UniFi Support:** Connect to UniFi gateways using the Local Internal (username/password), Local API Key, or Site Manager Cloud API.
- **Dynamic Fallback:** Automatically cascade through configured UniFi API providers if the primary endpoint goes down.
- **Uptime Kuma Integration:** Reports Internet Health, WAN1, WAN2, Failover state, API Health, and Node Heartbeats to Uptime Kuma.
- **Uptime Kuma Auto-Provisioning:** Ability to automatically authenticate with Uptime Kuma, create a dedicated group, and generate all required push monitors on the fly.
- **Incident Polling:** Automatically drops from a `NORMAL_POLL_SECONDS` interval to a faster `INCIDENT_POLL_SECONDS` interval when WAN instability is detected.
- **FastAPI Webhooks:** Exposes `/webhook/unifi` to accept real-time pushes directly from the UniFi console to circumvent standard polling intervals.
- **Healthcheck Endpoint:** Standard HTTP `/health` endpoint reflecting the normalized status of the UniFi internet connection.
- **Docker Secrets:** Secure initialization of credentials via standard Docker Swarm `*_FILE` secrets mappings.
