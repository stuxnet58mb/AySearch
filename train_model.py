import json
import os
from pathlib import Path

from joblib import dump
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report
from sklearn.model_selection import train_test_split

LABELS_FILE = Path(os.getenv("LABELS_FILE", "data/labels.jsonl"))
MODEL_FILE = Path(os.getenv("MODEL_FILE", "data/model.joblib"))
VECTORIZER_FILE = Path(os.getenv("VECTORIZER_FILE", "data/vectorizer.joblib"))


def load_labels() -> list[dict]:
    if not LABELS_FILE.exists():
        raise SystemExit(f"Labels file not found: {LABELS_FILE}")
    rows = []
    with LABELS_FILE.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows


def build_text(row: dict) -> str:
    text = row.get("text", "") or ""
    urls = row.get("urls", []) or []
    return text + " " + " ".join(urls)


def main() -> None:
    rows = load_labels()
    if len(rows) < 10:
        raise SystemExit("Not enough labeled data. Add at least 10 examples.")

    X = [build_text(r) for r in rows]
    y = [int(r.get("label", 0)) for r in rows]

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )

    vectorizer = TfidfVectorizer(max_features=5000, ngram_range=(1, 2))
    X_train_vec = vectorizer.fit_transform(X_train)
    X_test_vec = vectorizer.transform(X_test)

    model = LogisticRegression(max_iter=1000)
    model.fit(X_train_vec, y_train)

    preds = model.predict(X_test_vec)
    print(classification_report(y_test, preds))

    MODEL_FILE.parent.mkdir(parents=True, exist_ok=True)
    dump(model, MODEL_FILE)
    dump(vectorizer, VECTORIZER_FILE)
    print(f"Saved model to {MODEL_FILE}")
    print(f"Saved vectorizer to {VECTORIZER_FILE}")


if __name__ == "__main__":
    main()
