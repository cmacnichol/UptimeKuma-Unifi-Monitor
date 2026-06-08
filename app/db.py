import aiosqlite
import time
import json
import logging
import os
from config import config

logger = logging.getLogger(__name__)

async def init_db():
    db_dir = os.path.dirname(config.DB_PATH)
    if db_dir and not os.path.exists(db_dir):
        os.makedirs(db_dir, exist_ok=True)
        
    async with aiosqlite.connect(config.DB_PATH, timeout=10.0) as db:
        await db.execute("PRAGMA journal_mode=WAL")
        
        await db.execute("""
            CREATE TABLE IF NOT EXISTS lease (
                name TEXT PRIMARY KEY,
                owner TEXT NOT NULL,
                expires_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )
        """)
        
        await db.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT,
                event_type TEXT,
                payload TEXT,
                created_at INTEGER
            )
        """)
        
        await db.execute("""
            CREATE TABLE IF NOT EXISTS status (
                name TEXT PRIMARY KEY,
                value TEXT,
                updated_at INTEGER
            )
        """)
        
        await db.execute("""
            CREATE TABLE IF NOT EXISTS api_health (
                provider TEXT PRIMARY KEY,
                status TEXT,
                last_success INTEGER,
                last_error TEXT,
                updated_at INTEGER
            )
        """)
        
        await db.commit()

async def acquire_or_renew_lease() -> bool:
    """Returns True if this node is the active owner, False otherwise."""
    if config.APP_ROLE_MODE == "single":
        return True
        
    now = int(time.time())
    expires_at = now + config.LEASE_TTL_SECONDS
    
    async with aiosqlite.connect(config.DB_PATH, timeout=10.0) as db:
        # Check current lease
        async with db.execute("SELECT owner, expires_at FROM lease WHERE name = ?", (config.LEASE_NAME,)) as cursor:
            row = await cursor.fetchone()
            
        if row is None:
            # Lease doesn't exist, try to acquire it
            try:
                await db.execute(
                    "INSERT INTO lease (name, owner, expires_at, updated_at) VALUES (?, ?, ?, ?)",
                    (config.LEASE_NAME, config.NODE_NAME, expires_at, now)
                )
                await db.commit()
                return True
            except aiosqlite.IntegrityError:
                # Someone else grabbed it
                return False
                
        current_owner, current_expires_at = row
        
        if current_owner == config.NODE_NAME:
            # We own it, renew it
            await db.execute(
                "UPDATE lease SET expires_at = ?, updated_at = ? WHERE name = ? AND owner = ?",
                (expires_at, now, config.LEASE_NAME, config.NODE_NAME)
            )
            await db.commit()
            return True
            
        if now > current_expires_at:
            # Lease expired, take it over
            await db.execute(
                "UPDATE lease SET owner = ?, expires_at = ?, updated_at = ? WHERE name = ? AND expires_at = ?",
                (config.NODE_NAME, expires_at, now, config.LEASE_NAME, current_expires_at)
            )
            await db.commit()
            
            # Check if we successfully took it (rowcount == 1)
            async with db.execute("SELECT owner FROM lease WHERE name = ?", (config.LEASE_NAME,)) as cursor:
                check_row = await cursor.fetchone()
                return check_row and check_row[0] == config.NODE_NAME
                
        return False

async def get_lease_owner():
    async with aiosqlite.connect(config.DB_PATH, timeout=10.0) as db:
        async with db.execute("SELECT owner, expires_at FROM lease WHERE name = ?", (config.LEASE_NAME,)) as cursor:
            row = await cursor.fetchone()
            if row:
                owner, expires_at = row
                if int(time.time()) <= expires_at:
                    return owner
    return None

async def release_lease():
    """If we own the lease, clear it out gracefully."""
    if config.APP_ROLE_MODE == "single":
        return
        
    async with aiosqlite.connect(config.DB_PATH) as db:
        await db.execute("DELETE FROM lease WHERE name = ? AND owner = ?", (config.LEASE_NAME, config.NODE_NAME))
        await db.commit()

async def read_status(name: str):
    async with aiosqlite.connect(config.DB_PATH) as db:
        async with db.execute("SELECT value FROM status WHERE name = ?", (name,)) as cursor:
            row = await cursor.fetchone()
            if row:
                try:
                    return json.loads(row[0])
                except json.JSONDecodeError:
                    return row[0]
            return None

async def write_status(name: str, value: dict):
    now = int(time.time())
    value_str = json.dumps(value)
    async with aiosqlite.connect(config.DB_PATH) as db:
        await db.execute(
            "INSERT INTO status (name, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (name, value_str, now)
        )
        await db.commit()

async def insert_event(source: str, event_type: str, payload: dict):
    now = int(time.time())
    payload_str = json.dumps(payload)
    async with aiosqlite.connect(config.DB_PATH) as db:
        await db.execute(
            "INSERT INTO events (source, event_type, payload, created_at) VALUES (?, ?, ?, ?)",
            (source, event_type, payload_str, now)
        )
        await db.commit()

async def update_api_health(provider: str, status: str, error: str = ""):
    now = int(time.time())
    async with aiosqlite.connect(config.DB_PATH, timeout=10.0) as db:
        if status == "up":
            await db.execute(
                "INSERT INTO api_health (provider, status, last_success, last_error, updated_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(provider) DO UPDATE SET status=excluded.status, last_success=excluded.last_success, last_error='', updated_at=excluded.updated_at",
                (provider, status, now, "", now)
            )
        else:
            await db.execute(
                "INSERT INTO api_health (provider, status, last_success, last_error, updated_at) "
                "VALUES (?, ?, 0, ?, ?) "
                "ON CONFLICT(provider) DO UPDATE SET status=excluded.status, last_error=excluded.last_error, updated_at=excluded.updated_at",
                (provider, status, error, now)
            )
        await db.commit()

async def get_unprocessed_webhooks() -> bool:
    """Return True if any unprocessed webhook events exist, then clear the table."""
    async with aiosqlite.connect(config.DB_PATH, timeout=10.0) as conn:
        async with conn.execute("SELECT id FROM events LIMIT 1") as cursor:
            row = await cursor.fetchone()
        has_event = row is not None
        if has_event:
            await conn.execute("DELETE FROM events")
            await conn.commit()
    return has_event
