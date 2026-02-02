import json
import os
import re
import time
import html
import hashlib
from urllib.parse import urlparse
from pathlib import Path
from typing import Optional

import requests

from article_tracking import ArticleRecord, build_landing_url, open_tracking_db, upsert_article

INPUT_FILE = Path(os.getenv("INPUT_FILE", "data/telegram_export.json"))
TG_BOT_TOKEN = os.getenv("TG_BOT_TOKEN", "")
TG_TARGET_CHAT = os.getenv("TG_TARGET_CHAT", "")
TG_PARSE_MODE = os.getenv("TG_PARSE_MODE", "HTML")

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

SUPPLIER_LINK_REGEX = re.compile(r"\b([A-Za-z0-9]+Buy)\b", re.IGNORECASE)
URL_REGEX = re.compile(r"https?://[^\s)]+", re.IGNORECASE)
TME_REGEX = re.compile(r"https?://(?:t\.me|telegram\.me)/", re.IGNORECASE)
PRICE_REGEX = re.compile(r"(?:price|prix)\s*[:：]?\s*([$€]?)\s*([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)

MIN_KEYWORDS_HIT = int(os.getenv("MIN_KEYWORDS_HIT", "2"))
DRY_RUN = os.getenv("DRY_RUN", "false").lower() in {"1", "true", "yes"}
FORCE_BUY_LINK = os.getenv("FORCE_BUY_LINK", "false").lower() in {"1", "true", "yes"}
HUB_API_URL = os.getenv("HUB_API_URL", "").strip() or os.getenv("PUBLIC_BASE_URL", "").strip()
HUB_API_TOKEN = os.getenv("HUB_API_TOKEN", "").strip()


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

    for raw in text.splitlines():
        line = (raw or "").strip()
        if not line:
            continue
        m = title_regex.match(line)
        if m:
            candidate = m.group(1).strip(" \t-–—")
            if candidate:
                return candidate[:200]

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
    m = PRICE_REGEX.search(text)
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


def build_caption(
    title: str,
    price: Optional[str],
    supplier_label: Optional[str],
    supplier_url: Optional[str],
    all_urls: list[str],
    source: Optional[str] = None,
    landing_url: Optional[str] = None,
    telegram_url: Optional[str] = None,
    max_len: int = 950,
) -> str:
    safe_title = html.escape(title or "Article")
    safe_price = html.escape(price or "N/A")
    lines = [f"<b>{safe_title}</b>", f"💵: {safe_price}"]

    if source:
        lines.append(f"🌐: {html.escape(source)}")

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
        safe_label = html.escape(pretty_link_label(supplier_url))
        safe_url = html.escape(supplier_url, quote=True)
        lines.append("")
        lines.append("Liens:")
        lines.append(f"• <a href=\"{safe_url}\">{safe_label}</a>")
    elif supplier_label:
        lines.append(f"Lien: {html.escape(supplier_label)}")

    caption = "\n".join(lines)
    if len(caption) > max_len:
        caption = caption[:max_len] + "…"
    return caption


def extract_supplier(text: str) -> tuple[Optional[str], Optional[str]]:
    urls = URL_REGEX.findall(text or "")
    for url in urls:
        normalized = normalize_url(url)
        if normalized and not TME_REGEX.search(normalized):
            label = urlparse(normalized).netloc.replace("www.", "")
            return label, normalized

    m = SUPPLIER_LINK_REGEX.search(text or "")
    if not m:
        return None, None
    return m.group(1), None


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


def should_send(item: dict) -> bool:
    text = item.get("text", "")
    if keyword_score(text) < MIN_KEYWORDS_HIT:
        return False
    label, url = extract_supplier(text)
    if not label and not url:
        return False
    return True


def send_telegram_post(
    title: str,
    price: Optional[str],
    supplier_label: Optional[str],
    supplier_url: Optional[str],
    all_urls: list[str],
    image_path: Optional[str],
    source: Optional[str] = None,
    landing_url: Optional[str] = None,
    telegram_url: Optional[str] = None,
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
        source=source,
        landing_url=landing_url,
        telegram_url=telegram_url,
    )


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
        requests.post(url, json=payload, headers=headers, timeout=10)
    except Exception:
        pass


def extract_all_urls(text: str) -> list[str]:
    urls = []
    for raw in URL_REGEX.findall(text or ""):
        normalized = normalize_url(raw)
        if normalized:
            urls.append(normalized)
    # de-dup while preserving order
    seen = set()
    out = []
    for u in urls:
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out

    max_retries = 6
    attempts = 0

    while True:
        if image_path and Path(image_path).exists():
            url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendPhoto"
            with open(image_path, "rb") as f:
                files = {"photo": f}
                data = {
                    "chat_id": TG_TARGET_CHAT,
                    "caption": caption,
                    "parse_mode": TG_PARSE_MODE,
                }
                r = requests.post(url, data=data, files=files, timeout=30)
        else:
            url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
            payload = {
                "chat_id": TG_TARGET_CHAT,
                "text": caption,
                "parse_mode": TG_PARSE_MODE,
                "disable_web_page_preview": True,
            }
            r = requests.post(url, json=payload, timeout=30)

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


def main():
    if not INPUT_FILE.exists():
        raise SystemExit(f"Input file not found: {INPUT_FILE}")

    with INPUT_FILE.open("r", encoding="utf-8") as f:
        data = json.load(f)

    tracking_conn = open_tracking_db()

    items = data.get("items", [])
    for item in items:
        if not should_send(item):
            continue

        text = item.get("text", "")
        title = extract_title(text)
        price = extract_price(text)
        supplier_label, supplier_url = extract_supplier(text)
        all_urls = extract_all_urls(text)
        media_files = item.get("media_files", [])
        image_path = media_files[0] if media_files else None

        source = item.get("chat_name") or str(item.get("chat_id") or "unknown")

        chat_id = item.get("chat_id")
        message_id = item.get("message_id")
        if chat_id is not None and message_id is not None:
            article_id = hashlib.sha1(f"{chat_id}:{message_id}".encode("utf-8")).hexdigest()
        else:
            article_id = hashlib.sha1((title + "|" + (price or "")).encode("utf-8")).hexdigest()

        telegram_url = None
        if chat_id is not None and message_id is not None:
            raw_id = str(chat_id)
            if raw_id.startswith("-100"):
                internal_id = raw_id[4:]
            else:
                internal_id = raw_id.lstrip("-")
            if internal_id:
                telegram_url = f"https://t.me/c/{internal_id}/{message_id}"

        landing_url = build_landing_url(article_id)
        if landing_url:
            article = ArticleRecord(
                article_id=article_id,
                source=source,
                title=title,
                price=price,
                urls=all_urls,
                image_paths=media_files,
                chat_id=str(chat_id) if chat_id is not None else None,
                message_id=str(message_id) if message_id is not None else None,
                telegram_url=telegram_url,
            )
            upsert_article(tracking_conn, article)
            push_article_to_hub(article)

        send_telegram_post(
            title,
            price,
            supplier_label,
            supplier_url,
            all_urls,
            image_path,
            source=source,
            landing_url=landing_url,
            telegram_url=telegram_url,
        )


if __name__ == "__main__":
    main()
