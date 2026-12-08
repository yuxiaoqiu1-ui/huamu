"""Image-to-video generation via the ToAPIs SeeDance API.

Flow:
1. upload the generated image to ToAPIs and obtain a public URL;
2. submit an asynchronous first-frame image-to-video task;
3. poll the task and download the resulting MP4.
from __future__ import annotations
"""


import time
from pathlib import Path

import httpx

import models_config


class VideoGenerationError(RuntimeError):
    pass


def _prompt(category: str) -> str:
    place = "展台" if category == "展台设计" else "室内空间"
    return (
        f"第一视角进入{place}，镜头保持人眼高度，缓慢向前移动并环绕空间一周，"
        "依次展示入口、主通道、中岛陈列、材料细节、绿植与灯光氛围；"
        "空间结构与参考图一致，真实建筑摄影质感，自然光与暖色灯带，"
        "运动平稳，画面干净，无人物，无文字，无字幕，无水印，无 logo。"
    )


def _upload_image(client: httpx.Client, cfg, source: Path) -> str:
    suffix = source.suffix.lower()
    if suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
        raise VideoGenerationError("视频模型只接受 PNG/JPG/WebP 首帧图片。")
    mime = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }[suffix]
    with source.open("rb") as handle:
        response = client.post(
            f"{cfg.base_url.rstrip('/')}/{cfg.upload_path}",
            headers={"Authorization": f"Bearer {cfg.api_key}"},
            files={"file": (source.name, handle, mime)},
        )
    response.raise_for_status()
    payload = response.json()
    url = (payload.get("data") or {}).get("url") or payload.get("url")
    if not url:
        raise VideoGenerationError("首帧图片上传失败：接口未返回 URL。")
    return url


def _extract_video_url(payload: dict) -> str:
    result = payload.get("result") or {}
    data = result.get("data") or payload.get("data") or []
    if isinstance(data, list) and data:
        item = data[0] or {}
        return item.get("url") or item.get("video_url") or ""
    if isinstance(data, dict):
        return data.get("url") or data.get("video_url") or ""
    return result.get("video_url") or payload.get("video_url") or ""


def generate_video(source_image: Path, params: dict, category: str) -> tuple[bytes, str, str]:
    cfg = models_config.video_config()
    if not cfg.enabled:
        raise VideoGenerationError("视频模型尚未配置。")
    if source_image is None or not source_image.is_file():
        raise VideoGenerationError("首帧图片不存在。")

    headers = {
        "Authorization": f"Bearer {cfg.api_key}",
        "Content-Type": "application/json",
    }
    try:
        with httpx.Client(timeout=cfg.timeout, follow_redirects=True) as client:
            image_url = _upload_image(client, cfg, source_image)
            body = {
                "model": cfg.model,
                "prompt": _prompt(category),
                "duration": cfg.duration,
                "aspect_ratio": cfg.aspect_ratio,
                "resolution": cfg.resolution,
                "watermark": cfg.watermark,
                "image_urls": [image_url],
            }
            endpoint = f"{cfg.base_url.rstrip('/')}/{cfg.task_path}"
            response = client.post(endpoint, headers=headers, json=body)
            response.raise_for_status()
            payload = response.json()
            task_id = payload.get("id") or payload.get("task_id")
            if not task_id:
                raise VideoGenerationError("视频任务创建失败：接口未返回 task id。")
            print(f"[video] task {task_id} submitted")

            deadline = time.monotonic() + cfg.poll_timeout
            while payload.get("status") not in {"completed", "failed"}:
                if time.monotonic() > deadline:
                    raise VideoGenerationError("视频任务超时。")
                time.sleep(cfg.poll_interval)
                poll = client.get(
                    f"{endpoint}/{task_id}",
                    headers={"Authorization": headers["Authorization"]},
                )
                poll.raise_for_status()
                payload = poll.json()
                print(f"[video] task {task_id} {payload.get('status')} {payload.get('progress')}%")
            if payload.get("status") != "completed":
                error = payload.get("error") or {}
                raise VideoGenerationError(
                    f"视频生成失败：{error.get('message') or error or 'unknown'}"
                )
            video_url = _extract_video_url(payload)
            if not video_url:
                raise VideoGenerationError("视频任务完成但未返回视频地址。")
            video = client.get(video_url)
            video.raise_for_status()
            content_type = video.headers.get("content-type", "")
            ext = "webm" if "webm" in content_type else "mp4"
            return video.content, ext, f"api:{cfg.model}"
    except httpx.HTTPStatusError as error:
        detail = error.response.text[:600]
        print(f"[video] HTTP {error.response.status_code}: {detail}")
        raise VideoGenerationError(f"视频接口 HTTP {error.response.status_code}: {detail[:200]}")
    except VideoGenerationError:
        raise
    except Exception as error:
        print(f"[video] {type(error).__name__}: {error}")
        raise VideoGenerationError(f"视频生成失败：{error}")
