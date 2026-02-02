import json
import os
from pathlib import Path

from joblib import load

INPUT_FILE = Path(os.getenv("INPUT_FILE", "data/telegram_export.json"))
MODEL_FILE = Path(os.getenv("MODEL_FILE", "data/model.joblib"))
VECTORIZER_FILE = Path(os.getenv("VECTORIZER_FILE", "data/vectorizer.joblib"))
OUTPUT_FILE = Path(os.getenv("OUTPUT_FILE", "data/predicted_positive.json"))
THRESHOLD = float(os.getenv("PREDICT_THRESHOLD", "0.6"))


def build_text(item: dict) -> str:
    text = item.get("text", "") or ""
    return text


def main() -> None:
    if not INPUT_FILE.exists():
        raise SystemExit(f"Input file not found: {INPUT_FILE}")
    if not MODEL_FILE.exists() or not VECTORIZER_FILE.exists():
        raise SystemExit("Model or vectorizer not found. Train the model first.")

    with INPUT_FILE.open("r", encoding="utf-8") as f:
        data = json.load(f)

    items = data.get("items", [])
    model = load(MODEL_FILE)
    vectorizer = load(VECTORIZER_FILE)

    positives = []
    for item in items:
        text = build_text(item)
        vec = vectorizer.transform([text])
        score = float(model.predict_proba(vec)[0][1])
        if score >= THRESHOLD:
            positives.append({"score": score, **item})

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_FILE.open("w", encoding="utf-8") as f:
        json.dump({"total": len(positives), "items": positives}, f, ensure_ascii=False, indent=2)

    print(f"Saved {len(positives)} positives to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
