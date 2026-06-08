# UniFi WAN Monitor Helper

The **UniFi WAN Monitor Helper** is a high-availability, containerized Python application designed to act as a bridge between your UniFi Network/Gateway and Uptime Kuma. 

## Purpose & Goal

While Uptime Kuma is excellent at pinging external resources to determine if your internet is up, relying purely on pings can result in false positives or lack deep context (e.g., distinguishing between WAN1 going down while WAN2 takes over, vs a total outage). 

The goal of this project is to explicitly query the UniFi controller for its internal awareness of WAN interface health, failover state, and active routing. It processes this granular network state and maps it intelligently into standard Uptime Kuma push monitors. It is built from the ground up to support high-availability (HA) Docker Swarm deployments, utilizing an underlying SQLite database to seamlessly negotiate active polling leadership across multiple replicas without needing external dependencies like Redis.

## Features

- 🌐 **Multi-API Support**: Choose between the internal UniFi API (for UDM/UCG sessions), official Local API Keys, or the UI.com Site Manager cloud API.
- 🔄 **Dynamic Fallback**: Configure a priority list. If the primary API fails, it automatically queries the next.
- ⚡ **Real-time Webhooks**: Accepts real-time push events from your UniFi console.
- 🤖 **Uptime Kuma Auto-Provisioning**: Provide Kuma credentials, and the application will automatically create the required monitors and push URLs.
- 🛡️ **High Availability**: Run multiple replicas in Docker Swarm. They will elect a leader to poll the router, preventing API spam.
- ⏱️ **Adaptive Polling**: Polls slowly during peace-time, and rapidly during incidents.
- 🔒 **Docker Secrets Native**: All sensitive variables natively support standard `_FILE` suffixes for secure deployment.

---

## Quickstart (Docker Compose)

The easiest way to run the helper is via Docker Compose in `single` mode.
No Docker secrets directory is required — all credentials go in a local `.env` file.

1. **Create your environment file**
   ```bash
   cp .env.example .env
   ```

2. **Edit `.env`** with your specific values. At minimum, set:
   - `UNIFI_BASE_URL` — IP address of your UDM/Gateway (e.g., `https://192.168.1.1`)
   - `UNIFI_USERNAME` / `UNIFI_PASSWORD` — local UniFi admin credentials
   - `KUMA_BASE_URL` — URL of your Uptime Kuma instance (e.g., `http://192.168.1.100:3001`)
   - `KUMA_USERNAME` / `KUMA_PASSWORD` — Uptime Kuma admin credentials

3. **Build and deploy**
   ```bash
   docker compose up -d
   ```

Upon startup, the monitor will log into Uptime Kuma, create a "UniFi Status" group,
generate all required push monitors automatically, and begin polling your UniFi controller.

The healthcheck endpoint is available at `http://localhost:8080/health`.

---

## Auto-Provisioning vs Manual Overrides

The monitor integrates seamlessly with Uptime Kuma using the `uptime-kuma-api` library. 

**To use Auto-Provisioning**, simply supply:
- `KUMA_BASE_URL`
- `KUMA_USERNAME`
- `KUMA_PASSWORD_FILE` (or `KUMA_PASSWORD`)

The monitor will create 7 specific push monitors for you: Internet Health, WAN1 Status, WAN2 Status, Failover Active, Active Owner, Node Heartbeat, and API Health.

**To manually define monitors**, leave the provisioning credentials blank and explicitly define the push URLs in your environment:
- `KUMA_INTERNET_PUSH_URL`
- `KUMA_WAN1_PUSH_URL`
- `KUMA_WAN2_PUSH_URL`
- `KUMA_FAILOVER_PUSH_URL`
- `KUMA_ACTIVE_OWNER_PUSH_URL`
- `KUMA_NODE_HEARTBEAT_PUSH_URL`
- `KUMA_API_HEALTH_PUSH_URL`

*Note: Manual definitions always take precedence. If you provide both credentials AND a manual URL for WAN1, WAN1 will skip auto-provisioning and use your manual link.*

---

## Application Modes

Controlled by two main environment variables:

- `APP_DEPLOYMENT_MODE` (`compose` or `swarm`)
- `APP_ROLE_MODE` (`single` or `ha`)

### Single Mode
`APP_ROLE_MODE=single` disables lease negotiation. The container assumes it is the sole active worker. Best for basic `docker-compose` setups.

### High Availability (HA) Mode
`APP_ROLE_MODE=ha` relies on a shared SQLite database volume (e.g., a Ceph-backed mount on Docker Swarm). 
All containers boot and attempt to acquire the lease. Only the winner polls the UniFi API and pushes status to Kuma. If the winner container dies, the lease expires within `LEASE_TTL_SECONDS` and another container seamlessly takes over. Standby containers continue to emit Heartbeats.

---

## UniFi Webhook Setup (Optional but Recommended)

Configuring a webhook in your UniFi Network Application allows the monitor to react instantly to events (like a failover or outage) rather than waiting for the next polling cycle.

1. In your UniFi OS / Network Application, navigate to **Settings > System > Webhooks**.
2. Click **Add Webhook**.
3. Set the **URL** to point to your monitor container's webhook endpoint:
   - Example: `http://<your-docker-ip>:8080/webhook/unifi`
   - *Note: If you're using a reverse proxy like Traefik, use your public domain.*
4. If you configured `WEBHOOK_SHARED_SECRET` in your `.env`, enter that exact value in the **Secret** field in UniFi.
5. Under **Events**, select the events you want to trigger an immediate status check. "Network" and "Gateway" events are usually the most relevant for WAN status changes.
6. Click **Save**.

Whenever the UniFi controller sends a webhook, the monitor will immediately trigger a fresh poll of the WAN status and push any changes to Uptime Kuma.

---

## UniFi API Modes

Controlled by `UNIFI_API_MODE`.

1. **`local_internal`** (Recommended)
   Authenticates using standard local admin Username/Password via session cookies. Provides the most comprehensive gateway metrics on UDM devices.
2. **`local_api_key`**
   For newer UniFi Network Applications exposing local key generation. Uses the same internal `/stat/health` endpoint as `local_internal`, but authenticates cleanly via the `X-API-KEY` header instead of maintaining a cookie session.
3. **`site_manager`**
   A cloud-dependent fallback using `api.ui.com`. Excellent for scenarios where the helper is deployed off-site.

Configure `UNIFI_API_FALLBACK_ORDER=local_internal,local_api_key,site_manager` to allow the helper to gracefully degrade through APIs if one fails.

---

## Reverse Proxies & Authentication (Traefik, Authelia, etc.)

If you run your services behind a reverse proxy like Traefik and protect them with an authentication middleware (like Authelia or Authentik), you may run into connection issues.

### 1. Uptime Kuma Auto-Provisioning Fails
Uptime Kuma uses WebSockets (Socket.IO). If the monitor tries to auto-provision using your public URL (e.g. `https://uptime-kuma.example.com`) and it's blocked by an auth portal, you will see a `ConnectionError` in the logs.

**Option A (Recommended):** Change your `KUMA_BASE_URL` in `.env` to point to the internal Docker service name (e.g., `http://uptime-kuma:3001`). This bypasses Traefik and authentication entirely.
**Option B (External Monitors):** If the monitor is running externally, you must bypass authentication in Traefik for both the `/api/` and `/socket.io/` paths. 

Example Traefik docker labels for your Uptime Kuma container:
```yaml
# Rule 1: Secure route for your web browser
- "traefik.http.routers.kuma-secure.rule=Host(`uptime-kuma.yourdomain.com`)"
- "traefik.http.routers.kuma-secure.middlewares=my-auth-middleware"

# Rule 2: Bypass route for WebSockets and API pushes (No middleware attached)
- "traefik.http.routers.kuma-bypass.rule=Host(`uptime-kuma.yourdomain.com`) && (PathPrefix(`/api/`) || PathPrefix(`/socket.io/`))"
```
*(Note: Bypassing `/socket.io/` is secure because Uptime Kuma requires valid credentials to be sent in the WebSocket payload immediately upon connecting).*

### 2. UniFi Controller Polling Fails
If your UniFi Network Application is behind an authentication middleware, the monitor won't be able to reach the API to poll the WAN status.

**Solution:** Configure your reverse proxy to bypass authentication for the specific API endpoints the monitor uses:
* For **`local_internal`** AND **`local_api_key`** modes: Bypass `PathPrefix(/api/auth/login)` and `PathPrefix(/proxy/network/api/s/)`

---

## Configuration Variables Reference

Almost all sensitive fields support `_FILE` alternatives (e.g., `UNIFI_PASSWORD_FILE=/run/secrets/password`).

| Variable | Default | Description |
|---|---|---|
| `APP_DEPLOYMENT_MODE` | `compose` | Either `compose` or `swarm` |
| `APP_ROLE_MODE` | `single` | Either `single` or `ha` |
| `DB_PATH` | `/data/state/unifi-wan-monitor.db` | Path to SQLite database. Must be shared in `ha` mode. |
| `WEBHOOK_LISTEN_PORT` | `8080` | Port for the FastAPI listener |
| `UNIFI_API_MODE` | `local_internal` | Primary UniFi API to query |
| `UNIFI_BASE_URL` | `https://192.168.1.1` | Local address to your UniFi Gateway |
| `UNIFI_SITE` | `default` | Site identifier |
| `UNIFI_USERNAME` | *(empty)* | Local admin username |
| `UNIFI_PASSWORD` | *(empty)* | Local admin password |
| `KUMA_BASE_URL` | *(empty)* | Base URL for Uptime Kuma provisioning |
| `NORMAL_POLL_SECONDS` | `300` | How often to poll during healthy periods |
| `INCIDENT_POLL_SECONDS` | `30` | How often to poll when WAN is down/degraded |

*(See `docker-compose.yml` and `/app/config.py` for all available tuning variables).*
