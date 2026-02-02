import json
import os
import re
from pathlib import Path

import streamlit as st

INPUT_FILE = Path(os.getenv("INPUT_FILE", "data/telegram_export.json"))
LABELS_FILE = Path(os.getenv("LABELS_FILE", "data/labels.jsonl"))

URL_REGEX = re.compile(r"https?://[^\s)]+", re.IGNORECASE)
NUMBER_REGEX = re.compile(r"\b\d+(?:[.,]\d+)?\b")


def extract_urls(text: str) -> list[str]:
    urls = URL_REGEX.findall(text or "")
    seen = set()
    unique = []
    for url in urls:
        if url in seen:
            continue
        seen.add(url)
        unique.append(url)
    return unique


def load_items() -> list[dict]:
    if not INPUT_FILE.exists():
        st.error(f"Input file not found: {INPUT_FILE}")
        return []
    with INPUT_FILE.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("items", [])


def load_labels() -> dict[str, dict]:
    labels = {}
    if not LABELS_FILE.exists():
        return labels
    with LABELS_FILE.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            key = f"{entry.get('chat_id')}:{entry.get('message_id')}"
            labels[key] = entry
    return labels


def append_label(item: dict, label: int) -> None:
    LABELS_FILE.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "chat_id": item.get("chat_id"),
        "chat_name": item.get("chat_name"),
        "message_id": item.get("message_id"),
        "date": item.get("date"),
        "text": item.get("text", ""),
        "media_files": item.get("media_files", []),
        "urls": extract_urls(item.get("text", "")),
        "label": int(label),
    }
    with LABELS_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def main() -> None:
    st.set_page_config(page_title="Label Telegram Messages", layout="wide")
    st.title("Label Telegram Messages")

    items = load_items()
    labels = load_labels()

    only_unlabeled = st.sidebar.checkbox("Only unlabeled", value=True)
    require_media = st.sidebar.checkbox("Only with photos", value=True)
    require_number = st.sidebar.checkbox("Only with numbers", value=True)
    require_link = st.sidebar.checkbox("Only with links", value=False)
    start_index = st.sidebar.number_input("Start index", min_value=0, value=0, step=1)
    batch_size = st.sidebar.number_input("Batch size", min_value=5, max_value=200, value=50, step=5)
    auto_positive = st.sidebar.checkbox("Auto-label unmarked as positive", value=True)
    advance_after_save = st.sidebar.checkbox("Advance to next batch", value=True)

    filtered = []
    for item in items:
        key = f"{item.get('chat_id')}:{item.get('message_id')}"
        if only_unlabeled and key in labels:
            continue
        text = item.get("text", "") or ""
        media_files = item.get("media_files", [])
        urls = extract_urls(text)
        if require_media and not media_files:
            continue
        if require_number and not NUMBER_REGEX.search(text):
            continue
        if require_link and not urls:
            continue
        filtered.append(item)

    total = len(filtered)
    if total == 0:
        st.info("No items to label.")
        return

    start = int(start_index)
    end = min(start + int(batch_size), total)

    st.caption(f"Showing {start + 1}–{end} of {total}")

    negative_keys = []
    for idx in range(start, end):
        item = filtered[idx]
        key = f"{item.get('chat_id')}:{item.get('message_id')}"
        st.subheader(f"{idx + 1}. {item.get('chat_name')} | {item.get('message_id')}")

        text = item.get("text", "")
        st.text_area("Message", value=text, height=160, key=f"msg_{key}")

        urls = extract_urls(text)
        if urls:
            st.write("Links:")
            for url in urls:
                st.write(url)

        media_files = item.get("media_files", [])
        if media_files:
            cols = st.columns(3)
            for i, path in enumerate(media_files[:9]):
                if Path(path).exists():
                    cols[i % 3].image(path, use_container_width=True)

        is_negative = st.checkbox("❌ Mark as negative", key=f"neg_{key}")
        if is_negative:
            negative_keys.append(key)
        st.divider()

    if st.button("Save batch", use_container_width=True):
        for idx in range(start, end):
            item = filtered[idx]
            key = f"{item.get('chat_id')}:{item.get('message_id')}"
            if key in labels:
                continue
            if key in negative_keys:
                label = 0
            else:
                if not auto_positive:
                    continue
                label = 1
            append_label(item, label)
        st.success("Batch saved.")
        if advance_after_save:
            st.session_state["start_index"] = end


if __name__ == "__main__":
    main()
