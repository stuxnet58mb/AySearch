import os
from functools import lru_cache
from typing import Iterable

from PIL import Image


def _env_flag(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).lower() in {"1", "true", "yes"}


def _normalize_text(text: str, max_len: int = 200) -> str:
    cleaned = " ".join((text or "").split())
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1] + "…"
    return cleaned


@lru_cache(maxsize=1)
def _load_zero_shot_pipeline():
    try:
        import torch
        from transformers import pipeline
    except Exception:
        return None

    model_name = os.getenv("VISION_MODEL", "openai/clip-vit-base-patch32")
    device = 0 if torch.cuda.is_available() else -1
    try:
        return pipeline("zero-shot-image-classification", model=model_name, device=device)
    except Exception:
        return None


def _run_ocr(image: Image.Image) -> str:
    try:
        import pytesseract
    except Exception:
        return ""

    tesseract_cmd = os.getenv("TESSERACT_CMD", "").strip()
    if tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd

    try:
        return pytesseract.image_to_string(image)
    except Exception:
        return ""


def _unique_ordered(items: Iterable[str]) -> list[str]:
    seen = set()
    out = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def analyze_images(image_paths: list[str]) -> dict:
    result = {"labels": [], "ocr": ""}
    if not image_paths:
        return result

    use_ocr = _env_flag("VISION_USE_OCR", True)
    use_cls = _env_flag("VISION_USE_CLASSIFICATION", True)
    max_images = int(os.getenv("VISION_MAX_IMAGES", "1"))
    label_candidates = [
        c.strip()
        for c in os.getenv(
            "VISION_LABELS",
            "t-shirt,hoodie,pants,jeans,jacket,coat,shoes,sneakers,bag,accessory,hat,cap",
        ).split(",")
        if c.strip()
    ]
    min_score = float(os.getenv("VISION_MIN_SCORE", "0.25"))
    max_labels = int(os.getenv("VISION_MAX_LABELS", "3"))

    labels: list[str] = []
    ocr_texts: list[str] = []

    if use_cls and label_candidates:
        pipeline_obj = _load_zero_shot_pipeline()
    else:
        pipeline_obj = None

    for path in image_paths[:max_images]:
        try:
            image = Image.open(path).convert("RGB")
        except Exception:
            continue

        if pipeline_obj:
            try:
                outputs = pipeline_obj(image, candidate_labels=label_candidates)
                scored = [
                    o for o in outputs if o.get("score", 0) >= min_score and o.get("label")
                ]
                for item in scored[:max_labels]:
                    labels.append(item["label"])
            except Exception:
                pass

        if use_ocr:
            text = _normalize_text(_run_ocr(image))
            if text:
                ocr_texts.append(text)

    result["labels"] = _unique_ordered(labels)[:max_labels]
    result["ocr"] = _normalize_text(" ".join(ocr_texts))
    return result
