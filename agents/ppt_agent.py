"""Local PPT generator for a generated booth / interior design.

The output is a real .pptx file built from the generated image, the design
parameters and a transparent estimate table.  It deliberately does not call
an external PPT service, so the automatic PPT step works before a PPT API key
is configured.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import httpx

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

import models_config

FOREST = RGBColor(0x18, 0x35, 0x24)
FOREST_2 = RGBColor(0x27, 0x4A, 0x33)
CREAM = RGBColor(0xF7, 0xF3, 0xE8)
PAPER = RGBColor(0xFD, 0xFB, 0xF4)
INK = RGBColor(0x1E, 0x2A, 0x22)
MUTED = RGBColor(0x6E, 0x7A, 0x70)
GOLD = RGBColor(0xB0, 0x8A, 0x57)
LINE = RGBColor(0xDE, 0xD7, 0xC7)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FONT = "PingFang SC"
SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)


def _set_font(run, size: int, color: RGBColor = INK, bold: bool = False):
    run.font.name = FONT
    run.font.size = Pt(size)
    run.font.color.rgb = color
    run.font.bold = bold


def _textbox(
    slide,
    text: str,
    left: float,
    top: float,
    width: float,
    height: float,
    size: int = 16,
    color: RGBColor = INK,
    bold: bool = False,
    align=PP_ALIGN.LEFT,
    anchor=MSO_ANCHOR.TOP,
):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    frame = box.text_frame
    frame.word_wrap = True
    frame.margin_left = 0
    frame.margin_right = 0
    frame.margin_top = 0
    frame.margin_bottom = 0
    frame.vertical_anchor = anchor
    paragraph = frame.paragraphs[0]
    paragraph.alignment = align
    run = paragraph.add_run()
    run.text = text
    _set_font(run, size, color, bold)
    return box


def _bullets(slide, items: list[str], left: float, top: float, width: float, height: float, size: int = 15):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    frame = box.text_frame
    frame.word_wrap = True
    frame.margin_left = 0
    frame.margin_right = 0
    frame.margin_top = 0
    frame.margin_bottom = 0
    for index, item in enumerate(items):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.space_after = Pt(8)
        paragraph.text = f"·  {item}"
        for run in paragraph.runs:
            _set_font(run, size, INK)
    return box


def _rect(slide, left: float, top: float, width: float, height: float, color: RGBColor, radius: bool = False):
    shape = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
        Inches(left), Inches(top), Inches(width), Inches(height),
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    shape.line.fill.background()
    if radius:
        shape.adjustments[0] = 0.08
    return shape


def _add_image(slide, image_path: Path | None, left: float, top: float, max_w: float, max_h: float):
    if image_path is None or not image_path.is_file():
        _rect(slide, left, top, max_w, max_h, CREAM, True)
        _textbox(slide, "设计图像", left + 0.2, top + max_h / 2 - 0.2, max_w - 0.4, 0.4, 12, MUTED, False, PP_ALIGN.CENTER)
        return
    try:
        with Image.open(image_path) as image:
            iw, ih = image.size
    except Exception:
        return
    ratio = min(max_w / iw, max_h / ih)
    width = iw * ratio
    height = ih * ratio
    x = left + (max_w - width) / 2
    y = top + (max_h - height) / 2
    try:
        slide.shapes.add_picture(str(image_path), Inches(x), Inches(y), Inches(width), Inches(height))
    except Exception:
        _rect(slide, left, top, max_w, max_h, CREAM, True)


def _base_slide(prs: Presentation, title: str, kicker: str = "HUAMU AI DESIGN"):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    background = slide.background.fill
    background.solid()
    background.fore_color.rgb = PAPER
    _rect(slide, 0, 0, 13.333, 0.12, FOREST)
    _textbox(slide, kicker, 0.72, 0.48, 6, 0.25, 9, GOLD, True)
    _textbox(slide, title, 0.7, 0.78, 11.9, 0.55, 27, FOREST, True)
    _rect(slide, 0.72, 1.45, 1.05, 0.035, GOLD)
    return slide


def _specs(params: dict) -> list[str]:
    items = []
    if params.get("area"):
        items.append(f"面积：约 {params['area']} m²")
    if params.get("scale"):
        items.append(f"规模：{params['scale']}")
    if params.get("dimensions"):
        items.append(f"尺寸：{params['dimensions']}")
    if params.get("ceiling"):
        items.append(f"层高：{params['ceiling']}")
    if params.get("style"):
        items.append(f"设计风格：{params['style']}")
    if params.get("obstructions"):
        items.append(f"现场条件：{params['obstructions']}")
    return items or ["面积 / 规模 / 风格按现场条件进一步确认。"]


def _estimate(area: float, category: str) -> tuple[int, int, list[tuple[str, str, str]]]:
    low_unit = 1800 if category == "展台设计" else 1200
    high_unit = 2800 if category == "展台设计" else 2000
    low = int(area * low_unit)
    high = int(area * high_unit)
    rows = [
        ("主体木作与定制柜体", "按投影面积与展开面积", f"¥{int(area * 650):,}–¥{int(area * 900):,}"),
        ("墙面 / 地面 / 吊顶", "含基础找平与饰面", f"¥{int(area * 380):,}–¥{int(area * 620):,}"),
        ("灯光与电气", "轨道灯、灯带、配电", f"¥{int(area * 180):,}–¥{int(area * 320):,}"),
        ("绿植与软装", "花艺、织物、陈列道具", f"¥{int(area * 120):,}–¥{int(area * 260):,}"),
        ("运输 / 安装 / 拆除", "按现场与展期核算", f"¥{int(area * 220):,}–¥{int(area * 420):,}"),
    ]
    return low, high, rows


def _table(slide, headers: list[str], rows: list[list[str]], left: float, top: float, width: float, heights: float = 0.42):
    shape = slide.shapes.add_table(len(rows) + 1, len(headers), Inches(left), Inches(top), Inches(width), Inches(heights * (len(rows) + 1)))
    table = shape.table
    for col, header in enumerate(headers):
        cell = table.cell(0, col)
        cell.text = header
        cell.fill.solid()
        cell.fill.fore_color.rgb = FOREST
        for paragraph in cell.text_frame.paragraphs:
            for run in paragraph.runs:
                _set_font(run, 10, WHITE, True)
    for row_index, row in enumerate(rows, start=1):
        for col, value in enumerate(row):
            cell = table.cell(row_index, col)
            cell.text = str(value)
            cell.fill.solid()
            cell.fill.fore_color.rgb = WHITE if row_index % 2 else CREAM
            for paragraph in cell.text_frame.paragraphs:
                for run in paragraph.runs:
                    _set_font(run, 9.5, INK, col == len(row) - 1)
    return table


def _default_plan(asset: dict, params: dict) -> dict:
    category = asset.get("category") or "展台设计"
    style = params.get("style") or "自然原木"
    requirements = params.get("requirements") or "以空间体验、材料质感与可持续设计为核心。"
    return {
        "title": asset.get("title") or f"{style} · {category}设计提案",
        "subtitle": f"{category} · 设计概念 / 材料 / 报价 / 施工",
        "concept": f"以「{style}」为空间基调，用材质、光线与绿植建立温暖自然的第一印象。{requirements[:90]}",
        "keywords": ["自然", "通透", "可持续", "温度感"],
        "zones": [
            {"name": "入口 / 接待", "concept": "低矮前台、品牌背景与花艺前景区，建立第一眼识别。"},
            {"name": "中部 / 陈列", "concept": "原木中岛与分层展台，形成环绕式观看与产品体验。"},
            {"name": "后场 / 焦点", "concept": "整面绿植墙、洗墙灯与木格栅，形成视觉记忆点。"},
            {"name": "洽谈 / 停留", "concept": "半通透围合与柔软织物，保证交流私密性又不封闭。"},
        ],
        "materials": [
            {"name": "浅色橡木饰面", "application": "柜体 / 墙面 / 台面", "note": "FSC 认证基材，工厂预制"},
            {"name": "竹木格栅", "application": "隔断 / 背景", "note": "可拆装重复使用"},
            {"name": "亚麻 / 再生织物", "application": "软包 / 洽谈区", "note": "低挥发、可回收"},
            {"name": "微水泥 / 环保地胶", "application": "地面", "note": "耐磨、易维护"},
            {"name": "绿植 / 花艺", "application": "入口 / 焦点墙", "note": "真实植物与可持续花器"},
            {"name": "LED 轨道灯 / 灯带", "application": "重点照明 / 洗墙", "note": "低能耗、可调光"},
        ],
        "construction": [
            {"step": "现场复尺", "detail": "确认承重柱、梁底、消防通道、电源与地面条件。"},
            {"step": "深化设计", "detail": "输出平面、立面、节点与材料清单，锁定可实施尺寸。"},
            {"step": "工厂预制", "detail": "木作、柜体、格栅工厂加工，控制精度与现场工期。"},
            {"step": "现场安装", "detail": "按先结构、再饰面、后灯光与软装的顺序进场。"},
            {"step": "验收交付", "detail": "检查收口、灯光、植物状态与安全检查，完成交付。"},
        ],
        "quote_note": "概念阶段量级估算，最终以施工图、材料选样与现场条件为准。",
        "_engine": "local",
    }


def _strings(value, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    out = []
    for item in value:
        text = str(item).strip()
        if text:
            out.append(text[:limit])
    return out


def _objects(value, keys: tuple[str, ...], limit: int) -> list[dict]:
    if not isinstance(value, list):
        return []
    out = []
    for item in value:
        if not isinstance(item, dict):
            continue
        row = {key: str(item.get(key) or "").strip()[:220] for key in keys}
        if any(row.values()):
            out.append(row)
    return out[:limit]


def _normalize_plan(raw: dict, defaults: dict) -> dict:
    plan = dict(defaults)
    if not isinstance(raw, dict):
        return plan
    for key in ("title", "subtitle", "concept", "quote_note"):
        value = str(raw.get(key) or "").strip()
        if value:
            plan[key] = value[:400]
    keywords = _strings(raw.get("keywords"), 12)
    if keywords:
        plan["keywords"] = keywords[:4]
    zones = _objects(raw.get("zones"), ("name", "concept"), 4)
    if zones:
        plan["zones"] = (zones + defaults["zones"])[:4]
    materials = _objects(raw.get("materials"), ("name", "application", "note"), 6)
    if materials:
        plan["materials"] = (materials + defaults["materials"])[:6]
    construction = _objects(raw.get("construction"), ("step", "detail"), 5)
    if construction:
        plan["construction"] = (construction + defaults["construction"])[:5]
    return plan


def _deepseek_plan(asset: dict, defaults: dict) -> dict | None:
    cfg = models_config.ppt_config()
    if not cfg.enabled:
        return None
    params = (asset.get("meta") or {}).get("params") or {}
    brief = {
        "项目名称": asset.get("title", ""),
        "项目类型": asset.get("category", ""),
        "面积": params.get("area"),
        "规模": params.get("scale"),
        "尺寸": params.get("dimensions"),
        "层高": params.get("ceiling"),
        "遮挡物": params.get("obstructions"),
        "设计风格": params.get("style"),
        "补充需求": params.get("requirements"),
    }
    system = (
        "你是华慕国际的展陈设计提案策划师。请根据项目条件，为一份中文设计提案输出内容。"
        "只返回一个 JSON 对象，不要 markdown、不要解释。JSON 字段必须为："
        "title（提案标题，20字内）、subtitle（副标题）、concept（设计理念，120-180字）、"
        "keywords（4个设计关键词数组）、"
        "zones（4个分区对象数组，每项 name 和 concept）、"
        "materials（6个材料对象数组，每项 name、application、note）、"
        "construction（5个施工对象数组，每项 step、detail）、"
        "quote_note（一句报价说明）。"
        "内容要专业、具体、可落地，围绕设计理念、材料、报价、施工；不要虚构品牌或真实报价数字。"
    )
    try:
        with httpx.Client(timeout=cfg.timeout, follow_redirects=True) as client:
            request = {
                "model": cfg.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": json.dumps(brief, ensure_ascii=False)},
                ],
                "temperature": cfg.temperature,
                "max_tokens": cfg.max_tokens,
                "response_format": {"type": "json_object"},
            }
            response = client.post(
                f"{cfg.base_url.rstrip('/')}/chat/completions",
                headers={
                    "Authorization": f"Bearer {cfg.api_key}",
                    "Content-Type": "application/json",
                },
                json=request,
            )
            if response.status_code == 400:
                request.pop("response_format", None)
                response = client.post(
                    f"{cfg.base_url.rstrip('/')}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {cfg.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=request,
                )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
        content = re.sub(r"^```(?:json)?|```$", "", content.strip(), flags=re.MULTILINE).strip()
        start = content.find("{")
        end = content.rfind("}")
        if start < 0 or end <= start:
            return None
        raw = json.loads(content[start:end + 1])
        plan = _normalize_plan(raw, defaults)
        plan["_engine"] = "deepseek"
        print("[ppt] DeepSeek content generated")
        return plan
    except Exception as error:
        print(f"[ppt] DeepSeek fallback: {type(error).__name__}: {error}")
        return None


def generate_ppt(asset: dict, source_image: Path | None, output_path: Path) -> Path:
    meta = asset.get("meta") or {}
    params = meta.get("params") or {}
    category = asset.get("category") or "展台设计"
    area = float(params.get("area") or 100)
    style = params.get("style") or "自然原木"
    requirements = params.get("requirements") or "以空间体验、材料质感与可持续设计为核心。"
    source_title = meta.get("reference_title") or ""
    default_plan = _default_plan(asset, params)
    plan = _deepseek_plan(asset, default_plan) or default_plan
    title = plan.get("title") or asset.get("title") or f"{category}概念方案"
    subtitle = plan.get("subtitle") or f"{category} · 设计概念 / 材料 / 报价 / 施工"
    concept = [item.strip() for item in re.split(r"(?<=[。！？；])\s*", plan.get("concept") or "") if item.strip()][:5]
    if not concept:
        concept = [default_plan["concept"]]
    keywords = plan.get("keywords") or ["自然", "通透", "可持续", "温度感"]
    points = [(item.get("name") or "", item.get("concept") or "") for item in (plan.get("zones") or [])][:4]
    materials = [
        [item.get("name") or "", item.get("application") or "", item.get("note") or ""]
        for item in (plan.get("materials") or [])
    ][:6]
    steps_data = [
        (item.get("step") or "", item.get("detail") or "")
        for item in (plan.get("construction") or [])
    ][:5]

    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    # Cover
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    background = slide.background.fill
    background.solid()
    background.fore_color.rgb = FOREST
    _rect(slide, 0.72, 0.7, 1.1, 0.04, GOLD)
    _textbox(slide, "HUAMU INTERNATIONAL", 0.72, 0.9, 6, 0.3, 10, RGBColor(0xD8, 0xC4, 0x9D), True)
    _textbox(slide, title, 0.72, 1.45, 6.4, 1.4, 34, CREAM, True)
    _textbox(slide, subtitle, 0.75, 2.9, 5.8, 0.4, 14, RGBColor(0xC9, 0xD8, 0xC5))
    _textbox(slide, f"项目面积约 {area:g} m² · {style}", 0.75, 3.45, 5.8, 0.4, 12, RGBColor(0xC9, 0xD8, 0xC5))
    _add_image(slide, source_image, 7.25, 0.85, 5.3, 5.8)
    _textbox(slide, "华慕国际 · AI 设计中心", 0.75, 6.55, 6, 0.35, 11, RGBColor(0xE8, 0xDE, 0xC8))
    _textbox(slide, datetime.now().strftime("%Y.%m.%d"), 11.4, 6.55, 1.2, 0.3, 9, RGBColor(0xE8, 0xDE, 0xC8), False, PP_ALIGN.RIGHT)

    # Overview
    slide = _base_slide(prs, "项目概览", "01 / PROJECT OVERVIEW")
    _add_image(slide, source_image, 0.72, 1.85, 6.7, 4.75)
    _textbox(slide, "空间条件", 7.7, 1.85, 4.2, 0.35, 16, FOREST, True)
    _bullets(slide, _specs(params), 7.7, 2.3, 4.6, 2.5, 13)
    _textbox(slide, "设计目标", 7.7, 4.65, 4.2, 0.35, 16, FOREST, True)
    _textbox(slide, requirements[:120], 7.7, 5.05, 4.6, 1.2, 12, MUTED)
    if source_title:
        _textbox(slide, f"参考作品：{source_title}", 0.75, 6.75, 5.5, 0.25, 9, MUTED)

    # Concept
    slide = _base_slide(prs, "设计理念", "02 / DESIGN CONCEPT")
    _bullets(slide, concept, 0.85, 1.9, 7.5, 4.8, 14)
    _rect(slide, 8.85, 1.95, 3.55, 4.55, CREAM, True)
    _textbox(slide, "设计关键词", 9.1, 2.2, 3.0, 0.3, 13, GOLD, True)
    _textbox(slide, "\n".join(keywords), 9.1, 2.75, 2.9, 2.8, 25, FOREST, True)
    _textbox(slide, "以人的行走、停留与交流为尺度", 9.1, 5.65, 3.0, 0.4, 10, MUTED)

    # Design points
    slide = _base_slide(prs, "分区设计要点", "03 / SPATIAL POINTS")
    for index, (name, copy) in enumerate(points):
        left = 0.75 + (index % 2) * 6.2
        top = 1.9 + (index // 2) * 2.2
        _rect(slide, left, top, 5.75, 1.8, CREAM, True)
        _textbox(slide, f"0{index + 1}", left + 0.28, top + 0.2, 0.8, 0.3, 12, GOLD, True)
        _textbox(slide, name, left + 1.0, top + 0.18, 4.3, 0.35, 16, FOREST, True)
        _textbox(slide, copy, left + 1.0, top + 0.68, 4.35, 0.85, 11, MUTED)

    # Materials
    slide = _base_slide(prs, "材料与工艺", "04 / MATERIALS")
    _table(slide, ["材料", "应用位置", "工艺说明"], materials, 0.75, 1.8, 11.9, 0.55)

    # Quote
    slide = _base_slide(prs, "预算预估", "05 / BUDGET ESTIMATE")
    low, high, rows = _estimate(area, category)
    _textbox(slide, f"参考总价：¥{low:,} – ¥{high:,}", 0.78, 1.7, 7.5, 0.45, 22, FOREST, True)
    _textbox(slide, plan.get("quote_note") or default_plan["quote_note"], 0.78, 2.15, 11, 0.3, 10, MUTED)
    _table(slide, ["费用项", "计价口径", "预估区间"], rows, 0.75, 2.65, 11.9, 0.56)
    _textbox(slide, f"测算面积：约 {area:g} m² · 单方区间：¥{1800 if category == '展台设计' else 1200:,}–¥{2800 if category == '展台设计' else 2000:,}/m²", 0.78, 6.75, 11, 0.25, 9, MUTED)

    # Construction
    slide = _base_slide(prs, "施工与落地", "06 / CONSTRUCTION")
    steps = [
        (f"0{index + 1}", name, detail)
        for index, (name, detail) in enumerate(steps_data)
    ]
    for index, (num, name, copy) in enumerate(steps):
        top = 1.8 + index * 0.95
        _textbox(slide, num, 0.82, top, 0.55, 0.35, 12, GOLD, True)
        _textbox(slide, name, 1.55, top - 0.02, 2.0, 0.35, 15, FOREST, True)
        _textbox(slide, copy, 3.65, top, 8.6, 0.45, 11, MUTED)
        _rect(slide, 0.8, top + 0.55, 11.9, 0.012, LINE)

    # Closing
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    background = slide.background.fill
    background.solid()
    background.fore_color.rgb = FOREST
    _textbox(slide, "让空间成为品牌的第一句话。", 0.9, 2.2, 11.4, 0.8, 30, CREAM, True, PP_ALIGN.CENTER)
    _textbox(slide, "华慕国际 · AI 设计中心", 0.9, 3.3, 11.4, 0.35, 13, RGBColor(0xD8, 0xC4, 0x9D), False, PP_ALIGN.CENTER)
    _rect(slide, 6.05, 4.0, 1.2, 0.035, GOLD)
    _textbox(slide, "设计概念 / 材料 / 报价 / 施工", 0.9, 4.35, 11.4, 0.35, 11, RGBColor(0xC9, 0xD8, 0xC5), False, PP_ALIGN.CENTER)
    engine = "DeepSeek" if plan.get("_engine") == "deepseek" else "本地生成"
    _textbox(slide, f"提案内容生成 · {engine}", 0.9, 5.85, 11.4, 0.3, 9, RGBColor(0x9F, 0xB6, 0xA1), False, PP_ALIGN.CENTER)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))
    return output_path
