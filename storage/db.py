import sqlite3
import hashlib
import os
from datetime import datetime, timezone


DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "seen.db")


def _get_connection():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS notified_items (
            item_key TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            url TEXT NOT NULL,
            title TEXT,
            first_seen TEXT NOT NULL
        )
    """)
    conn.commit()
    return conn


def item_key(item: dict) -> str:
    """Identifiant unique d'un résultat.

    Reddit et F5Bot : l'URL du post, pour ne pas renotifier un post modifié, ni
    envoyer deux fois un post trouvé par les deux sources.
    PulseMedica : le contenu, car tous les blocs d'une page partagent la même URL.
    ClinicalTrials : le contenu, pour signaler aussi les changements de statut.
    """
    if item["source"] in ("reddit", "f5bot"):
        return item["url"]
    content_hash = hashlib.sha256(item["text"].encode("utf-8")).hexdigest()
    return f"{item['source']}:{content_hash}"


def is_seen(item: dict) -> bool:
    conn = _get_connection()
    try:
        row = conn.execute("SELECT 1 FROM notified_items WHERE item_key = ?", (item_key(item),)).fetchone()
        return row is not None
    finally:
        conn.close()


def mark_seen(items: list[dict]):
    now = datetime.now(timezone.utc).isoformat()
    conn = _get_connection()
    try:
        conn.executemany(
            "INSERT OR IGNORE INTO notified_items (item_key, source, url, title, first_seen) VALUES (?, ?, ?, ?, ?)",
            [(item_key(item), item["source"], item["url"], item["title"], now) for item in items],
        )
        conn.commit()
    finally:
        conn.close()
