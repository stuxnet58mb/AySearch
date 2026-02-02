import base64
import hashlib
import json
import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urljoin


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_tracking_db_path() -> str:
    return (
        os.getenv("TRACKING_DB_FILE")
        or os.getenv("SENT_DB_FILE")
        or os.fspath(os.path.join("data", "sent_items.db"))
    )


def open_tracking_db(path: Optional[str] = None) -> sqlite3.Connection:
    db_path = path or get_tracking_db_path()
    conn = sqlite3.connect(db_path)
    conn.execute("pragma journal_mode=WAL")
    conn.execute("pragma synchronous=NORMAL")
    ensure_tracking_schema(conn)
    return conn


def ensure_tracking_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        create table if not exists articles (
            article_id text primary key,
            created_at text not null,
            source text,
            title text,
            price text,
            urls_json text,
            image_paths_json text,
            chat_id text,
            message_id text,
            telegram_url text
        )
        """
    )
    columns = {row[1] for row in conn.execute("pragma table_info(articles)")}
    if "telegram_url" not in columns:
        conn.execute("alter table articles add column telegram_url text")
    conn.execute(
        "create index if not exists idx_articles_source_created on articles(source, created_at desc)"
    )
    conn.execute(
        """
        create table if not exists click_events (
            id integer primary key autoincrement,
            article_id text not null,
            event_type text not null,
            target_url text,
            created_at text not null,
            user_id text,
            ip_hash text,
            ua_hash text
        )
        """
    )
    conn.execute("create index if not exists idx_click_events_article on click_events(article_id)")
    conn.commit()


@dataclass(frozen=True)
class ArticleRecord:
    article_id: str
    source: str
    title: str
    price: Optional[str]
    urls: list[str]
    image_paths: Optional[list[str]] = None
    chat_id: Optional[str] = None
    message_id: Optional[str] = None
    telegram_url: Optional[str] = None


def upsert_article(conn: sqlite3.Connection, article: ArticleRecord) -> None:
    created_at = _utc_now_iso()
    conn.execute(
        """
        insert into articles (
            article_id, created_at, source, title, price, urls_json, image_paths_json, chat_id, message_id, telegram_url
        ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        on conflict(article_id) do update set
            source=excluded.source,
            title=excluded.title,
            price=excluded.price,
            urls_json=excluded.urls_json,
            image_paths_json=excluded.image_paths_json,
            chat_id=excluded.chat_id,
            message_id=excluded.message_id,
            telegram_url=excluded.telegram_url
        """,
        (
            article.article_id,
            created_at,
            article.source,
            article.title,
            article.price,
            json.dumps(article.urls or [], ensure_ascii=False),
            json.dumps(article.image_paths or [], ensure_ascii=False),
            article.chat_id,
            article.message_id,
            article.telegram_url,
        ),
    )
    conn.commit()


def record_event(
    conn: sqlite3.Connection,
    article_id: str,
    event_type: str,
    target_url: Optional[str] = None,
    user_id: Optional[str] = None,
    ip: Optional[str] = None,
    user_agent: Optional[str] = None,
) -> None:
    created_at = _utc_now_iso()
    ip_hash = hashlib.sha256(ip.encode("utf-8")).hexdigest() if ip else None
    ua_hash = hashlib.sha256(user_agent.encode("utf-8")).hexdigest() if user_agent else None
    conn.execute(
        """
        insert into click_events (article_id, event_type, target_url, created_at, user_id, ip_hash, ua_hash)
        values (?, ?, ?, ?, ?, ?, ?)
        """,
        (article_id, event_type, target_url, created_at, user_id, ip_hash, ua_hash),
    )
    conn.commit()


def build_landing_url(article_id: str) -> Optional[str]:
    base = os.getenv("PUBLIC_BASE_URL", "").strip() or os.getenv("LANDING_BASE_URL", "").strip()
    if not base:
        return None
    if not base.endswith("/"):
        base += "/"
    return urljoin(base, f"{article_id}/choose")


def encode_target_url(url: str) -> str:
    token = base64.urlsafe_b64encode(url.encode("utf-8")).decode("ascii")
    return token.rstrip("=")


def decode_target_url(token: str) -> str:
    pad = "=" * ((4 - (len(token) % 4)) % 4)
    raw = base64.urlsafe_b64decode((token + pad).encode("ascii"))
    return raw.decode("utf-8")
