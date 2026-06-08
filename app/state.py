"""
state.py — Shared in-memory application state.

All mutable state that needs to be shared between the FastAPI request handlers
(webhook.py) and the background worker loop (worker.py) lives here.

Because this is a single-process, single-replica application, plain Python
objects and asyncio primitives are sufficient — no external store required.
"""
import asyncio
from typing import Optional, Dict, Any

# The most recent normalized WAN status returned by query_unifi_status().
# None until the first successful poll completes after startup.
last_normalized_status: Optional[Dict[str, Any]] = None

# Set by the webhook handler when a UniFi event arrives.
# The worker loop checks and clears this to trigger an immediate poll.
webhook_pending: asyncio.Event = asyncio.Event()
