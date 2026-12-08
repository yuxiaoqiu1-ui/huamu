"""文生图展陈设计智能体。

A LangGraph graph with a single specialised agent:

    prepare -> design_agent -> render

The agent only turns booth / interior briefs into an image-generation prompt.
It intentionally refuses video, PPT and other tasks. Rendering uses an
OpenAI-compatible image endpoint when configured; otherwise it produces a
local SVG concept visual so the feature is runnable offline.
"""

from __future__ import annotations

import base64
import hashlib
import html
import random
import time
from datetime import datetime, timezone
from typing import Any, TypedDict

import httpx
from langgraph.graph import END, START, StateGraph

import models_config

AGENT_NAME = "文生图智能体"

AGENT_PROMPT = """你是华慕国际的「文生图展陈设计智能体」。

你的唯一职责：把客户提供的展台 / 室内空间需求（类型、用途、面积、规模、尺寸、
层高、遮挡物、风格、补充要求、参考作品）转写为一段用于图像生成模型的高质量提示词。

边界：
1. 你只负责文生图。不要回答图生视频、生成 PPT、报价、客服、法律等问题；
   如果收到这类请求，只回复：我只负责文生图。
2. 不要输出解释、标题、Markdown、编号或引号，只输出一段可直接用于生图的中文提示词。
3. 不要编造客户没有提供的面积、品牌或具体产品。
4. 提示词必须覆盖：空间结构与动线、材质、灯光、配色、陈列、镜头视角、氛围、清晰度。
5. 画面中不要出现文字、水印、logo 或人物。

请将客户的参考作品视为“风格与材质参考”，而不是要求复制该图片。"""

NEGATIVE_PROMPT = (
    "文字，水印，logo，低清晰度，模糊，畸形，过曝，杂乱，人物，卡通，"
    "插画感，重复结构，错误透视"
)

STYLE_PALETTES: dict[str, dict[str, str]] = {
    "自然原木": {
        "bg": "#eee5d5", "bg2": "#d8c2a0", "paper": "#fbf7ed",
        "wall": "#f1e8d8", "wood": "#9a6f46", "wood2": "#c79a66",
        "ink": "#1d3527", "leaf": "#4e7c4c", "leaf2": "#7fa069",
        "lamp": "#ffd89a", "floor": "#d7c8b2", "accent": "#b88a54",
        "concrete": "#8c8d86",
    },
    "极简留白": {
        "bg": "#e9e7e0", "bg2": "#d5d2c8", "paper": "#fbfaf6",
        "wall": "#f6f5f0", "wood": "#b7a98f", "wood2": "#d8cdb9",
        "ink": "#2b2e2c", "leaf": "#71836b", "leaf2": "#9aab8f",
        "lamp": "#ffe3b0", "floor": "#dcd8cd", "accent": "#9a8b72",
        "concrete": "#9b9b97",
    },
    "森林绿意": {
        "bg": "#dfe7d5", "bg2": "#b9cba7", "paper": "#f6f7ef",
        "wall": "#e8eddb", "wood": "#806342", "wood2": "#b08a5b",
        "ink": "#173523", "leaf": "#2f6644", "leaf2": "#5f8f5c",
        "lamp": "#ffdda0", "floor": "#c8c6b4", "accent": "#6d8c55",
        "concrete": "#7c8278",
    },
    "现代东方": {
        "bg": "#eee6d8", "bg2": "#d5c1a5", "paper": "#faf4e8",
        "wall": "#f0e5d2", "wood": "#6f4a32", "wood2": "#a8784e",
        "ink": "#2a211c", "leaf": "#55684b", "leaf2": "#88956f",
        "lamp": "#f4c98b", "floor": "#cdbba4", "accent": "#a54f3f",
        "concrete": "#8f8780",
    },
    "工业质感": {
        "bg": "#e4e2dd", "bg2": "#c5c2bb", "paper": "#f7f5f0",
        "wall": "#eceae4", "wood": "#69584a", "wood2": "#9b7d5e",
        "ink": "#252a2b", "leaf": "#546b54", "leaf2": "#7f9174",
        "lamp": "#f5c47c", "floor": "#c9c5bd", "accent": "#b0713e",
        "concrete": "#777a7b",
    },
}

DEFAULT_PALETTE = STYLE_PALETTES["自然原木"]


class DesignState(TypedDict, total=False):
    params: dict[str, Any]
    reference: dict | None
    prompt: str
    negative_prompt: str
    system_prompt: str
    agent_engine: str
    image_bytes: bytes
    image_ext: str
    image_engine: str
    notice: str


class GenerationError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# Prompt construction
# ---------------------------------------------------------------------------

def _clean(value: Any, limit: int = 200) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit]


def _area_text(params: dict[str, Any]) -> str:
    area = params.get("area")
    if area in (None, ""):
        return "待定"
    try:
        number = float(area)
        return f"{number:g} m²"
    except (TypeError, ValueError):
        return _clean(area, 30)


def _reference_line(reference: dict | None) -> str:
    if not reference:
        return ""
    title = _clean(reference.get("title"), 40)
    category = _clean(reference.get("category"), 20)
    if not title:
        return ""
    return f"参考作品《{title}》（{category}）的空间语言、材质与配色，但重新组织空间。"


def _brief(params: dict[str, Any], reference: dict | None) -> str:
    rows = [
        ("空间类型", params.get("space_type", "展台设计")),
        ("使用目的", params.get("purpose", "品牌展示")),
        ("面积", _area_text(params)),
        ("规模", params.get("scale", "中型")),
        ("长宽尺寸", params.get("dimensions", "")),
        ("层高", params.get("ceiling", "")),
        ("遮挡物", params.get("obstructions", "")),
        ("设计风格", params.get("style", "自然原木")),
        ("补充需求", params.get("requirements", "")),
        ("参考作品", _reference_line(reference)),
    ]
    return "\n".join(
        f"{label}：{_clean(value, 240)}" for label, value in rows if _clean(value)
    )


def _rule_prompt(params: dict[str, Any], reference: dict | None) -> str:
    space = _clean(params.get("space_type"), 20) or "展台设计"
    purpose = _clean(params.get("purpose"), 20) or "品牌展示"
    style = _clean(params.get("style"), 20) or "自然原木"
    scale = _clean(params.get("scale"), 20)
    dimensions = _clean(params.get("dimensions"), 40)
    ceiling = _clean(params.get("ceiling"), 20)
    obstructions = _clean(params.get("obstructions"), 80)
    requirements = _clean(params.get("requirements"), 300)
    reference_line = _reference_line(reference)

    parts = [
        f"专业的{space}效果图，{purpose}空间。",
        f"面积约{_area_text(params)}",
        f"{scale}规模" if scale else "",
        f"长宽约{dimensions}" if dimensions else "",
        f"层高约{ceiling}" if ceiling else "",
        f"设计风格：{style}。",
        f"需要注意的遮挡物：{obstructions}。" if obstructions else "",
        f"客户补充：{requirements}" if requirements else "",
        reference_line,
        (
            "空间结构清晰，木质与可持续材料，绿植点缀，自然光与暖色灯带，"
            "真实材质，广角镜头，专业室内摄影，8k，高细节，无文字，无水印。"
        ),
    ]
    return " ".join(part for part in parts if part).strip()


def _strip_llm_text(text: str) -> str:
    value = (text or "").strip()
    for mark in ('"', "“", "”", "「", "」", "'"):
        value = value.strip(mark)
    value = value.replace("\n", " ").strip()
    return value[:1200]


def _call_llm(brief: str) -> str | None:
    """Use the active OpenAI-compatible chat model from models_config."""
    cfg = models_config.llm_config()
    if not cfg.enabled:
        return None
    headers = {"Content-Type": "application/json"}
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"
    try:
        with httpx.Client(timeout=cfg.timeout, follow_redirects=True) as client:
            response = client.post(
                f"{cfg.base_url.rstrip('/')}/chat/completions",
                headers=headers,
                json={
                    "model": cfg.model,
                    "messages": [
                        {"role": "system", "content": AGENT_PROMPT},
                        {"role": "user", "content": brief},
                    ],
                    "temperature": cfg.temperature,
                    "max_tokens": cfg.max_tokens,
                },
            )
            response.raise_for_status()
            data = response.json()
            content = data["choices"][0]["message"]["content"]
        prompt = _strip_llm_text(content)
        return prompt or None
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Image generation
# ---------------------------------------------------------------------------

def _detect_ext(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def _call_image_api(prompt: str, negative: str) -> tuple[bytes, str, str] | None:
    cfg = models_config.image_config()
    if not cfg.enabled:
        return None
    headers = {"Content-Type": "application/json"}
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"
    try:
        with httpx.Client(timeout=cfg.timeout, follow_redirects=True) as client:
            body = {
                "model": cfg.model,
                "prompt": f"{prompt}\n避免：{negative}",
                "size": cfg.size,
            }
            if cfg.send_n:
                body["n"] = 1
            if cfg.response_format:
                body["response_format"] = cfg.response_format
            if cfg.watermark is not None:
                body["watermark"] = cfg.watermark
            if cfg.aspect_ratio:
                body["aspect_ratio"] = cfg.aspect_ratio

            endpoint = f"{cfg.base_url.rstrip('/')}/{cfg.task_path}"
            response = client.post(endpoint, headers=headers, json=body)
            response.raise_for_status()
            payload = response.json()

            if cfg.async_poll:
                task_id = payload.get("id") or payload.get("task_id")
                if not task_id:
                    print("[image-api] async response missing task id")
                    return None
                deadline = time.monotonic() + cfg.poll_timeout
                while payload.get("status") not in {"completed", "failed"}:
                    if time.monotonic() > deadline:
                        print(f"[image-api] task {task_id} timed out")
                        return None
                    time.sleep(cfg.poll_interval)
                    status_response = client.get(
                        f"{endpoint}/{task_id}",
                        headers={"Authorization": headers.get("Authorization", "")},
                    )
                    status_response.raise_for_status()
                    payload = status_response.json()
                if payload.get("status") != "completed":
                    print(f"[image-api] task failed: {payload.get('error')}")
                    return None
                result = payload.get("result") or {}
                data_list = result.get("data") or payload.get("data") or []
                if not data_list:
                    print("[image-api] task completed without image data")
                    return None
                datum = data_list[0]
            else:
                datum = payload["data"][0]

            if datum.get("b64_json"):
                data = base64.b64decode(datum["b64_json"])
            elif datum.get("url"):
                image_response = client.get(datum["url"])
                image_response.raise_for_status()
                data = image_response.content
            else:
                return None
        ext = _detect_ext(data)
        if ext is None:
            return None
        return data, ext, f"api:{cfg.model}"
    except httpx.HTTPStatusError as error:
        detail = error.response.text[:400]
        print(f"[image-api] HTTP {error.response.status_code}: {detail}")
        return None
    except Exception as error:
        print(f"[image-api] {type(error).__name__}: {error}")
        return None


def _svg_text(value: Any, limit: int) -> str:
    return html.escape(_clean(value, limit), quote=True)


def _palette(style: Any) -> dict[str, str]:
    return STYLE_PALETTES.get(_clean(style, 20), DEFAULT_PALETTE)


def render_concept_svg(
    params: dict[str, Any],
    reference: dict | None,
    prompt: str,
) -> bytes:
    """Create a deterministic, presentation-ready SVG concept visual."""
    palette = _palette(params.get("style"))
    seed = int(hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:10], 16)
    rng = random.Random(seed)

    space = _clean(params.get("space_type"), 20) or "展台设计"
    title = "室内概念方案" if "室内" in space else "展台概念方案"
    purpose = _clean(params.get("purpose"), 20) or "品牌展示"
    style = _clean(params.get("style"), 20) or "自然原木"
    dimensions = _clean(params.get("dimensions"), 24)
    ceiling = _clean(params.get("ceiling"), 16)
    obstructions = _clean(params.get("obstructions"), 24)
    area = _area_text(params)
    scale = _clean(params.get("scale"), 16) or "中型"

    wood = palette["wood"]
    wood2 = palette["wood2"]
    ink = palette["ink"]
    leaf = palette["leaf"]
    leaf2 = palette["leaf2"]
    lamp = palette["lamp"]
    accent = palette["accent"]
    paper = palette["paper"]

    svg: list[str] = []
    svg.append(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 800" '
        'width="1280" height="800" role="img">'
    )
    svg.append(
        "<defs>"
        f'<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0" stop-color="{palette["bg"]}"/>'
        f'<stop offset="1" stop-color="{palette["bg2"]}"/>'
        "</linearGradient>"
        f'<linearGradient id="wall" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{palette["wall"]}"/>'
        f'<stop offset="1" stop-color="{palette["bg2"]}" stop-opacity=".55"/>'
        "</linearGradient>"
        f'<linearGradient id="floor" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{palette["floor"]}"/>'
        f'<stop offset="1" stop-color="{palette["bg2"]}"/>'
        "</linearGradient>"
        f'<linearGradient id="wood" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0" stop-color="{wood2}"/>'
        f'<stop offset=".55" stop-color="{wood}"/>'
        f'<stop offset="1" stop-color="{accent}"/>'
        "</linearGradient>"
        f'<radialGradient id="glow"><stop offset="0" stop-color="{lamp}" stop-opacity=".9"/>'
        f'<stop offset="1" stop-color="{lamp}" stop-opacity="0"/>'
        "</radialGradient>"
        '<filter id="soft"><feGaussianBlur stdDeviation="18"/></filter>'
        '<filter id="glowBlur"><feGaussianBlur stdDeviation="7"/></filter>'
        f'<pattern id="slats" width="30" height="12" patternUnits="userSpaceOnUse">'
        f'<rect width="30" height="12" fill="none"/>'
        f'<line x1="2" y1="0" x2="2" y2="12" stroke="{wood}" stroke-width="7" opacity=".18"/>'
        "</pattern>"
        f'<pattern id="hatch" width="14" height="14" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
        f'<line x1="0" y1="0" x2="0" y2="14" stroke="{palette["concrete"]}" stroke-width="2" opacity=".5"/>'
        "</pattern>"
        "</defs>"
    )

    # Canvas + left concept board
    svg.append('<rect width="1280" height="800" fill="url(#bg)"/>')
    svg.append(f'<rect width="394" height="800" fill="{paper}"/>')
    svg.append(f'<line x1="394" y1="0" x2="394" y2="800" stroke="{ink}" opacity=".13"/>')

    # Right-hand space
    svg.append(f'<circle cx="1010" cy="150" r="280" fill="{leaf}" opacity=".1"/>')
    svg.append(f'<rect x="444" y="62" width="792" height="570" rx="12" fill="url(#wall)"/>')
    svg.append(f'<rect x="444" y="62" width="792" height="570" rx="12" fill="url(#slats)"/>')

    # Portal frame
    svg.append(f'<rect x="520" y="88" width="650" height="520" rx="4" fill="none" stroke="{wood}" stroke-width="18"/>')
    svg.append(f'<rect x="506" y="76" width="678" height="28" rx="6" fill="url(#wood)"/>')
    svg.append(f'<rect x="520" y="584" width="650" height="18" fill="{wood}" opacity=".35"/>')

    # Ambient backlit panel on the right
    svg.append(f'<rect x="1018" y="240" width="190" height="250" rx="6" fill="{palette["bg2"]}" opacity=".65"/>')
    svg.append(f'<rect x="1032" y="254" width="162" height="222" rx="3" fill="{palette["bg"]}" opacity=".7"/>')
    svg.append(f'<path d="M1032 430 Q1090 360 1160 400 T1194 330 V476 H1032 Z" fill="{leaf}" opacity=".32"/>')

    # Floor and perspective
    svg.append('<path d="M394 620 H1280 V800 H394 Z" fill="url(#floor)"/>')
    for offset in range(-4, 8):
        x_bottom = 394 + offset * 150
        svg.append(
            f'<line x1="860" y1="620" x2="{x_bottom}" y2="800" stroke="{ink}" '
            'opacity=".08" stroke-width="1.5"/>'
        )
    svg.append(f'<rect x="394" y="620" width="886" height="9" fill="{ink}" opacity=".08"/>')

    # Pendant lights
    lamp_positions = [690, 790, 890, 990]
    for index, x in enumerate(lamp_positions):
        drop = 250 + rng.randint(-22, 18)
        svg.append(f'<line x1="{x}" y1="108" x2="{x}" y2="{drop - 16}" stroke="{ink}" stroke-width="1.4" opacity=".55"/>')
        svg.append(f'<circle cx="{x}" cy="{drop - 6}" r="30" fill="url(#glow)" filter="url(#glowBlur)"/>')
        svg.append(f'<circle cx="{x}" cy="{drop - 6}" r="7" fill="{lamp}"/>')
        svg.append(f'<path d="M{x - 12} {drop - 20} Q{x} {drop - 30} {x + 12} {drop - 20}" fill="none" stroke="{ink}" stroke-width="1.4" opacity=".7"/>')

    # Central island
    island_x = 800 + rng.randint(-18, 18)
    svg.append(f'<ellipse cx="{island_x}" cy="694" rx="200" ry="32" fill="{ink}" opacity=".12" filter="url(#soft)"/>')
    svg.append(f'<rect x="{island_x - 152}" y="574" width="304" height="120" rx="16" fill="url(#wood)"/>')
    svg.append(f'<rect x="{island_x - 170}" y="560" width="340" height="22" rx="8" fill="{wood2}"/>')
    svg.append(f'<rect x="{island_x - 154}" y="602" width="308" height="10" fill="{ink}" opacity=".16"/>')
    for index in range(4):
        item_x = island_x - 112 + index * 66
        svg.append(f'<rect x="{item_x}" y="{528 + (index % 2) * 8}" width="38" height="34" rx="4" fill="{paper}" stroke="{wood2}" stroke-width="1.4"/>')
        svg.append(f'<rect x="{item_x + 7}" y="{536 + (index % 2) * 8}" width="24" height="4" fill="{accent}" opacity=".55"/>')

    # Reception counter at the left foreground
    svg.append(f'<ellipse cx="560" cy="716" rx="118" ry="20" fill="{ink}" opacity=".1" filter="url(#soft)"/>')
    svg.append(f'<rect x="466" y="636" width="196" height="94" rx="10" fill="url(#wood)"/>')
    svg.append(f'<rect x="454" y="624" width="220" height="18" rx="6" fill="{wood2}"/>')

    # Plants
    plant_spots = [(486, 604), (1188, 610), (640, 628), (960, 640)]
    for index, (px, py) in enumerate(plant_spots):
        leaf_scale = 0.8 + rng.random() * 0.5
        svg.append(f'<path d="M{px} {py} q{-22 * leaf_scale} {-44 * leaf_scale} {4} {-78 * leaf_scale} q{30 * leaf_scale} {34 * leaf_scale} {-4} {78 * leaf_scale}Z" fill="{leaf}" opacity=".8"/>')
        svg.append(f'<path d="M{px} {py} q{24 * leaf_scale} {-38 * leaf_scale} {52 * leaf_scale} {-58 * leaf_scale} q{-4} {44 * leaf_scale} {-52 * leaf_scale} {58 * leaf_scale}Z" fill="{leaf2}" opacity=".75"/>')
        svg.append(f'<circle cx="{px}" cy="{py}" r="{9 + index}" fill="{leaf}" opacity=".3"/>')

    # Stylised tree at the right
    svg.append(f'<line x1="1124" y1="640" x2="1124" y2="524" stroke="{wood}" stroke-width="12" stroke-linecap="round"/>')
    svg.append(f'<path d="M1124 560 L1064 512 M1124 584 L1180 528" stroke="{wood}" stroke-width="7" stroke-linecap="round" opacity=".8"/>')
    for index, (tx, ty, tr) in enumerate([(1070, 500, 42), (1124, 470, 54), (1182, 508, 40)]):
        svg.append(f'<circle cx="{tx}" cy="{ty}" r="{tr}" fill="{leaf}" opacity=".{70 - index * 5}"/>')
        svg.append(f'<circle cx="{tx + 12}" cy="{ty - 12}" r="{tr * 0.62:.0f}" fill="{leaf2}" opacity=".55"/>')

    # Obstruction pillar
    if obstructions:
        svg.append(f'<rect x="450" y="286" width="58" height="296" fill="{palette["concrete"]}" opacity=".92"/>')
        svg.append(f'<rect x="450" y="286" width="58" height="296" fill="url(#hatch)"/>')
        svg.append(f'<rect x="450" y="286" width="58" height="10" fill="{ink}" opacity=".3"/>')
        svg.append(f'<rect x="462" y="546" width="34" height="20" rx="4" fill="{paper}" opacity=".9"/>')
        svg.append(f'<text x="479" y="560" text-anchor="middle" font-size="9" font-family="\'PingFang SC\',sans-serif" fill="{ink}">遮挡</text>')

    # Board content -----------------------------------------------------
    svg.append(f'<circle cx="62" cy="66" r="20" fill="none" stroke="{leaf}" stroke-width="1.6" opacity=".55"/>')
    svg.append(f'<path d="M62 54c-8 0-12 5-12 10 0 7 7 10 14 10 3 0 6-1 8-2-2-11-6-16-10-18Z" fill="{leaf}" opacity=".9"/>')
    svg.append(f'<text x="94" y="62" font-size="11" letter-spacing="3" font-family="\'PingFang SC\',sans-serif" fill="{ink}" opacity=".6">HUAMU AI · CONCEPT</text>')
    svg.append(f'<text x="94" y="82" font-size="9" letter-spacing="2" font-family="\'PingFang SC\',sans-serif" fill="{ink}" opacity=".38">TEXT TO IMAGE / 01</text>')
    svg.append(f'<line x1="44" y1="112" x2="350" y2="112" stroke="{ink}" stroke-width="1" opacity=".14"/>')

    svg.append(f'<text x="42" y="176" font-size="46" font-weight="500" font-family="\'Songti SC\',\'Noto Serif SC\',serif" fill="{ink}">{_svg_text(title, 12)}</text>')
    svg.append(f'<text x="44" y="214" font-size="14" letter-spacing="1.5" font-family="\'PingFang SC\',sans-serif" fill="{ink}" opacity=".62">{_svg_text(style, 20)} / {_svg_text(purpose, 20)}</text>')

    specs = [
        ("面积", area),
        ("规模", scale or "待定"),
        ("尺寸", dimensions or "待定"),
        ("层高", ceiling or "待定"),
        ("遮挡", obstructions or "无明显遮挡"),
    ]
    y = 292
    for label, value in specs:
        svg.append(f'<text x="44" y="{y}" font-size="10" letter-spacing="2" font-family="\'PingFang SC\',sans-serif" fill="{ink}" opacity=".42">{_svg_text(label, 4)}</text>')
        svg.append(f'<text x="116" y="{y}" font-size="15" font-family="\'PingFang SC\',sans-serif" fill="{ink}" opacity=".82">{_svg_text(value, 18)}</text>')
        svg.append(f'<line x1="44" y1="{y + 20}" x2="350" y2="{y + 20}" stroke="{ink}" opacity=".09"/>')
        y += 58

    if reference and reference.get("title"):
        svg.append(f'<text x="44" y="620" font-size="9" letter-spacing="2" font-family="\'PingFang SC\',sans-serif" fill="{ink}" opacity=".4">REFERENCE / 参考</text>')
        svg.append(f'<text x="44" y="642" font-size="13" font-family="\'PingFang SC\',sans-serif" fill="{ink}" opacity=".72">{_svg_text(reference.get("title"), 22)}</text>')

    svg.append(f'<line x1="44" y1="716" x2="350" y2="716" stroke="{ink}" opacity=".12"/>')
    svg.append(f'<text x="44" y="742" font-size="9" letter-spacing="2.4" font-family="\'PingFang SC\',sans-serif" fill="{ink}" opacity=".42">CONCEPT VISUAL · 文生图智能体</text>')
    svg.append(f'<text x="350" y="770" text-anchor="end" font-size="8" letter-spacing="1.4" font-family="\'PingFang SC\',sans-serif" fill="{ink}" opacity=".28">GREEN FUTURE / 2026</text>')

    # Right-hand caption
    svg.append(f'<text x="1214" y="754" text-anchor="end" font-size="9" letter-spacing="2" font-family="\'PingFang SC\',sans-serif" fill="{ink}" opacity=".5">华慕设计 / HUAMU DESIGN</text>')
    svg.append('</svg>')
    return "".join(svg).encode("utf-8")


# ---------------------------------------------------------------------------
# LangGraph nodes
# ---------------------------------------------------------------------------

def prepare(state: DesignState) -> DesignState:
    raw = state.get("params") or {}
    params = {
        "space_type": _clean(raw.get("space_type"), 20) or "展台设计",
        "purpose": _clean(raw.get("purpose"), 20) or "品牌展示",
        "area": raw.get("area"),
        "scale": _clean(raw.get("scale"), 20) or "中型",
        "dimensions": _clean(raw.get("dimensions"), 60),
        "ceiling": _clean(raw.get("ceiling"), 30),
        "obstructions": _clean(raw.get("obstructions"), 120),
        "style": _clean(raw.get("style"), 20) or "自然原木",
        "requirements": _clean(raw.get("requirements"), 600),
    }
    return {"params": params, "reference": state.get("reference")}


def design_agent(state: DesignState) -> DesignState:
    params = state.get("params") or {}
    reference = state.get("reference")
    brief = _brief(params, reference)
    llm_prompt = _call_llm(brief)
    prompt = llm_prompt or _rule_prompt(params, reference)
    return {
        "prompt": prompt,
        "negative_prompt": NEGATIVE_PROMPT,
        "system_prompt": AGENT_PROMPT,
        "agent_engine": "llm" if llm_prompt else "rules",
    }


def render(state: DesignState) -> DesignState:
    prompt = state.get("prompt") or ""
    negative = state.get("negative_prompt") or NEGATIVE_PROMPT
    api_result = _call_image_api(prompt, negative)
    if api_result is not None:
        data, ext, engine = api_result
        return {
            "image_bytes": data,
            "image_ext": ext,
            "image_engine": engine,
            "notice": "",
        }

    svg = render_concept_svg(
        state.get("params") or {},
        state.get("reference"),
        prompt,
    )
    configured = models_config.image_config().enabled
    if configured:
        notice = "图像模型调用失败，请检查 Key、模型 ID 或账户是否已开通；已回退为本地概念方案。"
    else:
        llm_label = models_config.llm_config().label
        notice = (
            f"未配置图像模型：{llm_label} 只负责提示词，不能直接生成图片；"
            "当前输出为本地概念方案。"
        )
    return {
        "image_bytes": svg,
        "image_ext": "svg",
        "image_engine": "concept-svg",
        "notice": notice,
    }


def _build_graph():
    graph = StateGraph(DesignState)
    graph.add_node("prepare", prepare)
    graph.add_node("design_agent", design_agent)
    graph.add_node("render", render)
    graph.add_edge(START, "prepare")
    graph.add_edge("prepare", "design_agent")
    graph.add_edge("design_agent", "render")
    graph.add_edge("render", END)
    return graph.compile()


TEXT_TO_IMAGE_GRAPH = _build_graph()


def generate_text_to_image(
    params: dict[str, Any],
    reference: dict | None,
) -> DesignState:
    try:
        result = TEXT_TO_IMAGE_GRAPH.invoke(
            {"params": params, "reference": reference}
        )
    except Exception as error:  # pragma: no cover - defensive boundary
        raise GenerationError(f"智能体执行失败：{error}") from error
    if not result.get("image_bytes") or not result.get("prompt"):
        raise GenerationError("智能体未返回有效的生成结果。")
    return result
