"""所有大模型配置集中在这里。

切换底层模型时只需要改：
1. `ACTIVE_LLM` / `ACTIVE_IMAGE` 选择启用的配置；
2. 或直接修改下面的 profile（base_url、model、超时、温度、尺寸等）。

密钥不写在代码里，统一放在 `.env`，通过 `api_key_env` 指定变量名。
"""

from __future__ import annotations

from dataclasses import dataclass

import config


@dataclass(frozen=True)
class LLMConfig:
    label: str
    base_url: str
    model: str
    api_key_env: str
    temperature: float = 0.6
    max_tokens: int = 600
    timeout: float = 60.0
    requires_key: bool = True

    @property
    def api_key(self) -> str:
        return config.env(self.api_key_env, "")

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.model and (self.api_key or not self.requires_key))


@dataclass(frozen=True)
class ImageConfig:
    label: str
    base_url: str
    model: str
    api_key_env: str
    size: str = "1536x1024"
    timeout: float = 180.0
    requires_key: bool = True
    send_n: bool = True
    response_format: str = ""
    watermark: bool | None = None
    aspect_ratio: str = ""
    async_poll: bool = False
    poll_interval: float = 3.0
    poll_timeout: float = 240.0
    task_path: str = "images/generations"

    @property
    def api_key(self) -> str:
        return config.env(self.api_key_env, "")

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.model and (self.api_key or not self.requires_key))


@dataclass(frozen=True)
class VideoConfig:
    label: str
    base_url: str
    model: str
    api_key_env: str
    aspect_ratio: str = "16:9"
    duration: int = 5
    resolution: str = "720p"
    watermark: bool = False
    timeout: float = 120.0
    requires_key: bool = True
    async_poll: bool = True
    poll_interval: float = 5.0
    poll_timeout: float = 600.0
    task_path: str = "videos/generations"
    upload_path: str = "uploads/images"

    @property
    def api_key(self) -> str:
        return config.env(self.api_key_env, "")

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.model and (self.api_key or not self.requires_key))


@dataclass(frozen=True)
class PPTConfig:
    label: str
    base_url: str
    model: str
    api_key_env: str
    temperature: float = 0.5
    max_tokens: int = 2400
    timeout: float = 90.0
    requires_key: bool = True

    @property
    def api_key(self) -> str:
        return config.env(self.api_key_env, "")

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.model and (self.api_key or not self.requires_key))


# ---------------------------------------------------------------------------
# 对话模型（负责把空间条件写成图像提示词）
# ---------------------------------------------------------------------------

LLM_PROFILES = {
    "openai": LLMConfig(
        label="OpenAI",
        base_url="https://api.openai.com/v1",
        model="gpt-4o-mini",
        api_key_env="LLM_API_KEY",
    ),
    "deepseek": LLMConfig(
        label="DeepSeek",
        base_url="https://api.deepseek.com",
        model="deepseek-chat",
        api_key_env="DEEPSEEK_API_KEY",
    ),
    "qwen": LLMConfig(
        label="通义千问",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        model="qwen-plus",
        api_key_env="QWEN_API_KEY",
    ),
    "local": LLMConfig(
        label="本地 OpenAI-compatible 模型",
        base_url="http://127.0.0.1:11434/v1",
        model="qwen2.5:7b",
        api_key_env="LOCAL_LLM_API_KEY",
        requires_key=False,
    ),
}

# 切换对话模型：只改这一行（或新增一个 profile 后把名字填进来）
ACTIVE_LLM = "deepseek"


# ---------------------------------------------------------------------------
# 图像模型（负责真正出图）
# ---------------------------------------------------------------------------

IMAGE_PROFILES = {
    "openai": ImageConfig(
        label="OpenAI Images",
        base_url="https://api.openai.com/v1",
        model="gpt-image-1",
        api_key_env="IMAGE_API_KEY",
        size="1536x1024",
    ),
    "toapis": ImageConfig(
        label="ToAPI · 豆包 Seedream 5.5",
        base_url="https://toapis.cn/v1",
        model="doubao-seedream-5-5",
        api_key_env="TOAPIS_API_KEY",
        size="1K",
        timeout=60.0,
        send_n=True,
        response_format="url",
        aspect_ratio="16:9",
        async_poll=True,
        poll_interval=3.0,
        poll_timeout=240.0,
    ),
    "doubao": ImageConfig(
        label="豆包 Seedream（火山方舟）",
        base_url="https://ark.cn-beijing.volces.com/api/v3",
        model="doubao-seedream-5-0-flash-260915",
        api_key_env="ARK_API_KEY",
        size="2048x1152",
        timeout=180.0,
        send_n=False,
        response_format="url",
        watermark=False,
    ),
    "custom": ImageConfig(
        label="自定义 OpenAI-compatible 图像服务",
        base_url="https://your-image-api.example.com/v1",
        model="your-image-model",
        api_key_env="CUSTOM_IMAGE_API_KEY",
        size="1536x1024",
    ),
}

# 切换图像模型：只改这一行（或新增 profile）
ACTIVE_IMAGE = "toapis"


# ---------------------------------------------------------------------------
# 视频模型（负责把生成图变成第一视角漫游视频）
# ---------------------------------------------------------------------------

VIDEO_PROFILES = {
    "toapis": VideoConfig(
        label="豆包 Seedance 1.0 Pro Fast（ToAPI）",
        base_url="https://toapis.cn/v1",
        model="doubao-seedance-1-0-pro-fast",
        api_key_env="VIDEO_API_KEY",
        aspect_ratio="16:9",
        duration=5,
        resolution="720p",
        watermark=False,
    ),
    "custom": VideoConfig(
        label="自定义视频模型",
        base_url="https://your-video-api.example.com/v1",
        model="",
        api_key_env="VIDEO_API_KEY",
        aspect_ratio="16:9",
        duration=10,
        watermark=False,
    ),
}

# 视频模型接入后，在这里填模型 ID
ACTIVE_VIDEO = "toapis"


PPT_PROFILES = {
    "deepseek": PPTConfig(
        label="DeepSeek 提案内容",
        base_url="https://api.deepseek.com",
        model="deepseek-chat",
        api_key_env="DEEPSEEK_PPT_API_KEY",
        temperature=0.55,
        max_tokens=2600,
        timeout=90.0,
    ),
}

ACTIVE_PPT = "deepseek"


def llm_config() -> LLMConfig:
    return LLM_PROFILES[ACTIVE_LLM]


def image_config() -> ImageConfig:
    return IMAGE_PROFILES[ACTIVE_IMAGE]


def video_config() -> VideoConfig:
    return VIDEO_PROFILES[ACTIVE_VIDEO]


def ppt_config() -> PPTConfig:
    return PPT_PROFILES[ACTIVE_PPT]
