import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional
from urllib.parse import urlparse

INPUT_FILE = Path(os.getenv("INPUT_FILE", "data/telegram_export.json"))
OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "data"))
OUTPUT_TXT = Path(os.getenv("OUTPUT_TXT", OUTPUT_DIR / "suppliers_list.txt"))
OUTPUT_JSON = Path(os.getenv("OUTPUT_JSON", OUTPUT_DIR / "suppliers_list.json"))

MIN_KEYWORDS_HIT = int(os.getenv("MIN_KEYWORDS_HIT", "2"))
INCLUDE_CHATS = [c.strip() for c in os.getenv("INCLUDE_CHATS", "").split(",") if c.strip()]
EXCLUDE_CHATS = [c.strip() for c in os.getenv("EXCLUDE_CHATS", "").split(",") if c.strip()]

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
    "agent",
]

URL_REGEX = re.compile(r"https?://[^\s)]+", re.IGNORECASE)
SUPPLIER_NAME_REGEX = re.compile(r"\b([A-Za-z0-9]+Buy)\b", re.IGNORECASE)


@dataclass(frozen=True)
class SupplierHit:
    supplier_key: str
    supplier_label: str
    link: Optional[str]
    chat_name: str
    message_id: int
    text_snippet: str


def should_process(chat_name: str) -> bool:
    if INCLUDE_CHATS and chat_name not in INCLUDE_CHATS:
        return False
    if chat_name in EXCLUDE_CHATS:
        return False
    return True


def keyword_score(text: str) -> int:
    text_lc = text.lower()
    return sum(1 for k in KEYWORDS if k in text_lc)


def normalize_domain(url: str) -> Optional[str]:
    try:
        parsed = urlparse(url)
        if not parsed.netloc:
            return None
        host = parsed.netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        return host
    except Exception:
        return None


def extract_urls(text: str) -> list[str]:
    return URL_REGEX.findall(text or "")


def extract_supplier_names(text: str) -> list[str]:
    return [m.group(1) for m in SUPPLIER_NAME_REGEX.finditer(text or "")]


def iter_supplier_hits(items: Iterable[dict]) -> Iterable[SupplierHit]:
    for item in items:
        chat_name = item.get("chat_name", "unknown")
        if not should_process(chat_name):
            continue

        text = item.get("text", "") or ""
        if keyword_score(text) < MIN_KEYWORDS_HIT:
            continue

        urls = extract_urls(text)
        names = extract_supplier_names(text)

        text_snippet = " ".join(text.split())[:240]
        message_id = int(item.get("message_id", 0) or 0)

        for url in urls:
            domain = normalize_domain(url)
            if not domain:
                continue
            yield SupplierHit(
                supplier_key=domain,
                supplier_label=domain,
                link=url,
                chat_name=chat_name,
                message_id=message_id,
                text_snippet=text_snippet,
            )

        for name in names:
            key = name.lower()
            yield SupplierHit(
                supplier_key=key,
                supplier_label=name,
                link=None,
                chat_name=chat_name,
                message_id=message_id,
                text_snippet=text_snippet,
            )


def main() -> None:
    if not INPUT_FILE.exists():
        raise SystemExit(f"Input file not found: {INPUT_FILE}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    with INPUT_FILE.open("r", encoding="utf-8") as f:
        data = json.load(f)

    items = data.get("items", [])

    all_hits = list(iter_supplier_hits(items))
    unique = {}
    for hit in all_hits:
        if hit.supplier_key not in unique:
            unique[hit.supplier_key] = hit

    with OUTPUT_TXT.open("w", encoding="utf-8") as f:
        for key in sorted(unique.keys()):
            hit = unique[key]
            line = hit.supplier_label
            if hit.link:
                line += f" | {hit.link}"
            f.write(line + "\n")

    payload = {
        "total_messages_scanned": len(items),
        "total_hits": len(all_hits),
        "unique_suppliers": len(unique),
        "suppliers": [
            {
                "supplier_key": hit.supplier_key,
                "supplier_label": hit.supplier_label,
                "link": hit.link,
                "chat_name": hit.chat_name,
                "message_id": hit.message_id,
                "text_snippet": hit.text_snippet,
            }
            for hit in unique.values()
        ],
        "occurrences": [
            {
                "supplier_key": hit.supplier_key,
                "supplier_label": hit.supplier_label,
                "link": hit.link,
                "chat_name": hit.chat_name,
                "message_id": hit.message_id,
                "text_snippet": hit.text_snippet,
            }
            for hit in all_hits
        ],
    }

    with OUTPUT_JSON.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"Suppliers list written to {OUTPUT_TXT}")
    print(f"Details written to {OUTPUT_JSON}")


if __name__ == "__main__":
    main()
