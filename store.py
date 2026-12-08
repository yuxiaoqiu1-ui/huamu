"""File + SQLite storage for the gallery, generated assets and PPT files.

- Gallery metadata lives in the database configured by DATABASE_URL.
- Uploaded/generated media lives under `data/`.
- Writes are serialized; SQLite handles durable metadata storage.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import threading
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import config

DATA_DIR = config.DATA_DIR
GALLERY_DIR = DATA_DIR / "gallery"
GALLERY_IMAGES_DIR = GALLERY_DIR / "images"
GALLERY_VIDEOS_DIR = GALLERY_DIR / "videos"
GALLERY_PPTS_DIR = GALLERY_DIR / "ppts"
GALLERY_POSTERS_DIR = GALLERY_DIR / "posters"
GENERATIONS_DIR = DATA_DIR / "generations"
ASSETS_DIR = DATA_DIR / "assets"
ASSET_VIDEOS_DIR = ASSETS_DIR / "videos"
ASSET_PPTS_DIR = ASSETS_DIR / "ppts"
ASSET_POSTERS_DIR = ASSETS_DIR / "posters"

GALLERY_CATEGORIES = ("展台设计", "室内设计")
GALLERY_MEDIA_TYPES = ("image", "video", "ppt")
ASSET_KINDS = ("image", "video", "ppt")

MAX_UPLOAD_BYTES = 12 * 1024 * 1024
MAX_VIDEO_BYTES = 200 * 1024 * 1024
MAX_PPT_BYTES = 50 * 1024 * 1024

_lock = threading.RLock()

SEED_ITEMS = [
    {
        "id": "seed-1",
        "filename": "seed-booth.webp",
        "title": "绿色未来 · 主展台",
        "category": "展台设计",
        "created_at": "2026-11-18T09:20:00+08:00",
        "created_by": "华慕设计",
    },
    {
        "id": "seed-2",
        "filename": "seed-counter.webp",
        "title": "原木前台 · 花艺与接待",
        "category": "展台设计",
        "created_at": "2026-11-18T09:24:00+08:00",
        "created_by": "华慕设计",
    },
    {
        "id": "seed-3",
        "filename": "seed-podium.webp",
        "title": "中岛陈列 · 可持续产品",
        "category": "展台设计",
        "created_at": "2026-11-18T09:28:00+08:00",
        "created_by": "华慕设计",
    },
    {
        "id": "seed-4",
        "filename": "seed-wall.webp",
        "title": "产品陈列墙 · 木格与绿植",
        "category": "展台设计",
        "created_at": "2026-11-18T09:32:00+08:00",
        "created_by": "华慕设计",
    },
    {
        "id": "seed-5",
        "filename": "seed-lounge.webp",
        "title": "自然洽谈区 · 室内设计",
        "category": "室内设计",
        "created_at": "2026-11-18T09:36:00+08:00",
        "created_by": "华慕设计",
    },
    {
        "id": "seed-6",
        "filename": "seed-light.webp",
        "title": "木构与暖光 · 空间氛围",
        "category": "室内设计",
        "created_at": "2026-11-18T09:40:00+08:00",
        "created_by": "华慕设计",
    },
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_data_dirs() -> None:
    for path in (
        GALLERY_IMAGES_DIR,
        GALLERY_VIDEOS_DIR,
        GALLERY_PPTS_DIR,
        GALLERY_POSTERS_DIR,
        GENERATIONS_DIR,
        ASSET_VIDEOS_DIR,
        ASSET_PPTS_DIR,
        ASSET_POSTERS_DIR,
    ):
        path.mkdir(parents=True, exist_ok=True)


def _connect() -> sqlite3.Connection:
    connection = sqlite3.connect(config.database_path(), timeout=15)
    connection.row_factory = sqlite3.Row
    return connection


def _init_db() -> None:
    ensure_data_dirs()
    with closing(_connect()) as connection:
        with connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS gallery_items (
                    id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    created_by TEXT NOT NULL,
                    generation_count INTEGER NOT NULL DEFAULT 0,
                    media_type TEXT NOT NULL DEFAULT 'image',
                    poster_filename TEXT NOT NULL DEFAULT '',
                    source_asset_id TEXT NOT NULL DEFAULT ''
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(gallery_items)")
            }
            for name, definition in (
                ("generation_count", "INTEGER NOT NULL DEFAULT 0"),
                ("media_type", "TEXT NOT NULL DEFAULT 'image'"),
                ("poster_filename", "TEXT NOT NULL DEFAULT ''"),
                ("source_asset_id", "TEXT NOT NULL DEFAULT ''"),
            ):
                if name not in columns:
                    connection.execute(
                        f"ALTER TABLE gallery_items ADD COLUMN {name} {definition}"
                    )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_gallery_category "
                "ON gallery_items(category)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_gallery_media "
                "ON gallery_items(media_type)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS gallery_likes (
                    item_id TEXT NOT NULL,
                    username TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (item_id, username)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS generated_assets (
                    id TEXT PRIMARY KEY,
                    owner TEXT NOT NULL,
                    owner_display TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    category TEXT NOT NULL,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    filename TEXT NOT NULL DEFAULT '',
                    poster_filename TEXT NOT NULL DEFAULT '',
                    source_generation_id TEXT NOT NULL DEFAULT '',
                    source_image_filename TEXT NOT NULL DEFAULT '',
                    prompt TEXT NOT NULL DEFAULT '',
                    meta TEXT NOT NULL DEFAULT '{}',
                    error TEXT NOT NULL DEFAULT '',
                    gallery_item_id TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_assets_kind "
                "ON generated_assets(kind)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_assets_owner "
                "ON generated_assets(owner)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS client_asset_reads (
                    username TEXT NOT NULL,
                    asset_id TEXT NOT NULL,
                    read_at TEXT NOT NULL,
                    PRIMARY KEY (username, asset_id)
                )
                """
            )


def seed_if_needed() -> None:
    _init_db()
    with _lock, closing(_connect()) as connection:
        marker = connection.execute(
            "SELECT value FROM meta WHERE key = 'seeded'"
        ).fetchone()
        if marker is not None:
            return
        for item in reversed(SEED_ITEMS):
            if not (GALLERY_IMAGES_DIR / item["filename"]).is_file():
                continue
            connection.execute(
                """
                INSERT OR IGNORE INTO gallery_items
                    (id, filename, title, category, created_at, created_by, media_type)
                VALUES (?, ?, ?, ?, ?, ?, 'image')
                """,
                (
                    item["id"],
                    item["filename"],
                    item["title"],
                    item["category"],
                    item["created_at"],
                    item["created_by"],
                ),
            )
        connection.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('seeded', '1')"
        )
        connection.commit()


def load_gallery(username: str | None = None) -> list[dict]:
    _init_db()
    viewer = username or ""
    with closing(_connect()) as connection:
        rows = connection.execute(
            """
            SELECT g.id, g.filename, g.title, g.category, g.created_at, g.created_by,
                   g.media_type, g.poster_filename, g.source_asset_id,
                   COALESCE(g.generation_count, 0) AS generation_count,
                   (SELECT COUNT(*) FROM gallery_likes l WHERE l.item_id = g.id) AS like_count,
                   EXISTS(
                       SELECT 1 FROM gallery_likes l
                       WHERE l.item_id = g.id AND l.username = ?
                   ) AS liked
            FROM gallery_items g
            ORDER BY generation_count DESC, like_count DESC, g.rowid DESC
            """,
            (viewer,),
        ).fetchall()
    items = []
    for rank, row in enumerate(rows, start=1):
        item = dict(row)
        item["liked"] = bool(item["liked"])
        item["rank"] = rank
        items.append(item)
    return items


def get_item(item_id: str, username: str | None = None) -> dict | None:
    for item in load_gallery(username):
        if item.get("id") == item_id:
            return item
    return None


def public_item(item: dict) -> dict:
    filename = item.get("filename", "")
    media_type = item.get("media_type") or "image"
    poster = item.get("poster_filename") or ""
    image_url = ""
    video_url = ""
    ppt_url = ""
    poster_url = ""
    if media_type == "image":
        image_url = f"/media/gallery/{filename}"
    elif media_type == "video":
        video_url = f"/media/gallery/videos/{filename}"
    elif media_type == "ppt":
        ppt_url = f"/media/gallery/ppts/{filename}"
    if poster:
        poster_url = f"/media/gallery/posters/{poster}"
    return {
        "id": item.get("id"),
        "title": item.get("title", ""),
        "category": item.get("category", GALLERY_CATEGORIES[0]),
        "media_type": media_type,
        "created_at": item.get("created_at", ""),
        "created_by": item.get("created_by", ""),
        "image_url": image_url,
        "video_url": video_url,
        "ppt_url": ppt_url,
        "poster_url": poster_url,
        "source_asset_id": item.get("source_asset_id", ""),
        "like_count": int(item.get("like_count") or 0),
        "liked": bool(item.get("liked", False)),
        "generation_count": int(item.get("generation_count") or 0),
        "rank": int(item.get("rank") or 0),
    }


def sniff_image_ext(data: bytes) -> str | None:
    if len(data) < 16:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def sniff_video_ext(data: bytes) -> str | None:
    if len(data) < 16:
        return None
    if data[4:8] == b"ftyp":
        brand = data[8:12]
        if brand in {b"isom", b"iso2", b"mp41", b"mp42", b"avc1", b"dash", b"M4V "}:
            return "mp4"
        return "mp4"
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm"
    return None


def _category(value: str | None) -> str:
    return value if value in GALLERY_CATEGORIES else GALLERY_CATEGORIES[0]


def _title(value: str | None, fallback: str = "未命名作品") -> str:
    return (value or "").strip()[:60] or fallback


def _insert_gallery(
    *,
    item_id: str,
    filename: str,
    title: str,
    category: str,
    created_by: str,
    media_type: str,
    poster_filename: str = "",
    source_asset_id: str = "",
) -> dict:
    created_at = _now()
    with _lock, closing(_connect()) as connection:
        connection.execute(
            """
            INSERT INTO gallery_items
                (id, filename, title, category, created_at, created_by,
                 media_type, poster_filename, source_asset_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item_id,
                filename,
                title,
                category,
                created_at,
                created_by,
                media_type,
                poster_filename,
                source_asset_id,
            ),
        )
        connection.commit()
    return {
        "id": item_id,
        "filename": filename,
        "title": title,
        "category": category,
        "created_at": created_at,
        "created_by": created_by,
        "media_type": media_type,
        "poster_filename": poster_filename,
        "source_asset_id": source_asset_id,
        "like_count": 0,
        "liked": False,
        "generation_count": 0,
        "rank": 0,
    }


def add_gallery_image(
    *,
    title: str,
    category: str,
    data: bytes,
    created_by: str,
) -> dict:
    ext = sniff_image_ext(data)
    if ext is None:
        raise ValueError("unsupported image format")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("image too large")
    if category not in GALLERY_CATEGORIES:
        raise ValueError("unsupported category")

    item_id = uuid.uuid4().hex[:12]
    filename = f"{item_id}.{ext}"
    path = GALLERY_IMAGES_DIR / filename
    path.write_bytes(data)
    try:
        return _insert_gallery(
            item_id=item_id,
            filename=filename,
            title=_title(title),
            category=category,
            created_by=created_by.strip()[:40] or "管理员",
            media_type="image",
        )
    except Exception:
        path.unlink(missing_ok=True)
        raise


def _save_poster(poster_data: bytes | None) -> str:
    if not poster_data:
        return ""
    ext = sniff_image_ext(poster_data)
    if ext is None:
        raise ValueError("unsupported poster format")
    if len(poster_data) > MAX_UPLOAD_BYTES:
        raise ValueError("poster too large")
    name = f"{uuid.uuid4().hex[:12]}.{ext}"
    (GALLERY_POSTERS_DIR / name).write_bytes(poster_data)
    return name


def add_gallery_video(
    *,
    title: str,
    category: str,
    data: bytes,
    poster_data: bytes | None,
    created_by: str,
) -> dict:
    ext = sniff_video_ext(data)
    if ext is None:
        raise ValueError("unsupported video format")
    if len(data) > MAX_VIDEO_BYTES:
        raise ValueError("video too large")
    if category not in GALLERY_CATEGORIES:
        raise ValueError("unsupported category")

    item_id = uuid.uuid4().hex[:12]
    filename = f"{item_id}.{ext}"
    path = GALLERY_VIDEOS_DIR / filename
    path.write_bytes(data)
    poster = ""
    try:
        poster = _save_poster(poster_data)
        return _insert_gallery(
            item_id=item_id,
            filename=filename,
            title=_title(title, "未命名视频"),
            category=category,
            created_by=created_by.strip()[:40] or "管理员",
            media_type="video",
            poster_filename=poster,
        )
    except Exception:
        path.unlink(missing_ok=True)
        if poster:
            (GALLERY_POSTERS_DIR / poster).unlink(missing_ok=True)
        raise


def add_gallery_ppt(
    *,
    title: str,
    category: str,
    data: bytes,
    poster_data: bytes | None,
    created_by: str,
) -> dict:
    if len(data) < 4 or not data.startswith(b"PK\x03\x04"):
        raise ValueError("unsupported ppt format")
    if len(data) > MAX_PPT_BYTES:
        raise ValueError("ppt too large")
    if category not in GALLERY_CATEGORIES:
        raise ValueError("unsupported category")

    item_id = uuid.uuid4().hex[:12]
    filename = f"{item_id}.pptx"
    path = GALLERY_PPTS_DIR / filename
    path.write_bytes(data)
    poster = ""
    try:
        poster = _save_poster(poster_data)
        return _insert_gallery(
            item_id=item_id,
            filename=filename,
            title=_title(title, "未命名 PPT"),
            category=category,
            created_by=created_by.strip()[:40] or "管理员",
            media_type="ppt",
            poster_filename=poster,
        )
    except Exception:
        path.unlink(missing_ok=True)
        if poster:
            (GALLERY_POSTERS_DIR / poster).unlink(missing_ok=True)
        raise


def delete_gallery_item(item_id: str) -> dict | None:
    _init_db()
    with _lock, closing(_connect()) as connection:
        row = connection.execute(
            "SELECT * FROM gallery_items WHERE id = ?", (item_id,)
        ).fetchone()
        if row is None:
            return None
        connection.execute("DELETE FROM gallery_likes WHERE item_id = ?", (item_id,))
        connection.execute(
            "UPDATE generated_assets SET gallery_item_id = '' "
            "WHERE gallery_item_id = ?",
            (item_id,),
        )
        connection.execute("DELETE FROM gallery_items WHERE id = ?", (item_id,))
        connection.commit()
        target = dict(row)

    media_type = target.get("media_type") or "image"
    base = {
        "image": GALLERY_IMAGES_DIR,
        "video": GALLERY_VIDEOS_DIR,
        "ppt": GALLERY_PPTS_DIR,
    }.get(media_type, GALLERY_IMAGES_DIR)
    for folder, name in (
        (base, target.get("filename")),
        (GALLERY_POSTERS_DIR, target.get("poster_filename")),
    ):
        if not name:
            continue
        path = (folder / name).resolve()
        if path.parent == folder.resolve():
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
    return target


def media_path(kind: str, filename: str) -> Path | None:
    bases = {
        "gallery": GALLERY_IMAGES_DIR,
        "gallery_images": GALLERY_IMAGES_DIR,
        "gallery_videos": GALLERY_VIDEOS_DIR,
        "gallery_ppts": GALLERY_PPTS_DIR,
        "gallery_posters": GALLERY_POSTERS_DIR,
        "generations": GENERATIONS_DIR,
        "asset_videos": ASSET_VIDEOS_DIR,
        "asset_ppts": ASSET_PPTS_DIR,
        "asset_posters": ASSET_POSTERS_DIR,
    }
    base = bases.get(kind)
    if base is None or not filename:
        return None
    if Path(filename).name != filename or filename in {".", ".."}:
        return None
    path = (base / filename).resolve()
    if path.parent != base.resolve() or not path.is_file():
        return None
    return path


def toggle_like(item_id: str, username: str) -> tuple[bool, int]:
    _init_db()
    with _lock, closing(_connect()) as connection:
        existing = connection.execute(
            "SELECT 1 FROM gallery_likes WHERE item_id = ? AND username = ?",
            (item_id, username),
        ).fetchone()
        if existing is not None:
            connection.execute(
                "DELETE FROM gallery_likes WHERE item_id = ? AND username = ?",
                (item_id, username),
            )
            liked = False
        else:
            connection.execute(
                "INSERT INTO gallery_likes (item_id, username, created_at) "
                "VALUES (?, ?, ?)",
                (item_id, username, _now()),
            )
            liked = True
        connection.commit()
        count = connection.execute(
            "SELECT COUNT(*) FROM gallery_likes WHERE item_id = ?",
            (item_id,),
        ).fetchone()[0]
    return liked, int(count)


def increment_generation(item_id: str) -> bool:
    _init_db()
    with _lock, closing(_connect()) as connection:
        cursor = connection.execute(
            "UPDATE gallery_items "
            "SET generation_count = COALESCE(generation_count, 0) + 1 "
            "WHERE id = ?",
            (item_id,),
        )
        connection.commit()
        return cursor.rowcount > 0


# ---------------------------------------------------------------------------
# Generated asset registry
# ---------------------------------------------------------------------------

def _asset_row(row: sqlite3.Row) -> dict:
    item = dict(row)
    try:
        item["meta"] = json.loads(item.get("meta") or "{}")
    except (TypeError, ValueError):
        item["meta"] = {}
    return item


def public_asset(asset: dict) -> dict:
    asset_id = asset["id"]
    has_file = bool(asset.get("filename"))
    has_poster = bool(asset.get("poster_filename"))
    return {
        "id": asset_id,
        "owner": asset.get("owner", ""),
        "owner_display": asset.get("owner_display", ""),
        "kind": asset.get("kind", ""),
        "category": asset.get("category", ""),
        "title": asset.get("title", ""),
        "status": asset.get("status", ""),
        "error": asset.get("error", ""),
        "created_at": asset.get("created_at", ""),
        "updated_at": asset.get("updated_at", ""),
        "file_url": f"/api/assets/{asset_id}/file" if has_file else "",
        "download_url": f"/api/assets/{asset_id}/file?download=1" if has_file else "",
        "poster_url": f"/api/assets/{asset_id}/poster" if has_poster else "",
        "gallery_item_id": asset.get("gallery_item_id", ""),
        "published": bool(asset.get("gallery_item_id")),
        "source_generation_id": asset.get("source_generation_id", ""),
        "meta": asset.get("meta") or {},
    }


def create_asset(
    *,
    kind: str,
    owner: str,
    owner_display: str,
    category: str,
    title: str,
    status: str = "processing",
    filename: str = "",
    poster_filename: str = "",
    source_generation_id: str = "",
    source_image_filename: str = "",
    prompt: str = "",
    meta: dict | None = None,
    error: str = "",
) -> dict:
    _init_db()
    asset_id = uuid.uuid4().hex[:12]
    now = _now()
    with _lock, closing(_connect()) as connection:
        connection.execute(
            """
            INSERT INTO generated_assets
                (id, owner, owner_display, kind, category, title, status,
                 filename, poster_filename, source_generation_id,
                 source_image_filename, prompt, meta, error, gallery_item_id,
                 created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?)
            """,
            (
                asset_id,
                owner,
                owner_display,
                kind,
                _category(category),
                _title(title, "未命名生成资产"),
                status,
                filename,
                poster_filename,
                source_generation_id,
                source_image_filename,
                prompt[:4000],
                json.dumps(meta or {}, ensure_ascii=False),
                error,
                now,
                now,
            ),
        )
        connection.commit()
        row = connection.execute(
            "SELECT * FROM generated_assets WHERE id = ?", (asset_id,)
        ).fetchone()
    return _asset_row(row)


def update_asset(asset_id: str, **fields) -> dict | None:
    _init_db()
    allowed = {
        "status", "filename", "poster_filename", "error", "title",
        "category", "meta", "gallery_item_id", "prompt",
    }
    updates = {key: value for key, value in fields.items() if key in allowed}
    if "meta" in updates and not isinstance(updates["meta"], str):
        updates["meta"] = json.dumps(updates["meta"], ensure_ascii=False)
    if not updates:
        return get_asset(asset_id)
    updates["updated_at"] = _now()
    assignments = ", ".join(f"{key} = ?" for key in updates)
    with _lock, closing(_connect()) as connection:
        connection.execute(
            f"UPDATE generated_assets SET {assignments} WHERE id = ?",
            (*updates.values(), asset_id),
        )
        connection.commit()
        row = connection.execute(
            "SELECT * FROM generated_assets WHERE id = ?", (asset_id,)
        ).fetchone()
    return _asset_row(row) if row is not None else None


def get_asset(asset_id: str) -> dict | None:
    _init_db()
    with closing(_connect()) as connection:
        row = connection.execute(
            "SELECT * FROM generated_assets WHERE id = ?", (asset_id,)
        ).fetchone()
    return _asset_row(row) if row is not None else None


def load_assets(owner: str | None = None) -> list[dict]:
    _init_db()
    with closing(_connect()) as connection:
        if owner:
            rows = connection.execute(
                "SELECT * FROM generated_assets WHERE owner = ? "
                "ORDER BY created_at DESC, rowid DESC",
                (owner,),
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT * FROM generated_assets ORDER BY created_at DESC, rowid DESC"
            ).fetchall()
    return [_asset_row(row) for row in rows]


def asset_file_path(asset: dict) -> Path | None:
    filename = asset.get("filename") or ""
    kind = asset.get("kind")
    folder = {
        "image": GENERATIONS_DIR,
        "video": ASSET_VIDEOS_DIR,
        "ppt": ASSET_PPTS_DIR,
    }.get(kind)
    if folder is None or not filename:
        return None
    path = (folder / filename).resolve()
    if path.parent != folder.resolve() or not path.is_file():
        return None
    return path


def asset_poster_path(asset: dict) -> Path | None:
    filename = asset.get("poster_filename") or ""
    if not filename:
        return None
    path = (ASSET_POSTERS_DIR / filename).resolve()
    if path.parent != ASSET_POSTERS_DIR.resolve() or not path.is_file():
        return None
    return path


def record_generated_image(
    record: dict,
    *,
    owner: str | None = None,
    owner_display: str | None = None,
) -> dict:
    _init_db()
    generation_id = str(record.get("id") or "")
    if not generation_id:
        raise ValueError("missing generation id")
    with closing(_connect()) as connection:
        existing = connection.execute(
            "SELECT * FROM generated_assets "
            "WHERE source_generation_id = ? AND kind = 'image'",
            (generation_id,),
        ).fetchone()
    if existing is not None:
        return _asset_row(existing)

    image_url = str(record.get("image_url") or "")
    filename = Path(image_url).name if image_url else ""
    if not filename or not (GENERATIONS_DIR / filename).is_file():
        raise ValueError("generation file missing")
    params = record.get("params") or {}
    category = "室内设计" if params.get("space_type") == "室内设计" else "展台设计"
    owner_value = owner or str(record.get("created_by") or "legacy")
    display = owner_display or str(record.get("created_by") or owner_value)
    title = str(record.get("title") or "生成图片")
    meta = {
        "params": params,
        "engine": record.get("engine", ""),
        "agent_engine": record.get("agent_engine", ""),
        "notice": record.get("notice", ""),
        "reference_title": (record.get("reference") or {}).get("title", ""),
    }
    return create_asset(
        kind="image",
        owner=owner_value,
        owner_display=display,
        category=category,
        title=title,
        status="completed",
        filename=filename,
        source_generation_id=generation_id,
        prompt=str(record.get("prompt") or ""),
        meta=meta,
    )


def backfill_generated_images() -> int:
    _init_db()
    count = 0
    for path in GENERATIONS_DIR.glob("*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not record.get("image_url"):
            continue
        try:
            existing = get_asset_by_generation(record.get("id", ""))
            if existing is not None:
                continue
            record_generated_image(record)
            count += 1
        except (OSError, ValueError):
            continue
    return count


def load_my_products(username: str) -> list[dict]:
    _init_db()
    with closing(_connect()) as connection:
        rows = connection.execute(
            "SELECT * FROM generated_assets "
            "WHERE owner = ? AND status = 'completed' "
            "ORDER BY created_at DESC, rowid DESC",
            (username,),
        ).fetchall()
    return [_asset_row(row) for row in rows]


def unread_product_count(username: str) -> int:
    _init_db()
    with closing(_connect()) as connection:
        count = connection.execute(
            "SELECT COUNT(*) FROM generated_assets a "
            "LEFT JOIN client_asset_reads r "
            "ON r.asset_id = a.id AND r.username = ? "
            "WHERE a.owner = ? AND a.status = 'completed' "
            "AND r.asset_id IS NULL",
            (username, username),
        ).fetchone()[0]
    return int(count)


def mark_asset_read(username: str, asset_id: str) -> None:
    _init_db()
    with _lock, closing(_connect()) as connection:
        connection.execute(
            "INSERT OR IGNORE INTO client_asset_reads (username, asset_id, read_at) "
            "VALUES (?, ?, ?)",
            (username, asset_id, _now()),
        )
        connection.commit()


def mark_products_read(username: str) -> int:
    _init_db()
    marked = 0
    with _lock, closing(_connect()) as connection:
        rows = connection.execute(
            "SELECT id FROM generated_assets "
            "WHERE owner = ? AND status = 'completed'",
            (username,),
        ).fetchall()
        for row in rows:
            cursor = connection.execute(
                "INSERT OR IGNORE INTO client_asset_reads "
                "(username, asset_id, read_at) VALUES (?, ?, ?)",
                (username, row["id"], _now()),
            )
            marked += cursor.rowcount
        connection.commit()
    return marked


def load_selectable_images(username: str, is_admin: bool = False) -> list[dict]:
    _init_db()
    with closing(_connect()) as connection:
        if is_admin:
            rows = connection.execute(
                "SELECT * FROM generated_assets "
                "WHERE kind = 'image' AND status = 'completed' "
                "ORDER BY created_at DESC, rowid DESC"
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT * FROM generated_assets "
                "WHERE kind = 'image' AND status = 'completed' AND owner = ? "
                "ORDER BY created_at DESC, rowid DESC",
                (username,),
            ).fetchall()
    return [_asset_row(row) for row in rows]


def create_uploaded_image_asset(
    *,
    title: str,
    category: str,
    data: bytes,
    owner: str,
    owner_display: str,
) -> dict:
    ext = sniff_image_ext(data)
    if ext is None:
        raise ValueError("unsupported image format")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("image too large")
    if category not in GALLERY_CATEGORIES:
        raise ValueError("unsupported category")
    ensure_data_dirs()
    filename = f"{uuid.uuid4().hex[:12]}.{ext}"
    (GENERATIONS_DIR / filename).write_bytes(data)
    try:
        asset = create_asset(
            kind="image",
            owner=owner,
            owner_display=owner_display,
            category=category,
            title=_title(title, "手动上传图片"),
            status="completed",
            filename=filename,
            meta={
                "source": "upload",
                "params": {
                    "space_type": category,
                    "purpose": "品牌展示",
                    "scale": "中型",
                    "style": "自然原木",
                    "requirements": "",
                },
            },
        )
        mark_asset_read(owner, asset["id"])
        return asset
    except Exception:
        (GENERATIONS_DIR / filename).unlink(missing_ok=True)
        raise


def get_assets_by_generation(generation_id: str) -> list[dict]:
    _init_db()
    with closing(_connect()) as connection:
        rows = connection.execute(
            "SELECT * FROM generated_assets WHERE source_generation_id = ? "
            "ORDER BY created_at DESC",
            (generation_id,),
        ).fetchall()
    return [_asset_row(row) for row in rows]


def get_asset_by_generation(generation_id: str) -> dict | None:
    _init_db()
    with closing(_connect()) as connection:
        row = connection.execute(
            "SELECT * FROM generated_assets "
            "WHERE source_generation_id = ? AND kind = 'image'",
            (generation_id,),
        ).fetchone()
    return _asset_row(row) if row is not None else None


def delete_asset(asset_id: str) -> dict | None:
    """Delete a generated asset, its files and any published gallery copy."""
    asset = get_asset(asset_id)
    if asset is None:
        return None

    if asset.get("kind") == "image":
        with closing(_connect()) as connection:
            busy = connection.execute(
                "SELECT COUNT(*) FROM generated_assets "
                "WHERE source_generation_id = ? AND kind IN ('video','ppt') "
                "AND status = 'processing'",
                (asset.get("source_generation_id", ""),),
            ).fetchone()[0]
        if busy:
            raise ValueError("tasks running")

    gallery_item_id = asset.get("gallery_item_id") or ""
    if gallery_item_id:
        delete_gallery_item(gallery_item_id)

    file_path = asset_file_path(asset)
    poster_path = asset_poster_path(asset)
    if file_path is not None:
        file_path.unlink(missing_ok=True)
    if poster_path is not None:
        with closing(_connect()) as connection:
            shared = connection.execute(
                "SELECT COUNT(*) FROM generated_assets "
                "WHERE poster_filename = ? AND id != ?",
                (asset.get("poster_filename", ""), asset_id),
            ).fetchone()[0]
        if not shared:
            poster_path.unlink(missing_ok=True)

    if asset.get("kind") == "image" and asset.get("source_generation_id"):
        (GENERATIONS_DIR / f"{asset['source_generation_id']}.json").unlink(missing_ok=True)

    with _lock, closing(_connect()) as connection:
        connection.execute("DELETE FROM generated_assets WHERE id = ?", (asset_id,))
        connection.commit()
    return asset


def consume_asset(asset_id: str) -> dict | None:
    """Remove an asset from the generated-assets library while keeping its gallery copy."""
    asset = get_asset(asset_id)
    if asset is None:
        return None
    file_path = asset_file_path(asset)
    poster_path = asset_poster_path(asset)
    if file_path is not None:
        file_path.unlink(missing_ok=True)
    if poster_path is not None:
        with closing(_connect()) as connection:
            shared = connection.execute(
                "SELECT COUNT(*) FROM generated_assets "
                "WHERE poster_filename = ? AND id != ?",
                (asset.get("poster_filename", ""), asset_id),
            ).fetchone()[0]
        if not shared:
            poster_path.unlink(missing_ok=True)
    if asset.get("kind") == "image" and asset.get("source_generation_id"):
        (GENERATIONS_DIR / f"{asset['source_generation_id']}.json").unlink(missing_ok=True)
    with _lock, closing(_connect()) as connection:
        connection.execute("DELETE FROM generated_assets WHERE id = ?", (asset_id,))
        connection.commit()
    return asset


def publish_asset_to_gallery(
    asset_id: str,
    *,
    title: str,
    category: str,
    created_by: str,
) -> tuple[dict, bool]:
    """Copy a completed generated asset into the gallery. Returns (item, already)."""
    asset = get_asset(asset_id)
    if asset is None:
        raise ValueError("asset not found")
    if asset.get("status") != "completed":
        raise ValueError("asset not ready")
    if asset.get("gallery_item_id"):
        item = get_item(asset["gallery_item_id"])
        if item is not None:
            return item, True
        update_asset(asset_id, gallery_item_id="")

    media_type = asset["kind"]
    source = asset_file_path(asset)
    if source is None:
        raise ValueError("asset file missing")
    if category not in GALLERY_CATEGORIES:
        category = asset.get("category", "")
    if category not in GALLERY_CATEGORIES:
        raise ValueError("category required")
    item_id = uuid.uuid4().hex[:12]
    ext = source.suffix.lower() or ".bin"
    target_dir = {
        "image": GALLERY_IMAGES_DIR,
        "video": GALLERY_VIDEOS_DIR,
        "ppt": GALLERY_PPTS_DIR,
    }[media_type]
    filename = f"{item_id}{ext}"
    target = target_dir / filename
    shutil.copyfile(source, target)

    poster_name = ""
    source_poster = asset_poster_path(asset)
    if source_poster is not None:
        poster_name = f"{item_id}{source_poster.suffix.lower() or '.png'}"
        shutil.copyfile(source_poster, GALLERY_POSTERS_DIR / poster_name)

    try:
        item = _insert_gallery(
            item_id=item_id,
            filename=filename,
            title=_title(title or asset.get("title")),
            category=category,
            created_by=created_by.strip()[:40] or "管理员",
            media_type=media_type,
            poster_filename=poster_name,
            source_asset_id=asset_id,
        )
        update_asset(asset_id, gallery_item_id=item_id)
    except Exception:
        target.unlink(missing_ok=True)
        if poster_name:
            (GALLERY_POSTERS_DIR / poster_name).unlink(missing_ok=True)
        raise
    return item, False


def copy_asset_poster(source_asset: dict) -> str:
    """Copy a generated image/poster into the asset poster folder."""
    path = asset_file_path(source_asset)
    if path is None:
        path = asset_poster_path(source_asset)
    if path is None:
        return ""
    ext = path.suffix.lower()
    if ext not in {".png", ".jpg", ".jpeg", ".webp", ".svg"}:
        return ""
    name = f"{uuid.uuid4().hex[:12]}{ext}"
    ensure_data_dirs()
    shutil.copyfile(path, ASSET_POSTERS_DIR / name)
    return name


def load_generation(generation_id: str) -> dict | None:
    if not generation_id or Path(generation_id).name != generation_id:
        return None
    path = GENERATIONS_DIR / f"{generation_id}.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def consume_published_assets() -> int:
    """Remove legacy published assets from the library, keeping gallery copies."""
    removed = 0
    for asset in load_assets():
        if not asset.get("gallery_item_id"):
            continue
        try:
            consume_asset(asset["id"])
            removed += 1
        except OSError:
            continue
    return removed


def save_generation(record: dict, data: bytes, ext: str) -> dict:
    generation_id = record["id"]
    ext = ext.lstrip(".").lower()
    if ext not in {"svg", "png", "jpg", "jpeg", "webp"}:
        raise ValueError("unsupported output format")
    filename = f"{generation_id}.{ext}"
    ensure_data_dirs()
    with _lock:
        (GENERATIONS_DIR / filename).write_bytes(data)
        record["image_url"] = f"/media/generations/{filename}"
        (GENERATIONS_DIR / f"{generation_id}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return record
