"""Bounded SQLite settings for NEON-LITE.

Durability is intentionally unchanged: live worlds continue to use WAL and
FULL synchronous commits.  Only page-cache, temporary-store and checkpoint
limits adapt to the selected memory profile.
"""
from __future__ import annotations

import os
import sqlite3


_CACHE_KIB = {"ultra_lite": 2048, "lite": 4096, "standard": 8192, "advanced": 16384}
_WAL_PAGES = {"ultra_lite": 256, "lite": 512, "standard": 1024, "advanced": 2048}


def profile_name(env=None) -> str:
    env = os.environ if env is None else env
    value = str(env.get("NEONOCEAN_RESOURCE_PROFILE", "standard")).strip().lower()
    return value if value in _CACHE_KIB else "standard"


def configure(db: sqlite3.Connection, readonly: bool = False, env=None) -> sqlite3.Connection:
    """Apply bounded connection pragmas and return ``db`` for chaining."""
    profile = profile_name(env)
    cache = _CACHE_KIB[profile]
    wal_pages = _WAL_PAGES[profile]
    # Negative cache_size is KiB, unlike the page-count form.  It bounds the
    # native SQLite page cache without weakening the snapshot durability gate.
    db.execute(f"PRAGMA cache_size={-cache}")
    db.execute("PRAGMA mmap_size=0")
    db.execute("PRAGMA busy_timeout=5000" if not readonly else "PRAGMA busy_timeout=250")
    if readonly:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA temp_store=FILE")
        return db
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=FULL")
    db.execute("PRAGMA temp_store=FILE")
    db.execute(f"PRAGMA wal_autocheckpoint={wal_pages}")
    db.execute(f"PRAGMA journal_size_limit={max(1024 * 1024, cache * 1024 * 2)}")
    return db

