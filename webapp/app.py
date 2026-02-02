import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from fastapi import Cookie, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from article_tracking import (
    decode_target_url,
    encode_target_url,
    ensure_tracking_schema,
    get_tracking_db_path,
    record_event,
)

APP_TITLE = os.getenv("APP_TITLE", "AySearch – Buy Hub")
COOKIE_NAME = os.getenv("TRACKING_COOKIE", "ay_uid")

app = FastAPI(title=APP_TITLE)
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

DIST_DIR = Path(__file__).parent / "ui" / "dist"
if DIST_DIR.exists():
    app.mount("/assets", StaticFiles(directory=str(DIST_DIR / "assets")), name="assets")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _open_db() -> sqlite3.Connection:
    conn = sqlite3.connect(get_tracking_db_path())
    ensure_tracking_schema(conn)
    return conn


def _new_user_id() -> str:
    # simple anonymous id
    import secrets

    return secrets.token_urlsafe(16)


def _fetch_article(conn: sqlite3.Connection, article_id: str) -> Optional[dict]:
    row = conn.execute(
        "select article_id, created_at, source, title, price, urls_json, telegram_url from articles where article_id = ?",
        (article_id,),
    ).fetchone()
    if not row:
        return None
    import json

    return {
        "article_id": row[0],
        "created_at": row[1],
        "source": row[2] or "unknown",
        "title": row[3] or "Article",
        "price": row[4],
        "urls": json.loads(row[5] or "[]"),
        "telegram_url": row[6],
    }


def _counts(conn: sqlite3.Connection, article_id: str) -> tuple[int, int]:
    views = conn.execute(
        "select count(1) from click_events where article_id = ? and event_type = 'view'",
        (article_id,),
    ).fetchone()[0]
    clicks = conn.execute(
        "select count(1) from click_events where article_id = ? and event_type = 'click'",
        (article_id,),
    ).fetchone()[0]
    return int(views or 0), int(clicks or 0)


def _more_from_source(conn: sqlite3.Connection, source: str, exclude_id: str, limit: int = 15) -> list[dict]:
    rows = conn.execute(
        """
        select article_id, title, price, created_at
        from articles
        where source = ? and article_id != ?
        order by created_at desc
        limit ?
        """,
        (source, exclude_id, limit),
    ).fetchall()
    return [
        {"article_id": r[0], "title": r[1] or "Article", "price": r[2], "created_at": r[3]}
        for r in rows
    ]


def _derived_links(urls: list[str]) -> list[tuple[str, str]]:
    """Best-effort: build common agent links from a Weidian itemID if present."""
    weidian = None
    item_id = None
    for u in urls:
        try:
            parsed = urlparse(u)
        except Exception:
            continue
        if parsed.netloc.endswith("weidian.com") and "item.html" in parsed.path and "itemID=" in (parsed.query or ""):
            weidian = u
            # very lightweight parsing
            for part in (parsed.query or "").split("&"):
                if part.startswith("itemID="):
                    item_id = part.split("=", 1)[1]
                    break
            if item_id:
                break

    if not weidian or not item_id:
        return []

    loongbuy = f"https://loongbuy.com/product-details?url={weidian}"
    cnfans_ref = os.getenv("CNFANS_REF", "")
    cnfans = f"https://cnfans.com/product?platform=WEIDIAN&id={item_id}" + (f"&ref={cnfans_ref}" if cnfans_ref else "")
    acbuy_u = os.getenv("ACBUY_U", "")
    acbuy = f"https://www.acbuy.com/product?id={item_id}" + (f"&u={acbuy_u}&source=WD" if acbuy_u else "")
    kakobuy_aff = os.getenv("KAKOBUY_AFF", "")
    kakobuy = f"https://www.kakobuy.com/item/details?url={weidian}" + (f"&affcode={kakobuy_aff}" if kakobuy_aff else "")
    oopbuy_inv = os.getenv("OOPBUY_INVITE", "")
    oopbuy = f"https://oopbuy.com/product/2/{item_id}" + (f"?inviteCode={oopbuy_inv}" if oopbuy_inv else "")
    mulebuy_ref = os.getenv("MULEBUY_REF", "")
    mulebuy = f"https://mulebuy.com/product?id={item_id}&platform=WEIDIAN" + (f"&ref={mulebuy_ref}" if mulebuy_ref else "")
    allchinabuy = (
        "https://www.allchinabuy.com/cn/page/buy/?nTag=Home-search&from=search-input&_search=url"
        f"&position=&url={weidian}"
    )

    return [
        ("weidian.com", weidian),
        ("loongbuy.com", loongbuy),
        ("cnfans.com", cnfans),
        ("acbuy.com", acbuy),
        ("kakobuy.com", kakobuy),
        ("oopbuy.com", oopbuy),
        ("mulebuy.com", mulebuy),
        ("allchinabuy.com", allchinabuy),
    ]


def _tracked_links(article_id: str, urls: list[str]) -> list[dict]:
    derived = _derived_links(urls or [])
    base_urls = [(urlparse(u).netloc.replace("www.", "") or "Lien", u) for u in (urls or [])]
    shown = derived or base_urls
    tracked_links = []
    for label, u in shown:
        token = encode_target_url(u)
        tracked_links.append({"label": label, "url": u, "track_url": f"/r/{article_id}?u={token}"})
    return tracked_links


def _render_spa_index() -> Response:
    index_path = DIST_DIR / "index.html"
    if index_path.exists():
        return HTMLResponse(index_path.read_text(encoding="utf-8"))
    return HTMLResponse("SPA not built. Run the frontend dev server.", status_code=200)


@app.get("/{article_id}/choose", response_class=HTMLResponse)
def article_choose(request: Request, article_id: str, ay_uid: Optional[str] = Cookie(default=None, alias=COOKIE_NAME)):
    conn = _open_db()
    article = _fetch_article(conn, article_id)
    if not article:
        return HTMLResponse("Not found", status_code=404)

    resp = _render_spa_index()

    if not ay_uid:
        resp.set_cookie(COOKIE_NAME, _new_user_id(), max_age=60 * 60 * 24 * 365, httponly=True, samesite="lax")
    return resp


@app.get("/api/articles/{article_id}")
def article_data(request: Request, article_id: str, ay_uid: Optional[str] = Cookie(default=None, alias=COOKIE_NAME)):
    conn = _open_db()
    article = _fetch_article(conn, article_id)
    if not article:
        return JSONResponse({"error": "not_found"}, status_code=404)

    uid = ay_uid or _new_user_id()
    record_event(
        conn,
        article_id=article_id,
        event_type="view",
        user_id=uid,
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )

    views, clicks = _counts(conn, article_id)
    links = _tracked_links(article_id, article.get("urls") or [])

    payload = {
        "article": article,
        "links": links,
        "views": views,
        "clicks": clicks,
        "now": _utc_now_iso(),
    }
    resp = JSONResponse(payload)
    if not ay_uid:
        resp.set_cookie(COOKIE_NAME, uid, max_age=60 * 60 * 24 * 365, httponly=True, samesite="lax")
    return resp


@app.get("/api/articles/{article_id}/more")
def article_more(article_id: str):
    conn = _open_db()
    article = _fetch_article(conn, article_id)
    if not article:
        return JSONResponse({"error": "not_found"}, status_code=404)
    more = _more_from_source(conn, article.get("source") or "unknown", article_id)
    return JSONResponse({"items": more})


@app.get("/r/{article_id}")
def tracked_redirect(request: Request, article_id: str, u: str, ay_uid: Optional[str] = Cookie(default=None, alias=COOKIE_NAME)):
    conn = _open_db()
    try:
        target = decode_target_url(u)
    except Exception:
        return HTMLResponse("Bad link", status_code=400)

    uid = ay_uid or _new_user_id()
    record_event(
        conn,
        article_id=article_id,
        event_type="click",
        target_url=target,
        user_id=uid,
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )

    resp = RedirectResponse(target, status_code=302)
    if not ay_uid:
        resp.set_cookie(COOKIE_NAME, uid, max_age=60 * 60 * 24 * 365, httponly=True, samesite="lax")
    return resp
