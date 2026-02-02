import asyncio
import json
import os
import re
from datetime import datetime
from pathlib import Path

from telethon import TelegramClient
from telethon.errors import FileMigrateError
from telethon.tl.types import Channel, Chat

API_ID = int(os.getenv("TG_API_ID", "0"))
API_HASH = os.getenv("TG_API_HASH", "")
SESSION_NAME = os.getenv("TG_SESSION", "telegram_export")
TG_TARGET_CHAT = os.getenv("TG_TARGET_CHAT", "").strip()

OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "data"))
OUTPUT_FILE = OUTPUT_DIR / "telegram_export.json"
MEDIA_DIR = OUTPUT_DIR / "media"

MAX_MESSAGES_PER_CHAT = int(os.getenv("MAX_MESSAGES_PER_CHAT", "200"))
DOWNLOAD_MEDIA = os.getenv("DOWNLOAD_MEDIA", "true").lower() in {"1", "true", "yes"}
FLUSH_EVERY = int(os.getenv("FLUSH_EVERY", "200"))
INCLUDE_CHATS = [c.strip() for c in os.getenv("INCLUDE_CHATS", "").split(",") if c.strip()]
EXCLUDE_CHATS = [c.strip() for c in os.getenv("EXCLUDE_CHATS", "").split(",") if c.strip()]


def safe_name(name: str) -> str:
    name = name.strip() or "unknown"
    name = re.sub(r"[^a-zA-Z0-9._-]+", "_", name)
    return name[:80]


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
    if not TG_TARGET_CHAT:
        return False
    identifiers = {item.lower() for item in dialog_identifiers(dialog)}
    return TG_TARGET_CHAT.lower() in identifiers


def should_process(chat_name: str) -> bool:
    if INCLUDE_CHATS and chat_name not in INCLUDE_CHATS:
        return False
    if chat_name in EXCLUDE_CHATS:
        return False
    return True


async def export_messages():
    if API_ID == 0 or not API_HASH:
        raise SystemExit("Missing TG_API_ID or TG_API_HASH environment variables.")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)

    items = []
    processed = 0

    def flush_partial():
        payload = {
            "exported_at": datetime.utcnow().isoformat() + "Z",
            "total": len(items),
            "items": items,
        }
        with OUTPUT_FILE.open("w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

    async with TelegramClient(SESSION_NAME, API_ID, API_HASH) as client:
        async for dialog in client.iter_dialogs():
            entity = dialog.entity
            if not isinstance(entity, (Channel, Chat)):
                continue

            chat_name = dialog.name or "unknown"
            if is_target_dialog(dialog):
                continue
            if not should_process(chat_name):
                continue

            chat_folder = MEDIA_DIR / safe_name(chat_name)
            if DOWNLOAD_MEDIA:
                chat_folder.mkdir(parents=True, exist_ok=True)

            async for msg in client.iter_messages(dialog.id, limit=MAX_MESSAGES_PER_CHAT):
                media_files = []
                if DOWNLOAD_MEDIA and msg.media:
                    try:
                        file_path = await client.download_media(msg.media, file=chat_folder)
                        if file_path:
                            media_files.append(str(Path(file_path).as_posix()))
                    except FileMigrateError:
                        pass
                    except asyncio.CancelledError:
                        pass
                    except Exception:
                        pass

                items.append(
                    {
                        "chat_id": dialog.id,
                        "chat_name": chat_name,
                        "message_id": msg.id,
                        "date": msg.date.isoformat() if msg.date else None,
                        "text": msg.message or "",
                        "media_files": media_files,
                    }
                )
                processed += 1
                if processed % FLUSH_EVERY == 0:
                    print(f"Processed {processed} messages...")
                    flush_partial()
    flush_partial()
    print(f"Exported {len(items)} messages to {OUTPUT_FILE}")
if __name__ == "__main__":
    asyncio.run(export_messages())
