import asyncio
import json
import hashlib
import os
import re
import time
import html
import sqlite3
import sys
from joblib import load
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import certifi
import requests
from telethon import TelegramClient
from telethon.errors import FileMigrateError
from telethon.tl.types import Channel, Chat, MessageEntityTextUrl, MessageEntityUrl

from article_tracking import ArticleRecord, build_landing_url, ensure_tracking_schema, upsert_article

try:
    from image_vision import analyze_images
except Exception:
    analyze_images = None

API_ID = int(os.getenv("TG_API_ID", "0"))
API_HASH = os.getenv("TG_API_HASH", "")
TG_SESSION = os.getenv("TG_SESSION", "telegram_export")
TG_SESSION_PATH = os.getenv("TG_SESSION_PATH", "").strip()

TG_BOT_TOKEN = os.getenv("TG_BOT_TOKEN", "")
TG_TARGET_CHAT = os.getenv("TG_TARGET_CHAT", "")
TG_PARSE_MODE = os.getenv("TG_PARSE_MODE", "HTML")
MODEL_FILE = Path(os.getenv("MODEL_FILE", "data/model.joblib"))
VECTORIZER_FILE = Path(os.getenv("VECTORIZER_FILE", "data/vectorizer.joblib"))
PREDICT_THRESHOLD = float(os.getenv("PREDICT_THRESHOLD", "0.6"))
USE_AI_FILTER = os.getenv("USE_AI_FILTER", "true").lower() in {"1", "true", "yes"}

OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "data"))
MEDIA_DIR = OUTPUT_DIR / "media"
SENT_STATE_FILE = Path(os.getenv("SENT_STATE_FILE", OUTPUT_DIR / "sent_state.json"))
SENT_DB_FILE = Path(os.getenv("SENT_DB_FILE", OUTPUT_DIR / "sent_items.db"))

MAX_MESSAGES_PER_CHAT = int(os.getenv("MAX_MESSAGES_PER_CHAT", "200"))
MAX_TOTAL_MESSAGES = int(os.getenv("MAX_TOTAL_MESSAGES", "0"))
DOWNLOAD_MEDIA = os.getenv("DOWNLOAD_MEDIA", "true").lower() in {"1", "true", "yes"}
FLUSH_EVERY = int(os.getenv("FLUSH_EVERY", "200"))
INCLUDE_CHATS = [c.strip() for c in os.getenv("INCLUDE_CHATS", "").split(",") if c.strip()]
EXCLUDE_CHATS = [c.strip() for c in os.getenv("EXCLUDE_CHATS", "").split(",") if c.strip()]
PINNED_CHATS = [c.strip() for c in os.getenv("PINNED_CHATS", "").split(",") if c.strip()]
PINNED_RELAX_FILTER = os.getenv("PINNED_RELAX_FILTER", "true").lower() in {"1", "true", "yes"}
PREFERRED_CHATS = [c.strip() for c in os.getenv("PREFERRED_CHATS", "").split(",") if c.strip()]
MAX_NON_PREFERRED_TOTAL = int(os.getenv("MAX_NON_PREFERRED_TOTAL", "25"))
PREFERRED_RELAX_FILTER = os.getenv("PREFERRED_RELAX_FILTER", "true").lower() in {"1", "true", "yes"}
SHOW_AI_SCORE = os.getenv("SHOW_AI_SCORE", "true").lower() in {"1", "true", "yes"}
REJECTION_LOG_FILE = Path(os.getenv("REJECTION_LOG_FILE", OUTPUT_DIR / "rejected.log"))
AUTO_RESTART = os.getenv("AUTO_RESTART", "true").lower() in {"1", "true", "yes"}
AUTO_RESTART_DELAY = float(os.getenv("AUTO_RESTART_DELAY", "5"))
RUN_CONTINUOUS = os.getenv("RUN_CONTINUOUS", "true").lower() in {"1", "true", "yes"}
CYCLE_SLEEP_SECONDS = float(os.getenv("CYCLE_SLEEP_SECONDS", "30"))
MIN_KEYWORDS_HIT = int(os.getenv("MIN_KEYWORDS_HIT", "2"))
REQUIRE_NUMBER = os.getenv("REQUIRE_NUMBER", "false").lower() in {"1", "true", "yes"}
REQUIRE_URL = os.getenv("REQUIRE_URL", "false").lower() in {"1", "true", "yes"}
BLACKLIST_CHATS = [c.strip() for c in os.getenv("BLACKLIST_CHATS", "").split(",") if c.strip()]
WHITELIST_CHATS = [c.strip() for c in os.getenv("WHITELIST_CHATS", "").split(",") if c.strip()]
VISION_ENABLED = os.getenv("VISION_ENABLED", "false").lower() in {"1", "true", "yes"}
VISION_APPEND_TO_CAPTION = os.getenv("VISION_APPEND_TO_CAPTION", "true").lower() in {"1", "true", "yes"}
DRY_RUN = os.getenv("DRY_RUN", "false").lower() in {"1", "true", "yes"}
SEND_DELAY_SECONDS = float(os.getenv("SEND_DELAY_SECONDS", "1.0"))
FAST_MODE = os.getenv("FAST_MODE", "false").lower() in {"1", "true", "yes"}
VALID_PER_CHAT = int(os.getenv("VALID_PER_CHAT", "50"))
DUPLICATE_WINDOW_DAYS = int(os.getenv("DUPLICATE_WINDOW_DAYS", "7"))
FORCE_BUY_LINK = os.getenv("FORCE_BUY_LINK", "false").lower() in {"1", "true", "yes"}
HUB_API_URL = os.getenv("HUB_API_URL", "").strip() or os.getenv("PUBLIC_BASE_URL", "").strip()
HUB_API_TOKEN = os.getenv("HUB_API_TOKEN", "").strip()

KEYWORDS = [
    "link",
    "price",
    "prix",
    "t-shirt",
    "tshirt",
    "hoodie",
    "sneaker",
    "clothing",
    "vetement",
    "vêtement",
    "shoe",
    "sneakers",
    "apparel",
]

URL_REGEX = re.compile(r"https?://[^\s)]+", re.IGNORECASE)
TME_REGEX = re.compile(r"https?://(?:t\.me|telegram\.me)/", re.IGNORECASE)
SUPPLIER_NAME_REGEX = re.compile(r"\b([A-Za-z0-9]+Buy)\b", re.IGNORECASE)
PRICE_REGEX = re.compile(r"(?:price|prix)\s*[:：]?\s*([$€]?)\s*([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
NUMBER_REGEX = re.compile(r"\b\d+(?:[.,]\d+)?\b")
ITEM_TYPE_KEYWORDS = {
    "t-shirt": "tshirt",
    "tshirt": "tshirt",
    "shirt": "tshirt",
    "hoodie": "hoodie",
    "sweat": "hoodie",
    "jacket": "jacket",
    "coat": "jacket",
    "pants": "pants",
    "jeans": "pants",
    "sneaker": "shoes",
    "shoe": "shoes",
    "shoes": "shoes",
    "bag": "bag",
    "wallet": "bag",
    "belt": "accessory",
    "hat": "accessory",
    "cap": "accessory",
}

BLOCKED_PHRASES = [
    "LoongBuy Spreadsheet",
    "https://loongbuysheet.com/",
    "Discord Server",
    "https://discord.gg/zKWWTp5bz4",
    "Register here for $300 FREE",
    "https://loongbuy.com/register?code=2LFZN2H2",
]


def safe_name(name: str) -> str:
    name = name.strip() or "unknown"
    name = re.sub(r"[^a-zA-Z0-9._-]+", "_", name)
    return name[:80]


def should_process(chat_name: str) -> bool:
    if INCLUDE_CHATS and chat_name not in INCLUDE_CHATS:
        return False
    if chat_name in EXCLUDE_CHATS:
        return False
    return True


def dialog_identifiers(dialog) -> set[str]:
    identifiers = set()
    if dialog.name:
        identifiers.add(dialog.name)
    username = getattr(dialog.entity, "username", None)
    if username:
        identifiers.add(username)
        identifiers.add(f"@{username}")
    identifiers.add(str(dialog.id))
    return identifiers


def is_target_dialog(dialog) -> bool:
    target = (TG_TARGET_CHAT or "").strip()
    if not target:
        return False
    identifiers = {item.lower() for item in dialog_identifiers(dialog)}
    return target.lower() in identifiers


def is_pinned_dialog(dialog) -> bool:
    if not PINNED_CHATS:
        return False
    identifiers = dialog_identifiers(dialog)
    return any(pin in identifiers for pin in PINNED_CHATS)


def is_preferred_dialog(dialog) -> bool:
    if not PREFERRED_CHATS:
        return False
    identifiers = dialog_identifiers(dialog)
    return any(pref in identifiers for pref in PREFERRED_CHATS)


def clean_text(text: str) -> str:
    if not text:
        return ""
    lines = []
    for line in text.splitlines():
        if any(phrase in line for phrase in BLOCKED_PHRASES):
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def log_rejection(chat_name: str, chat_id: int, message_id: int, reason: str) -> None:
    REJECTION_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().isoformat()
    REJECTION_LOG_FILE.open("a", encoding="utf-8").write(
        f"[{timestamp}] {chat_name} ({chat_id}) msg={message_id} reason={reason}\n"
    )


def keyword_score(text: str) -> int:
    text_lc = text.lower()
    return sum(1 for k in KEYWORDS if k in text_lc)


def extract_title(text: str) -> str:
    title_regex = re.compile(
        r"^(?:[^A-Za-z0-9\u00C0-\u024F]*\s*)?(?:produit|product|article|item|titre|title|nom|name)\s*[:：-]\s*(.+)$",
        re.IGNORECASE,
    )
    ignored_phrases = (
        "spreadsheet",
        "view full gallery",
        "official spreadsheet",
        "best spreadsheet",
        "inscrivez-vous",
        "inscrivez vous",
        "coupon",
        "register",
        "customer support",
        "telegram customer support",
    )

    # 1) Prefer explicit product/title lines (e.g. "Produit: ...", "Article: ...").
    for raw in text.splitlines():
        line = (raw or "").strip()
        if not line:
            continue
        m = title_regex.match(line)
        if m:
            candidate = m.group(1).strip(" \t-–—")
            if candidate:
                return candidate[:200]

    # 2) Fallback: first non-empty, non-link, non-spreadsheet-ish line.
    for raw in text.splitlines():
        line = (raw or "").strip()
        if not line:
            continue
        line_lc = line.lower()
        if any(p in line_lc for p in ignored_phrases):
            continue
        if URL_REGEX.search(line):
            continue
        if len(re.sub(r"\W+", "", line)) < 4:
            continue
        return line[:200]

    return "Article"


def extract_price(text: str) -> Optional[str]:
    m = PRICE_REGEX.search(text or "")
    if not m:
        return None
    currency = m.group(1) or ""
    value = m.group(2)
    return f"{currency}{value}".strip()


def normalize_url(url: str) -> Optional[str]:
    try:
        candidate = url.strip()
        parsed = urlparse(candidate)
        if parsed.scheme and parsed.netloc:
            return candidate
        if not parsed.scheme and parsed.netloc:
            return f"https:{candidate}"
        if not parsed.scheme and parsed.path:
            fallback = f"https://{candidate.lstrip('/')}"
            parsed = urlparse(fallback)
            if parsed.scheme and parsed.netloc:
                return fallback
    except Exception:
        return None
    return None


def extract_all_urls(text: str, entities: Optional[list]) -> list[str]:
    urls = []
    if entities:
        for ent in entities:
            if isinstance(ent, MessageEntityTextUrl) and ent.url:
                normalized = normalize_url(ent.url)
                if normalized and not TME_REGEX.search(normalized):
                    urls.append(normalized)
            elif isinstance(ent, MessageEntityUrl):
                url_text = (text or "")[ent.offset : ent.offset + ent.length]
                normalized = normalize_url(url_text)
                if normalized and not TME_REGEX.search(normalized):
                    urls.append(normalized)
    for url in URL_REGEX.findall(text or ""):
        normalized = normalize_url(url)
        if normalized and not TME_REGEX.search(normalized):
            urls.append(normalized)
    seen = set()
    unique = []
    for url in urls:
        if url in seen:
            continue
        seen.add(url)
        unique.append(url)
    return unique


def is_blacklisted_dialog(dialog) -> bool:
    if not BLACKLIST_CHATS:
        return False
    identifiers = dialog_identifiers(dialog)
    return any(block in identifiers for block in BLACKLIST_CHATS)


def is_whitelisted_dialog(dialog) -> bool:
    if not WHITELIST_CHATS:
        return False
    identifiers = dialog_identifiers(dialog)
    return any(allow in identifiers for allow in WHITELIST_CHATS)


def pretty_link_label(url: str) -> str:
    domain = urlparse(url).netloc.replace("www.", "")
    mapping = {
        "weidian.com": "Weidian",
        "loongbuy.com": "LoongBuy",
        "cnfans.com": "CNFans",
        "acbuy.com": "AcBuy",
        "kakobuy.com": "KakoBuy",
        "oopbuy.com": "OopBuy",
        "mulebuy.com": "MuleBuy",
        "hipobuy.com": "HipoBuy",
        "allchinabuy.com": "AllChinaBuy",
        "joyagoo.com": "Joyagoo",
        "sugargoo.com": "Sugargoo",
        "usfans.com": "USFans",
        "superbuy.com": "SuperBuy",
        "cssbuy.com": "CSSBuy",
        "lovegobuy.com": "LoveGoBuy",
        "ootdbuy.com": "OOTDBuy",
        "eastmallbuy.com": "EastMallBuy",
        "litbuy.com": "LitBuy",
        "orientdig.com": "OrientDig",
        "vigorbuy.com": "VigorBuy",
    }
    return f"🔗{mapping.get(domain, domain)}"


def extract_supplier(text: str, entities: Optional[list]) -> tuple[Optional[str], Optional[str]]:
    urls = extract_all_urls(text, entities)
    if urls:
        label = urlparse(urls[0]).netloc.replace("www.", "")
        return label, urls[0]

    m = SUPPLIER_NAME_REGEX.search(text or "")
    if not m:
        return None, None
    return m.group(1), None


def should_send(text: str, entities: Optional[list], has_media: bool, is_pinned: bool) -> bool:
    if not has_media:
        return False
    if REQUIRE_NUMBER and not NUMBER_REGEX.search(text or ""):
        if not (is_pinned and PINNED_RELAX_FILTER):
            return False
    urls = extract_all_urls(text, entities)
    if REQUIRE_URL and not urls:
        return False
    return True


def load_sent_state() -> tuple[set[str], dict[str, int], set[str]]:
    if not SENT_STATE_FILE.exists():
        return set(), {}, set()
    try:
        data = json.loads(SENT_STATE_FILE.read_text(encoding="utf-8"))
        sent = set(data.get("sent", []))
        offsets_raw = data.get("offsets", {})
        offsets = {str(k): int(v) for k, v in offsets_raw.items() if str(v).isdigit()}
        hashes = set(data.get("hashes", []))
        return sent, offsets, hashes
    except Exception:
        return set(), {}, set()


def save_sent_state(sent: set[str], offsets: dict[str, int], hashes: set[str]) -> None:
    SENT_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = {"sent": sorted(sent), "offsets": offsets, "hashes": sorted(hashes)}
    SENT_STATE_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def compute_item_hash(title: str, price: Optional[str], all_urls: list[str]) -> str:
    key = "|".join([title.strip().lower(), (price or "").strip().lower()] + [u.lower() for u in all_urls])
    return hashlib.sha1(key.encode("utf-8")).hexdigest()


def resolve_session_name() -> str:
    if TG_SESSION_PATH:
        return TG_SESSION_PATH

    base_name = TG_SESSION or "telegram_export"
    base_path = Path(base_name)
    candidates = []
    if base_path.suffix == ".session":
        candidates.append(base_path)
    else:
        candidates.append(Path.cwd() / f"{base_name}.session")
        candidates.append(Path.cwd().parent / f"{base_name}.session")

    for candidate in candidates:
        if candidate.exists():
            return str(candidate)

    return base_name


def detect_item_type(text: str) -> str:
    text_lc = (text or "").lower()
    for keyword, item_type in ITEM_TYPE_KEYWORDS.items():
        if keyword in text_lc:
            return item_type
    return "unknown"


def build_telegram_message_url(dialog, message_id: int) -> Optional[str]:
    username = getattr(dialog.entity, "username", None)
    if username:
        return f"https://t.me/{username}/{message_id}"
    try:
        raw_id = str(dialog.id)
        if raw_id.startswith("-100"):
            internal_id = raw_id[4:]
        else:
            internal_id = raw_id.lstrip("-")
        if internal_id:
            return f"https://t.me/c/{internal_id}/{message_id}"
    except Exception:
        return None
    return None


def push_article_to_hub(article: ArticleRecord) -> None:
    if not HUB_API_URL:
        return
    url = HUB_API_URL.rstrip("/") + "/api/articles/upsert"
    headers = {}
    if HUB_API_TOKEN:
        headers["X-Api-Token"] = HUB_API_TOKEN
    payload = {
        "article_id": article.article_id,
        "source": article.source,
        "title": article.title,
        "price": article.price,
        "urls": article.urls,
        "image_paths": article.image_paths or [],
        "chat_id": article.chat_id,
        "message_id": article.message_id,
        "telegram_url": article.telegram_url,
    }
    try:
        requests.post(url, json=payload, headers=headers, timeout=10, verify=certifi.where())
    except Exception:
        pass


def init_sent_db() -> sqlite3.Connection:
    SENT_DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(SENT_DB_FILE)
    conn.execute(
        """
        create table if not exists sent_items (
            item_hash text primary key,
            first_sent_at text not null,
            last_sent_at text not null,
            item_type text,
            chat_id text,
            message_id text
        )
        """
    )
    ensure_tracking_schema(conn)
    conn.commit()
    return conn


def should_skip_due_to_dup(conn: sqlite3.Connection, item_hash: str) -> bool:
    cur = conn.execute(
        "select last_sent_at from sent_items where item_hash = ?",
        (item_hash,),
    )
    row = cur.fetchone()
    if not row:
        return False
    last_sent_at = datetime.fromisoformat(row[0])
    return (datetime.utcnow() - last_sent_at).days < DUPLICATE_WINDOW_DAYS


def mark_sent_in_db(
    conn: sqlite3.Connection,
    item_hash: str,
    item_type: str,
    chat_id: int,
    message_id: int,
):
    now = datetime.utcnow().isoformat()
    conn.execute(
        """
        insert into sent_items (item_hash, first_sent_at, last_sent_at, item_type, chat_id, message_id)
        values (?, ?, ?, ?, ?, ?)
        on conflict(item_hash) do update set last_sent_at=excluded.last_sent_at
        """,
        (item_hash, now, now, item_type, str(chat_id), str(message_id)),
    )
    conn.commit()


def build_text_for_model(text: str, urls: list[str], extra_text: str | None = None) -> str:
    base = (text or "") + " " + " ".join(urls or [])
    if extra_text:
        return base + " " + extra_text
    return base


def build_caption(
    title: str,
    price: Optional[str],
    supplier_label: Optional[str],
    supplier_url: Optional[str],
    all_urls: list[str],
    landing_url: Optional[str] = None,
    telegram_url: Optional[str] = None,
    extra_lines: Optional[list[str]] = None,
    max_len: int = 950,
) -> str:
    safe_title = html.escape(title or "Article")
    safe_price = html.escape(price or "N/A")
    lines = [f"<b>📦: {safe_title}</b>", f"💵: {safe_price}"]

    if extra_lines:
        for line in extra_lines:
            if line:
                lines.append(html.escape(line))

    if telegram_url:
        safe_tg = html.escape(telegram_url, quote=True)
        lines.append(f"Telegram Source = {safe_tg}")

    if all_urls:
        lines.append("")
        lines.append("Liens:")
        for url in all_urls:
            safe_label = html.escape(pretty_link_label(url))
            safe_url = html.escape(url, quote=True)
            candidate = lines + [f"• <a href=\"{safe_url}\">{safe_label}</a>"]
            if len("\n".join(candidate)) > max_len:
                break
            lines = candidate
    elif supplier_url:
        safe_label = html.escape(supplier_label or "Link")
        safe_url = html.escape(supplier_url, quote=True)
        lines.append(f"Link: <a href=\"{safe_url}\">{safe_label}</a>")
    elif supplier_label:
        lines.append(f"Link: {html.escape(supplier_label)}")

    return "\n".join(lines)


def send_telegram_post(
    title: str,
    price: Optional[str],
    supplier_label: Optional[str],
    supplier_url: Optional[str],
    all_urls: list[str],
    image_path: Optional[str],
    landing_url: Optional[str] = None,
    telegram_url: Optional[str] = None,
    extra_lines: Optional[list[str]] = None,
):
    if DRY_RUN:
        print(f"DRY_RUN: {title} | {price} | {supplier_label} | {supplier_url} | {image_path}")
        return

    if not TG_BOT_TOKEN or not TG_TARGET_CHAT:
        raise SystemExit("Missing TG_BOT_TOKEN or TG_TARGET_CHAT environment variables.")

    caption = build_caption(
        title,
        price,
        supplier_label,
        supplier_url,
        all_urls,
        landing_url=landing_url,
        telegram_url=telegram_url,
        extra_lines=extra_lines,
    )

    max_retries = 6
    attempts = 0

    while True:
        try:
            if image_path and Path(image_path).exists():
                url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendPhoto"
                with open(image_path, "rb") as f:
                    files = {"photo": f}
                    data = {
                        "chat_id": TG_TARGET_CHAT,
                        "caption": caption,
                        "parse_mode": TG_PARSE_MODE,
                    }
                    r = requests.post(url, data=data, files=files, timeout=30, verify=certifi.where())
            else:
                url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
                payload = {
                    "chat_id": TG_TARGET_CHAT,
                    "text": caption,
                    "parse_mode": TG_PARSE_MODE,
                    "disable_web_page_preview": False,
                }
                r = requests.post(url, json=payload, timeout=30, verify=certifi.where())
        except requests.RequestException as exc:
            attempts += 1
            if attempts > max_retries:
                print(f"Telegram request failed: {exc}")
                return
            time.sleep(2)
            continue

        if r.status_code != 429:
            break

        attempts += 1
        if attempts > max_retries:
            print("Telegram rate limit: retries exhausted.")
            return

        retry_after = 1.0
        try:
            retry_after = float(r.json().get("parameters", {}).get("retry_after", retry_after))
        except Exception:
            pass

        time.sleep(retry_after + 0.1)

    if r.status_code >= 300:
        print(f"Telegram error {r.status_code}: {r.text}")


def send_telegram_media_group(caption: str, image_paths: list[str]) -> None:
    if DRY_RUN:
        print(f"DRY_RUN: media_group {len(image_paths)} items")
        return

    if not TG_BOT_TOKEN or not TG_TARGET_CHAT:
        raise SystemExit("Missing TG_BOT_TOKEN or TG_TARGET_CHAT environment variables.")

    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMediaGroup"
    max_retries = 6
    attempts = 0

    while True:
        files = {}
        media = []
        for idx, path in enumerate(image_paths[:10]):
            key = f"file{idx}"
            files[key] = open(path, "rb")
            item = {"type": "photo", "media": f"attach://{key}"}
            if idx == 0 and caption:
                item["caption"] = caption
                item["parse_mode"] = TG_PARSE_MODE
            media.append(item)

        try:
            r = requests.post(
                url,
                data={"chat_id": TG_TARGET_CHAT, "media": json.dumps(media)},
                files=files,
                timeout=30,
                verify=certifi.where(),
            )
        except requests.RequestException as exc:
            attempts += 1
            if attempts > max_retries:
                print(f"Telegram request failed: {exc}")
                return
            time.sleep(2)
            continue
        finally:
            for f in files.values():
                try:
                    f.close()
                except Exception:
                    pass

        if r.status_code != 429:
            if r.status_code >= 300:
                print(f"Telegram error {r.status_code}: {r.text}")
            break

        attempts += 1
        if attempts > max_retries:
            print("Telegram rate limit: retries exhausted.")
            return

        retry_after = 1.0
        try:
            retry_after = float(r.json().get("parameters", {}).get("retry_after", retry_after))
        except Exception:
            pass

        time.sleep(retry_after + 0.1)


async def collect_media_group(client: TelegramClient, dialog_id: int, grouped_id: int, anchor_id: int) -> list:
    group = []
    async for m in client.iter_messages(dialog_id, min_id=anchor_id - 100, max_id=anchor_id + 100):
        if m.grouped_id == grouped_id:
            group.append(m)
    return sorted(group, key=lambda m: m.id)


async def stream_and_send():
    if API_ID == 0 or not API_HASH:
        raise SystemExit("Missing TG_API_ID or TG_API_HASH environment variables.")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)

    processed = 0
    sent = 0
    sent_state, chat_offsets, sent_hashes = load_sent_state()
    processed_groups = set()

    model = None
    vectorizer = None
    use_ai_filter = USE_AI_FILTER
    if use_ai_filter:
        if MODEL_FILE.exists() and VECTORIZER_FILE.exists():
            model = load(MODEL_FILE)
            vectorizer = load(VECTORIZER_FILE)
        else:
            print("AI filter enabled but model/vectorizer not found. Falling back to rule-based filter.")
            use_ai_filter = False

    conn = init_sent_db()

    send_delay = SEND_DELAY_SECONDS
    if FAST_MODE and SEND_DELAY_SECONDS >= 1.0:
        send_delay = 0.2

    session_name = resolve_session_name()
    session_path = Path(session_name)
    if session_path.suffix != ".session":
        session_path = session_path.with_suffix(".session")
    if not session_path.exists() and not sys.stdin.isatty():
        print(
            "No Telegram session found. Copy your .session file next to the EXE or set TG_SESSION_PATH to the full path."
        )
        return

    async with TelegramClient(session_name, API_ID, API_HASH) as client:
        dialogs = []
        async for dialog in client.iter_dialogs():
            dialogs.append(dialog)

        dialogs.sort(
            key=lambda d: (is_pinned_dialog(d), is_preferred_dialog(d), d.date or datetime.min),
            reverse=True,
        )

        non_preferred_sent = 0

        for dialog in dialogs:
            entity = dialog.entity
            if not isinstance(entity, (Channel, Chat)):
                continue

            chat_name = dialog.name or "unknown"
            if is_blacklisted_dialog(dialog):
                continue
            if is_target_dialog(dialog):
                continue
            if not should_process(chat_name):
                continue

            is_whitelisted = is_whitelisted_dialog(dialog)

            preferred = is_preferred_dialog(dialog)
            if not preferred and PREFERRED_CHATS and non_preferred_sent >= MAX_NON_PREFERRED_TOTAL:
                continue

            chat_folder = MEDIA_DIR / safe_name(chat_name)
            if DOWNLOAD_MEDIA:
                chat_folder.mkdir(parents=True, exist_ok=True)

            offset_id = chat_offsets.get(str(dialog.id))
            iter_kwargs = {"limit": MAX_MESSAGES_PER_CHAT}
            if offset_id is not None:
                iter_kwargs["min_id"] = offset_id

            valid_sent_in_chat = 0

            async for msg in client.iter_messages(dialog.id, **iter_kwargs):
                text = clean_text(msg.message or "")
                processed += 1
                current_offset = chat_offsets.get(str(dialog.id), 0)
                if msg.id > current_offset:
                    chat_offsets[str(dialog.id)] = msg.id

                if msg.grouped_id:
                    state_key = f"{dialog.id}:g:{msg.grouped_id}"
                    if state_key in processed_groups:
                        if MAX_TOTAL_MESSAGES and processed >= MAX_TOTAL_MESSAGES:
                            return
                        continue
                else:
                    state_key = f"{dialog.id}:{msg.id}"
                if state_key in sent_state:
                    if MAX_TOTAL_MESSAGES and processed >= MAX_TOTAL_MESSAGES:
                        return
                    continue

                has_media = bool(msg.media)
                if not has_media:
                    log_rejection(chat_name, dialog.id, msg.id, "no_media")
                    if MAX_TOTAL_MESSAGES and processed >= MAX_TOTAL_MESSAGES:
                        return
                    continue

                is_pinned = is_pinned_dialog(dialog)
                if not (preferred and PREFERRED_RELAX_FILTER) and not is_whitelisted:
                    if not should_send(text, msg.entities, has_media, is_pinned):
                        log_rejection(chat_name, dialog.id, msg.id, "rule_filter")
                        if MAX_TOTAL_MESSAGES and processed >= MAX_TOTAL_MESSAGES:
                            return
                        continue

                media_files = []
                if DOWNLOAD_MEDIA and msg.media:
                    try:
                        if msg.grouped_id:
                            group_msgs = await collect_media_group(client, dialog.id, msg.grouped_id, msg.id)
                        else:
                            group_msgs = [msg]

                        for gm in group_msgs:
                            if not gm.media:
                                continue
                            file_path = await client.download_media(gm, file=chat_folder)
                            if file_path:
                                media_files.append(str(Path(file_path).as_posix()))
                    except FileMigrateError:
                        pass
                    except asyncio.CancelledError:
                        pass
                    except Exception:
                        pass

                extra_lines = []
                if chat_name:
                    extra_lines.append(f"🌐: {chat_name}")
                vision_summary = ""
                if not is_whitelisted and VISION_ENABLED and analyze_images and media_files:
                    vision = analyze_images(media_files)
                    vision_labels = ", ".join(vision.get("labels", []))
                    vision_ocr = vision.get("ocr", "")
                    if vision_labels:
                        vision_summary = f"{vision_summary} {vision_labels}".strip()
                        if VISION_APPEND_TO_CAPTION:
                            extra_lines.append(f"Detected: {vision_labels}")
                    if vision_ocr:
                        vision_summary = f"{vision_summary} {vision_ocr}".strip()
                        if VISION_APPEND_TO_CAPTION:
                            extra_lines.append(f"OCR: {vision_ocr}")

                title = extract_title(text)
                price = extract_price(text)
                supplier_label, supplier_url = extract_supplier(text, msg.entities)
                all_urls = extract_all_urls(text, msg.entities)

                if use_ai_filter and model and vectorizer and not is_whitelisted:
                    model_text = build_text_for_model(text, all_urls, vision_summary)
                    score = float(model.predict_proba(vectorizer.transform([model_text]))[0][1])
                    if SHOW_AI_SCORE:
                        print(f"AI score {score:.3f} | {chat_name} | {msg.id}")
                    if score < PREDICT_THRESHOLD:
                        log_rejection(chat_name, dialog.id, msg.id, f"ai_score<{PREDICT_THRESHOLD}")
                        continue
                telegram_url = build_telegram_message_url(dialog, msg.id)
                item_hash = compute_item_hash(title, price, all_urls)
                landing_url = build_landing_url(item_hash)
                if landing_url:
                    article = ArticleRecord(
                        article_id=item_hash,
                        source=chat_name or "unknown",
                        title=title,
                        price=price,
                        urls=all_urls,
                        image_paths=media_files,
                        chat_id=str(dialog.id),
                        message_id=str(msg.id),
                        telegram_url=telegram_url,
                    )
                    upsert_article(conn, article)
                    push_article_to_hub(article)
                item_type = detect_item_type(text)
                if should_skip_due_to_dup(conn, item_hash):
                    log_rejection(chat_name, dialog.id, msg.id, "dup_window")
                    continue
                if item_hash in sent_hashes:
                    log_rejection(chat_name, dialog.id, msg.id, "dup_hash")
                    continue
                try:
                    if media_files:
                        caption = build_caption(
                            title,
                            price,
                            supplier_label,
                            supplier_url,
                            all_urls,
                            landing_url=landing_url,
                            telegram_url=telegram_url,
                            extra_lines=extra_lines,
                        )
                        send_telegram_media_group(
                            caption,
                            media_files,
                        )
                    else:
                        if msg.media:
                            print(f"Warning: media present but no files downloaded for {dialog.id}:{msg.id}")
                        send_telegram_post(
                            title,
                            price,
                            supplier_label,
                            supplier_url,
                            all_urls,
                            None,
                            landing_url=landing_url,
                            telegram_url=telegram_url,
                            extra_lines=extra_lines,
                        )
                except Exception as exc:
                    print(f"Send error: {exc}")
                    continue
                sent += 1
                sent_state.add(state_key)
                sent_hashes.add(item_hash)
                mark_sent_in_db(conn, item_hash, item_type, dialog.id, msg.id)
                if msg.grouped_id:
                    processed_groups.add(state_key)

                save_sent_state(sent_state, chat_offsets, sent_hashes)

                if sent % FLUSH_EVERY == 0:
                    print(f"Sent {sent} messages (processed {processed}) at {datetime.now().isoformat()}")

                if not preferred:
                    non_preferred_sent += 1

                if send_delay > 0:
                    time.sleep(send_delay)
                valid_sent_in_chat += 1
                if VALID_PER_CHAT and valid_sent_in_chat >= VALID_PER_CHAT:
                    break
                if MAX_TOTAL_MESSAGES and processed >= MAX_TOTAL_MESSAGES:
                    save_sent_state(sent_state, chat_offsets, sent_hashes)
                    conn.close()
                    return

    save_sent_state(sent_state, chat_offsets, sent_hashes)
    conn.close()


if __name__ == "__main__":
    while True:
        try:
            asyncio.run(stream_and_send())
            if not RUN_CONTINUOUS:
                break
            print(f"Cycle complete. Sleeping {CYCLE_SLEEP_SECONDS}s...")
            time.sleep(CYCLE_SLEEP_SECONDS)
        except KeyboardInterrupt:
            raise
        except Exception as exc:
            print(f"Auto-restart after error: {exc}")
            if not AUTO_RESTART:
                raise
            time.sleep(AUTO_RESTART_DELAY)
