"""华慕 AI 设计中心

FastAPI app for the booth login, the design gallery, the LangGraph text-to-image
agent, and the upcoming video / PPT modules.

Run with:

    .venv/bin/uvicorn main:app --reload
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, File, Form, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

import auth
import config
import models_config
import store
from agents import ppt_agent
from agents import text_to_image as tti
from agents import video_agent

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
TEMPLATE_DIR = BASE_DIR / "templates"

APP_NAME = config.APP_NAME
QUICK_LOGIN_ENABLED = config.QUICK_LOGIN_ENABLED

store.ensure_data_dirs()
store.seed_if_needed()
try:
    store.backfill_generated_images()
    legacy_removed = store.consume_published_assets()
    if legacy_removed:
        print(f"[assets] removed {legacy_removed} already-published legacy assets")
except Exception as error:
    print(f"[assets] backfill failed: {error}")

if QUICK_LOGIN_ENABLED:
    print("[华慕国际] 一键登录已开启（QUICK_LOGIN=1），仅用于演示环境。")

app = FastAPI(
    title=f"{APP_NAME} · AI 设计中心",
    version="2.0.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _is_https(request: Request) -> bool:
    if config.TRUST_PROXY:
        forwarded = request.headers.get("x-forwarded-proto", "")
        if forwarded:
            return forwarded.split(",")[0].strip().lower() == "https"
    return request.url.scheme == "https"


def _client_ip(request: Request) -> str:
    if config.TRUST_PROXY:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _iso(timestamp: int | float) -> str:
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()


def _session_user(request: Request) -> dict | None:
    payload = auth.decode_token(request.cookies.get(auth.SESSION_COOKIE))
    if payload is None:
        return None
    user = auth.get_user(payload["sub"])
    if user is None:
        return None
    return {
        **user,
        "issued_at": _iso(payload["iat"]),
        "expires_at": _iso(payload["exp"]),
    }


def _error(status_code: int, detail: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"detail": detail},
        headers={"Cache-Control": "no-store"},
    )


def _page(name: str) -> FileResponse:
    return FileResponse(
        TEMPLATE_DIR / name,
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


def _login_response(request: Request, user: dict[str, str], remember: bool):
    ttl = auth.REMEMBER_TTL if remember else auth.DEFAULT_TTL
    token = auth.issue_token(user["username"], ttl)
    response = JSONResponse(
        content={
            "ok": True,
            "user": user,
            "expires_in": ttl,
            "redirect": "/dashboard",
        },
        headers={"Cache-Control": "no-store"},
    )
    response.set_cookie(
        key=auth.SESSION_COOKIE,
        value=token,
        max_age=ttl if remember else None,
        httponly=True,
        secure=_is_https(request),
        samesite="lax",
        path="/",
    )
    return response


class LoginPayload(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=6, max_length=128)
    remember: bool = False

    @field_validator("username")
    @classmethod
    def _strip_username(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("账号至少需要 2 个字符")
        return value


class VideoGenerationPayload(BaseModel):
    generation_id: str = Field(default="", max_length=64)
    image_asset_id: str = Field(default="", max_length=64)


class PptGenerationPayload(BaseModel):
    image_asset_id: str = Field(min_length=6, max_length=64)


class PublishAssetPayload(BaseModel):
    title: str = Field(default="", max_length=60)


class AssetIdsPayload(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=100)


class BatchPublishPayload(AssetIdsPayload):
    pass


class TextToImagePayload(BaseModel):
    reference_id: str | None = Field(default=None, max_length=64)
    space_type: str = Field(default="展台设计", max_length=20)
    purpose: str = Field(default="品牌展示", max_length=20)
    area: float | None = Field(default=None, ge=0, le=100000)
    scale: str = Field(default="中型", max_length=20)
    dimensions: str = Field(default="", max_length=80)
    ceiling: str = Field(default="", max_length=40)
    obstructions: str = Field(default="", max_length=200)
    style: str = Field(default="自然原木", max_length=20)
    requirements: str = Field(default="", max_length=1200)

    @field_validator("space_type")
    @classmethod
    def _space_type(cls, value: str) -> str:
        value = value.strip()
        if value not in {"展台设计", "室内设计"}:
            raise ValueError("空间类型无效")
        return value

    @field_validator("style")
    @classmethod
    def _style(cls, value: str) -> str:
        value = value.strip()
        if value not in tti.STYLE_PALETTES:
            raise ValueError("设计风格无效")
        return value


# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------

CSP = (
    "default-src 'self'; "
    "img-src 'self' data:; "
    "media-src 'self'; "
    "style-src 'self'; "
    "script-src 'self'; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "base-uri 'none'; "
    "form-action 'self'; "
    "object-src 'none'; "
    "frame-ancestors 'none'"
)


@app.middleware("http")
async def harden_response(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
    )
    response.headers.setdefault("Content-Security-Policy", CSP)
    if _is_https(request):
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )

    path = request.url.path
    page_paths = {
        "/",
        "/login",
        "/dashboard",
        "/text-to-image",
        "/image-to-video",
        "/ppt",
    }
    if path.startswith("/api/") or path in page_paths:
        response.headers.setdefault("Cache-Control", "no-store")
    elif path.startswith("/static/images/"):
        response.headers.setdefault("Cache-Control", "public, max-age=604800")
    return response


def _walkthrough_prompt(category: str) -> str:
    place = "展台" if category == "展台设计" else "室内空间"
    return (
        f"以第一视角在{place}内部缓慢向前移动并环绕一周，镜头稳定，展示入口、主通道、"
        "中岛陈列、材质细节、灯光氛围与洽谈/停留区域；空间结构保持与参考图一致，"
        "真实摄影质感，自然光与暖色灯带，画面干净，无人物，无文字，无水印，无 logo。"
    )


def _asset_source_image(asset: dict) -> Path | None:
    source_id = (asset.get("meta") or {}).get("source_asset_id") or ""
    source = store.get_asset(source_id) if source_id else None
    if source is None:
        source = store.get_asset_by_generation(asset.get("source_generation_id", ""))
    return store.asset_file_path(source) if source else None


def _resolve_source_image(payload, user: dict) -> tuple[dict | None, str]:
    if payload.image_asset_id:
        asset = store.get_asset(payload.image_asset_id)
    elif payload.generation_id:
        asset = store.get_asset_by_generation(payload.generation_id)
    else:
        return None, "请选择一张图片。"
    if asset is None or asset.get("kind") != "image" or asset.get("status") != "completed":
        return None, "图片不存在或尚未生成完成。"
    if user["role"] != "admin" and asset.get("owner") != user["username"]:
        return None, "只能使用自己的图片。"
    return asset, ""


def _run_ppt_job(asset_id: str) -> None:
    asset = store.get_asset(asset_id)
    if asset is None:
        return
    output = store.ASSET_PPTS_DIR / f"{asset_id}.pptx"
    try:
        ppt_agent.generate_ppt(asset, _asset_source_image(asset), output)
        store.update_asset(
            asset_id,
            status="completed",
            filename=output.name,
            error="",
        )
    except Exception as error:
        print(f"[ppt] {asset_id}: {error}")
        store.update_asset(asset_id, status="failed", error=str(error)[:300])


def _run_video_job(asset_id: str) -> None:
    asset = store.get_asset(asset_id)
    if asset is None:
        return
    try:
        source = _asset_source_image(asset)
        params = (asset.get("meta") or {}).get("params") or {}
        data, ext, engine = video_agent.generate_video(source, params, asset["category"])
        filename = f"{asset_id}.{ext.lstrip('.')}"
        path = store.ASSET_VIDEOS_DIR / filename
        path.write_bytes(data)
        store.update_asset(
            asset_id,
            status="completed",
            filename=filename,
            error="",
            meta={**(asset.get("meta") or {}), "engine": engine},
        )
    except Exception as error:
        print(f"[video] {asset_id}: {error}")
        store.update_asset(asset_id, status="failed", error=str(error)[:300])


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

@app.get("/", include_in_schema=False)
async def index(request: Request):
    target = "/dashboard" if _session_user(request) else "/login"
    return RedirectResponse(target, status_code=307)


@app.get("/login", include_in_schema=False)
async def login_page(request: Request):
    if _session_user(request):
        return RedirectResponse("/dashboard", status_code=303)
    return _page("login.html")


@app.get("/dashboard", include_in_schema=False)
@app.get("/text-to-image", include_in_schema=False)
@app.get("/image-to-video", include_in_schema=False)
@app.get("/ppt", include_in_schema=False)
async def workspace_page(request: Request):
    if not _session_user(request):
        return RedirectResponse("/login", status_code=303)
    return _page("app.html")


@app.get("/my-products", include_in_schema=False)
async def my_products_page(request: Request):
    user = _session_user(request)
    if user is None:
        return RedirectResponse("/login", status_code=303)
    if user["role"] == "admin":
        return RedirectResponse("/assets", status_code=303)
    return _page("app.html")


@app.get("/assets", include_in_schema=False)
async def assets_page(request: Request):
    user = _session_user(request)
    if user is None:
        return RedirectResponse("/login", status_code=303)
    if user["role"] != "admin":
        return RedirectResponse("/dashboard", status_code=303)
    return _page("app.html")


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return RedirectResponse("/static/favicon.svg", status_code=307)


# ---------------------------------------------------------------------------
# Authentication API
# ---------------------------------------------------------------------------

@app.get("/api/config")
async def api_config():
    llm = models_config.llm_config()
    image = models_config.image_config()
    video = models_config.video_config()
    return JSONResponse(
        content={
            "quick_login": QUICK_LOGIN_ENABLED,
            "models": {
                "llm": {
                    "label": llm.label,
                    "model": llm.model,
                    "enabled": llm.enabled,
                },
                "image": {
                    "label": image.label,
                    "model": image.model,
                    "enabled": image.enabled,
                },
                "video": {
                    "label": video.label,
                    "model": video.model,
                    "enabled": video.enabled,
                },
            },
        },
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/quick-login")
async def quick_login(request: Request):
    if not QUICK_LOGIN_ENABLED:
        return _error(403, "一键登录未开启，请使用账号密码登录。")
    user = auth.primary_user()
    if user is None:
        return _error(403, "暂无可用的登录账号。")
    return _login_response(request, user, True)


@app.post("/api/login")
async def login(payload: LoginPayload, request: Request):
    throttle_key = f"{_client_ip(request)}|{payload.username.lower()}"
    wait = auth.THROTTLE.retry_after(throttle_key)
    if wait:
        return JSONResponse(
            status_code=429,
            content={
                "detail": f"尝试次数过多，请在 {wait} 秒后重试。",
                "retry_after": wait,
            },
            headers={"Retry-After": str(wait), "Cache-Control": "no-store"},
        )

    user = auth.authenticate(payload.username, payload.password)
    if user is None:
        auth.THROTTLE.record_failure(throttle_key)
        return _error(401, "账号或密码不正确。")

    auth.THROTTLE.clear(throttle_key)
    return _login_response(request, user, payload.remember)


@app.get("/api/me")
async def me(request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "登录状态已失效，请重新登录。")
    return JSONResponse(
        content={"user": user},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/logout")
async def logout(request: Request):
    response = JSONResponse(
        content={"ok": True}, headers={"Cache-Control": "no-store"}
    )
    response.delete_cookie(
        auth.SESSION_COOKIE,
        path="/",
        httponly=True,
        secure=_is_https(request),
        samesite="lax",
    )
    return response


# ---------------------------------------------------------------------------
# Gallery API
# ---------------------------------------------------------------------------

@app.get("/api/gallery")
async def gallery_list(request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    items = [store.public_item(item) for item in store.load_gallery(user["username"])]
    return JSONResponse(
        content={"items": items, "is_admin": user["role"] == "admin"},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/gallery/{item_id}")
async def gallery_item(item_id: str, request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    item = store.get_item(item_id, user["username"])
    if item is None:
        return _error(404, "作品不存在。")
    return JSONResponse(
        content={"item": store.public_item(item)},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/gallery")
async def gallery_upload(
    request: Request,
    title: str = Query(default="", max_length=60),
    category: str = Query(default="展台设计", max_length=20),
):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    if user["role"] != "admin":
        return _error(403, "仅管理员可以上传作品。")

    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > store.MAX_UPLOAD_BYTES:
                return _error(413, "图片不能超过 12 MB。")
        except ValueError:
            return _error(400, "请求大小无效。")

    data = await request.body()
    if not data:
        return _error(400, "请选择要上传的图片。")
    if len(data) > store.MAX_UPLOAD_BYTES:
        return _error(413, "图片不能超过 12 MB。")
    if category not in store.GALLERY_CATEGORIES:
        return _error(422, "作品分类无效。")

    try:
        item = store.add_gallery_image(
            title=title,
            category=category,
            data=data,
            created_by=user.get("display_name") or user["username"],
        )
    except ValueError as error:
        message = str(error)
        if "format" in message:
            return _error(415, "仅支持 JPG、PNG、WebP 图片。")
        if "large" in message:
            return _error(413, "图片不能超过 12 MB。")
        return _error(400, "图片保存失败。")

    return JSONResponse(
        status_code=201,
        content={"ok": True, "item": store.public_item(item)},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/gallery/batch")
async def gallery_upload_batch(
    request: Request,
    files: list[UploadFile] = File(...),
    titles: str = Form("[]"),
    categories: str = Form("[]"),
    default_category: str = Form("展台设计"),
):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    if user["role"] != "admin":
        return _error(403, "仅管理员可以上传作品。")
    if len(files) > 20:
        return _error(400, "一次最多上传 20 张图片。")

    try:
        title_values = json.loads(titles)
    except (TypeError, ValueError):
        title_values = []
    try:
        category_values = json.loads(categories)
    except (TypeError, ValueError):
        category_values = []
    if not isinstance(title_values, list):
        title_values = []
    if not isinstance(category_values, list):
        category_values = []
    if default_category not in store.GALLERY_CATEGORIES:
        default_category = store.GALLERY_CATEGORIES[0]

    uploaded: list[dict] = []
    errors: list[dict] = []

    for index, upload in enumerate(files):
        filename = (upload.filename or f"image-{index + 1}").strip()
        fallback_title = Path(filename).stem[:60] or "未命名作品"
        title = (
            str(title_values[index]).strip()[:60]
            if index < len(title_values) and title_values[index] is not None
            else fallback_title
        )
        title = title or fallback_title
        category = (
            category_values[index]
            if index < len(category_values)
            and category_values[index] in store.GALLERY_CATEGORIES
            else default_category
        )

        try:
            data = await upload.read()
            if not data:
                raise ValueError("empty file")
            if len(data) > store.MAX_UPLOAD_BYTES:
                raise ValueError("image too large")
            item = store.add_gallery_image(
                title=title,
                category=category,
                data=data,
                created_by=user.get("display_name") or user["username"],
            )
            uploaded.append(store.public_item(item))
        except ValueError as error:
            message = str(error)
            if "format" in message:
                detail = "仅支持 JPG、PNG、WebP 图片。"
            elif "large" in message:
                detail = "图片不能超过 12 MB。"
            elif "empty" in message:
                detail = "图片内容为空。"
            else:
                detail = "图片保存失败。"
            errors.append({"index": index, "filename": filename, "error": detail})
        except OSError:
            errors.append({"index": index, "filename": filename, "error": "图片保存失败。"})
        finally:
            await upload.close()

    return JSONResponse(
        content={"ok": True, "items": uploaded, "errors": errors},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/gallery/video")
async def gallery_upload_video(
    request: Request,
    file: UploadFile = File(...),
    poster: UploadFile | None = File(default=None),
    title: str = Form(default=""),
    category: str = Form(default=""),
):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    if user["role"] != "admin":
        return _error(403, "仅管理员可以上传视频。")
    if category not in store.GALLERY_CATEGORIES:
        return _error(422, "作品分类无效。")
    data = await file.read()
    poster_data = await poster.read() if poster is not None else None
    await file.close()
    if poster is not None:
        await poster.close()
    if not data:
        return _error(400, "请选择视频文件。")
    if len(data) > store.MAX_VIDEO_BYTES:
        return _error(413, "视频不能超过 200 MB。")
    try:
        item = store.add_gallery_video(
            title=title,
            category=category,
            data=data,
            poster_data=poster_data,
            created_by=user.get("display_name") or user["username"],
        )
    except ValueError as error:
        message = str(error)
        if "format" in message:
            return _error(415, "仅支持 MP4 / WebM 视频。")
        if "large" in message:
            return _error(413, "视频不能超过 200 MB。")
        if "poster" in message:
            return _error(415, "视频封面仅支持 JPG、PNG、WebP。")
        return _error(400, "视频保存失败。")
    return JSONResponse(
        status_code=201,
        content={"ok": True, "item": store.public_item(item)},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/gallery/ppt")
async def gallery_upload_ppt(
    request: Request,
    file: UploadFile = File(...),
    poster: UploadFile | None = File(default=None),
    title: str = Form(default=""),
    category: str = Form(default=""),
):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    if user["role"] != "admin":
        return _error(403, "仅管理员可以上传 PPT。")
    if category not in store.GALLERY_CATEGORIES:
        return _error(422, "作品分类无效。")
    data = await file.read()
    poster_data = await poster.read() if poster is not None else None
    await file.close()
    if poster is not None:
        await poster.close()
    if not data:
        return _error(400, "请选择 PPT 文件。")
    if len(data) > store.MAX_PPT_BYTES:
        return _error(413, "PPT 不能超过 50 MB。")
    try:
        item = store.add_gallery_ppt(
            title=title,
            category=category,
            data=data,
            poster_data=poster_data,
            created_by=user.get("display_name") or user["username"],
        )
    except ValueError as error:
        message = str(error)
        if "format" in message:
            return _error(415, "仅支持 .pptx 文件。")
        if "large" in message:
            return _error(413, "PPT 不能超过 50 MB。")
        if "poster" in message:
            return _error(415, "PPT 封面仅支持 JPG、PNG、WebP。")
        return _error(400, "PPT 保存失败。")
    return JSONResponse(
        status_code=201,
        content={"ok": True, "item": store.public_item(item)},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/gallery/{item_id}/like")
async def gallery_like(item_id: str, request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    item = store.get_item(item_id, user["username"])
    if item is None:
        return _error(404, "作品不存在。")

    liked, like_count = store.toggle_like(item_id, user["username"])
    items = [
        store.public_item(entry)
        for entry in store.load_gallery(user["username"])
    ]
    return JSONResponse(
        content={
            "ok": True,
            "liked": liked,
            "like_count": like_count,
            "items": items,
            "is_admin": user["role"] == "admin",
        },
        headers={"Cache-Control": "no-store"},
    )


@app.delete("/api/gallery/{item_id}")
async def gallery_delete(item_id: str, request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    if user["role"] != "admin":
        return _error(403, "仅管理员可以删除作品。")
    removed = store.delete_gallery_item(item_id)
    if removed is None:
        return _error(404, "作品不存在。")
    return JSONResponse(
        content={"ok": True}, headers={"Cache-Control": "no-store"}
    )


@app.get("/media/gallery/{filename}")
async def gallery_media(filename: str, request: Request):
    if _session_user(request) is None:
        return _error(401, "请先登录。")
    path = store.media_path("gallery", filename)
    if path is None:
        return _error(404, "图片不存在。")
    return FileResponse(
        path,
        headers={"Cache-Control": "private, max-age=86400"},
    )


# ---------------------------------------------------------------------------
# Client "my products"
# ---------------------------------------------------------------------------

@app.get("/api/my-products")
async def my_products(request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    items = [
        store.public_asset(asset)
        for asset in store.load_my_products(user["username"])
    ]
    return JSONResponse(
        content={
            "items": items,
            "unread": store.unread_product_count(user["username"]),
        },
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/my-products/unread")
async def my_products_unread(request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    return JSONResponse(
        content={"count": store.unread_product_count(user["username"])},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/my-products/read")
async def my_products_read(request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    store.mark_products_read(user["username"])
    return JSONResponse(
        content={"ok": True, "count": 0},
        headers={"Cache-Control": "no-store"},
    )


# ---------------------------------------------------------------------------
# Generated asset API / admin asset center
# ---------------------------------------------------------------------------

def _visible_asset(asset: dict | None, user: dict) -> bool:
    if asset is None:
        return False
    return user["role"] == "admin" or asset.get("owner") == user["username"]


def _asset_media_type(path: Path) -> str:
    suffix = path.suffix.lower()
    return {
        ".svg": "image/svg+xml",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".mp4": "video/mp4",
        ".webm": "video/webm",
        ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    }.get(suffix, "application/octet-stream")


@app.get("/api/assets")
async def asset_list(request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    if user["role"] != "admin":
        return _error(403, "仅管理员可以查看生成资产。")
    items = [store.public_asset(asset) for asset in store.load_assets()]
    return JSONResponse(
        content={"items": items, "is_admin": True},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/assets/{asset_id}")
async def asset_detail(asset_id: str, request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    asset = store.get_asset(asset_id)
    if not _visible_asset(asset, user):
        return _error(404, "生成资产不存在。")
    return JSONResponse(
        content={"asset": store.public_asset(asset)},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/assets/{asset_id}/file")
async def asset_file(asset_id: str, request: Request, download: bool = Query(False)):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    asset = store.get_asset(asset_id)
    if not _visible_asset(asset, user):
        return _error(404, "生成资产不存在。")
    path = store.asset_file_path(asset)
    if path is None:
        return _error(404, "文件不存在。")
    filename = f"huamu-{asset_id}{path.suffix.lower()}"
    headers = {"Cache-Control": "private, max-age=3600"}
    if download or asset.get("kind") == "ppt":
        headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    return FileResponse(
        path,
        media_type=_asset_media_type(path),
        headers=headers,
    )


@app.get("/api/assets/{asset_id}/poster")
async def asset_poster(asset_id: str, request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    asset = store.get_asset(asset_id)
    if not _visible_asset(asset, user):
        return _error(404, "生成资产不存在。")
    path = store.asset_poster_path(asset)
    if path is None:
        return _error(404, "封面不存在。")
    return FileResponse(
        path,
        media_type=_asset_media_type(path),
        headers={"Cache-Control": "private, max-age=86400"},
    )


@app.delete("/api/assets/{asset_id}")
async def asset_delete(asset_id: str, request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    if user["role"] != "admin":
        return _error(403, "仅管理员可以删除生成资产。")
    try:
        asset = store.delete_asset(asset_id)
    except ValueError:
        return _error(409, "该图片还有视频/PPT 任务在处理中，暂时不能删除。")
    if asset is None:
        return _error(404, "生成资产不存在。")
    return JSONResponse(
        content={"ok": True, "deleted": asset_id},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/assets/batch-delete")
async def asset_batch_delete(payload: AssetIdsPayload, request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    if user["role"] != "admin":
        return _error(403, "仅管理员可以删除生成资产。")
    deleted: list[str] = []
    errors: list[dict] = []
    seen: set[str] = set()
    for asset_id in payload.ids:
        if asset_id in seen:
            continue
        seen.add(asset_id)
        try:
            asset = store.delete_asset(asset_id)
            if asset is None:
                errors.append({"id": asset_id, "error": "资产不存在。"})
            else:
                deleted.append(asset_id)
        except ValueError:
            errors.append({"id": asset_id, "error": "该资产还有任务在处理中。"})
        except OSError:
            errors.append({"id": asset_id, "error": "文件删除失败。"})
    return JSONResponse(
        content={"ok": True, "deleted": deleted, "errors": errors},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/assets/batch-publish")
async def asset_batch_publish(payload: BatchPublishPayload, request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    if user["role"] != "admin":
        return _error(403, "仅管理员可以加入作品库。")
    items: list[dict] = []
    skipped: list[str] = []
    errors: list[dict] = []
    seen: set[str] = set()
    for asset_id in payload.ids:
        if asset_id in seen:
            continue
        seen.add(asset_id)
        asset = store.get_asset(asset_id)
        if asset is None:
            errors.append({"id": asset_id, "error": "资产不存在。"})
            continue
        if asset.get("status") != "completed":
            errors.append({"id": asset_id, "error": "资产尚未生成完成。"})
            continue
        if asset.get("gallery_item_id"):
            skipped.append(asset_id)
            continue
        try:
            item, already = store.publish_asset_to_gallery(
                asset_id,
                title=asset.get("title", ""),
                category=asset.get("category", ""),
                created_by=user.get("display_name") or user["username"],
            )
            if already:
                skipped.append(asset_id)
            else:
                items.append(store.public_item(item))
                store.consume_asset(asset_id)
        except ValueError as error:
            errors.append({"id": asset_id, "error": str(error)})
    return JSONResponse(
        content={
            "ok": True,
            "items": items,
            "skipped": skipped,
            "errors": errors,
        },
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/assets/{asset_id}/publish")
async def asset_publish(asset_id: str, payload: PublishAssetPayload, request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    if user["role"] != "admin":
        return _error(403, "仅管理员可以加入作品库。")
    try:
        item, already = store.publish_asset_to_gallery(
            asset_id,
            title=payload.title,
            category="",
            created_by=user.get("display_name") or user["username"],
        )
        if not already:
            store.consume_asset(asset_id)
    except ValueError as error:
        message = str(error)
        if "not found" in message:
            return _error(404, "生成资产不存在。")
        if "not ready" in message:
            return _error(409, "资产尚未生成完成。")
        return _error(400, "加入作品库失败。")
    return JSONResponse(
        content={
            "ok": True,
            "already": already,
            "item": store.public_item(item),
        },
        headers={"Cache-Control": "no-store"},
    )


@app.get("/media/gallery/videos/{filename}")
async def gallery_video_media(filename: str, request: Request):
    if _session_user(request) is None:
        return _error(401, "请先登录。")
    path = store.media_path("gallery_videos", filename)
    if path is None:
        return _error(404, "视频不存在。")
    return FileResponse(
        path,
        media_type="video/mp4" if path.suffix.lower() == ".mp4" else "video/webm",
        headers={"Cache-Control": "private, max-age=86400"},
    )


@app.get("/media/gallery/ppts/{filename}")
async def gallery_ppt_media(filename: str, request: Request):
    if _session_user(request) is None:
        return _error(401, "请先登录。")
    path = store.media_path("gallery_ppts", filename)
    if path is None:
        return _error(404, "PPT 不存在。")
    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        filename=filename,
        headers={"Cache-Control": "private, max-age=86400"},
    )


@app.get("/media/gallery/posters/{filename}")
async def gallery_poster_media(filename: str, request: Request):
    if _session_user(request) is None:
        return _error(401, "请先登录。")
    path = store.media_path("gallery_posters", filename)
    if path is None:
        return _error(404, "封面不存在。")
    return FileResponse(
        path,
        headers={"Cache-Control": "private, max-age=86400"},
    )


# ---------------------------------------------------------------------------
# Text-to-image API
# ---------------------------------------------------------------------------

@app.post("/api/generate/text-to-image")
def generate_text_to_image(payload: TextToImagePayload, request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")

    reference = None
    if payload.reference_id:
        reference = store.get_item(payload.reference_id, user["username"])
        if reference is None:
            return _error(404, "参考作品不存在。")
        if (reference.get("media_type") or "image") != "image":
            return _error(422, "视频或 PPT 作品不能作为文生图参考。")

    params = payload.model_dump(exclude={"reference_id"})
    reference_public = store.public_item(reference) if reference else None

    try:
        state = tti.generate_text_to_image(params, reference_public)
    except tti.GenerationError as error:
        print(f"[text-to-image] {error}")
        return _error(502, "智能体生成失败，请稍后重试。")

    generation_id = uuid.uuid4().hex[:12]
    record = {
        "id": generation_id,
        "title": f"{params['space_type']} · {params['style']}概念方案",
        "agent_name": tti.AGENT_NAME,
        "agent_engine": state.get("agent_engine", "rules"),
        "engine": state.get("image_engine", "concept-svg"),
        "prompt": state.get("prompt", ""),
        "negative_prompt": state.get("negative_prompt", ""),
        "agent_prompt": state.get("system_prompt", ""),
        "params": params,
        "reference": reference_public,
        "notice": state.get("notice", ""),
        "created_by": user.get("display_name") or user["username"],
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }

    try:
        record = store.save_generation(
            record,
            state["image_bytes"],
            state.get("image_ext", "svg"),
        )
    except (OSError, ValueError) as error:
        print(f"[text-to-image] save failed: {error}")
        return _error(500, "生成结果保存失败。")

    try:
        image_asset = store.record_generated_image(
            record,
            owner=user["username"],
            owner_display=user.get("display_name") or user["username"],
        )
        record["asset_id"] = image_asset["id"]
    except (OSError, ValueError) as error:
        print(f"[text-to-image] asset record failed: {error}")

    if reference_public:
        try:
            store.increment_generation(reference_public["id"])
            refreshed = store.get_item(reference_public["id"], user["username"])
            if refreshed:
                record["reference"] = store.public_item(refreshed)
        except (OSError, ValueError) as error:
            print(f"[text-to-image] counter update failed: {error}")

    return JSONResponse(
        content={"ok": True, "generation": record},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/selectable-images")
async def selectable_images(request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    items = [
        store.public_asset(asset)
        for asset in store.load_selectable_images(
            user["username"], is_admin=user["role"] == "admin"
        )
    ]
    return JSONResponse(
        content={"items": items, "is_admin": user["role"] == "admin"},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/select-images/upload")
async def select_image_upload(
    request: Request,
    file: UploadFile = File(...),
    title: str = Form(default=""),
    category: str = Form(default=""),
):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    if category not in store.GALLERY_CATEGORIES:
        return _error(422, "请选择设计分类。")
    data = await file.read()
    await file.close()
    if not data:
        return _error(400, "请选择图片。")
    if len(data) > store.MAX_UPLOAD_BYTES:
        return _error(413, "图片不能超过 12 MB。")
    try:
        asset = store.create_uploaded_image_asset(
            title=title,
            category=category,
            data=data,
            owner=user["username"],
            owner_display=user.get("display_name") or user["username"],
        )
    except ValueError as error:
        message = str(error)
        if "format" in message:
            return _error(415, "仅支持 JPG、PNG、WebP 图片。")
        if "large" in message:
            return _error(413, "图片不能超过 12 MB。")
        return _error(400, "图片上传失败。")
    return JSONResponse(
        status_code=201,
        content={"ok": True, "asset": store.public_asset(asset)},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/generate/video")
async def generate_video(payload: VideoGenerationPayload, request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    image_asset, detail = _resolve_source_image(payload, user)
    if image_asset is None:
        return _error(404 if detail.startswith("图片不存在") else 422, detail)

    generation_id = image_asset.get("source_generation_id") or ""
    existing = store.get_assets_by_generation(generation_id) if generation_id else []
    video_asset = next((item for item in existing if item["kind"] == "video"), None)
    ppt_asset = next((item for item in existing if item["kind"] == "ppt"), None)
    created = False
    poster = store.copy_asset_poster(image_asset)
    meta = {
        "params": (image_asset.get("meta") or {}).get("params") or {},
        "source_asset_id": image_asset["id"],
        "source_title": image_asset.get("title", ""),
        "duration": models_config.video_config().duration,
        "aspect_ratio": models_config.video_config().aspect_ratio,
        "watermark": False,
    }
    try:
        if video_asset is None:
            video_asset = store.create_asset(
                kind="video",
                owner=user["username"],
                owner_display=user.get("display_name") or user["username"],
                category=image_asset.get("category", "展台设计"),
                title=f"{image_asset.get('title', '设计')} · 第一视角漫游",
                status="processing",
                poster_filename=poster,
                source_generation_id=generation_id,
                source_image_filename=image_asset.get("filename", ""),
                prompt=_walkthrough_prompt(image_asset.get("category", "展台设计")),
                meta=meta,
            )
            created = True
            threading.Thread(
                target=_run_video_job, args=(video_asset["id"],), daemon=True
            ).start()
        if ppt_asset is None:
            ppt_asset = store.create_asset(
                kind="ppt",
                owner=user["username"],
                owner_display=user.get("display_name") or user["username"],
                category=image_asset.get("category", "展台设计"),
                title=f"{image_asset.get('title', '设计')} · 设计提案",
                status="processing",
                poster_filename=poster,
                source_generation_id=generation_id,
                source_image_filename=image_asset.get("filename", ""),
                prompt="自动生成设计提案：设计理念、材料、报价、施工。",
                meta=meta,
            )
            created = True
            threading.Thread(
                target=_run_ppt_job, args=(ppt_asset["id"],), daemon=True
            ).start()
    except (OSError, ValueError) as error:
        print(f"[generate/video] {error}")
        return _error(500, "创建视频 / PPT 任务失败。")

    return JSONResponse(
        content={
            "ok": True,
            "created": created,
            "video": store.public_asset(video_asset),
            "ppt": store.public_asset(ppt_asset),
            "quota_reminder": "本次将消耗视频生成额度（当前仅提醒，不扣次数）。",
        },
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/generate/ppt")
async def generate_ppt_from_image(payload: PptGenerationPayload, request: Request):
    user = _session_user(request)
    if user is None:
        return _error(401, "请先登录。")
    image_asset = store.get_asset(payload.image_asset_id)
    if image_asset is None or image_asset.get("kind") != "image" or image_asset.get("status") != "completed":
        return _error(404, "图片不存在或尚未生成完成。")
    if user["role"] != "admin" and image_asset.get("owner") != user["username"]:
        return _error(403, "只能使用自己的图片。")

    generation_id = image_asset.get("source_generation_id") or ""
    poster = store.copy_asset_poster(image_asset)
    meta = {
        "params": (image_asset.get("meta") or {}).get("params") or {},
        "source_asset_id": image_asset["id"],
        "source_title": image_asset.get("title", ""),
    }
    try:
        ppt_asset = store.create_asset(
            kind="ppt",
            owner=user["username"],
            owner_display=user.get("display_name") or user["username"],
            category=image_asset.get("category", "展台设计"),
            title=f"{image_asset.get('title', '设计')} · 设计提案",
            status="processing",
            poster_filename=poster,
            source_generation_id=generation_id,
            source_image_filename=image_asset.get("filename", ""),
            prompt="根据图片生成设计提案：设计理念、材料、报价、施工。",
            meta=meta,
        )
        threading.Thread(
            target=_run_ppt_job, args=(ppt_asset["id"],), daemon=True
        ).start()
    except (OSError, ValueError) as error:
        print(f"[generate/ppt] {error}")
        return _error(500, "创建 PPT 任务失败。")
    return JSONResponse(
        content={"ok": True, "ppt": store.public_asset(ppt_asset)},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/media/generations/{filename}")
async def generation_media(filename: str, request: Request):
    if _session_user(request) is None:
        return _error(401, "请先登录。")
    path = store.media_path("generations", filename)
    if path is None:
        return _error(404, "文件不存在。")
    media_type = "image/svg+xml" if path.suffix == ".svg" else None
    return FileResponse(
        path,
        media_type=media_type,
        headers={"Cache-Control": "private, max-age=3600"},
    )


@app.get("/healthz", include_in_schema=False)
async def health():
    return {"status": "ok"}


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    messages = {
        "username": "请输入有效的账号（至少 2 个字符）。",
        "password": "密码长度需要 6–128 位。",
        "area": "请输入有效的面积。",
        "space_type": "请选择有效的空间类型。",
        "style": "请选择有效的设计风格。",
        "requirements": "补充需求过长。",
    }
    detail = "请检查填写内容。"
    for error in exc.errors():
        field = error.get("loc", ["", ""])[-1]
        if field in messages:
            detail = messages[field]
            break
    return _error(422, detail)
