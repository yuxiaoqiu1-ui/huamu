# 华慕 AI 设计中心

基于 **FastAPI + LangGraph** 的展陈设计工作台。登录后进入功能区：**首页 / 作品库、文生图、图生视频、生成 PPT**；管理员额外拥有第五个功能区 **生成资产**，集中查看所有用户生成的图片、视频和 PPT。

管理员可以上传、删除展台与室内设计作品；客户只能浏览作品，选中一款后可带入文生图，也可以不选参考、直接填写空间条件生成。文生图由独立的 LangGraph 智能体处理，拥有仅限「文生图」的专属提示词。

![作品库](docs/preview-gallery.webp)

| 文生图 | 登录页 |
| :---: | :---: |
| ![文生图](docs/preview-text-to-image.webp) | ![登录页](docs/preview-login.webp) |

## 功能

### 登录与角色

- 全屏展台照片 + 单一半透明登录卡片，保留「一键登录」。
- 服务端区分两种角色：
  - **管理员**：浏览、上传、删除作品，使用文生图。
  - **客户**：浏览作品、选择参考、使用文生图，不能上传或删除。
- 权限由后端校验，前端只负责隐藏按钮。

### 首页 / 作品库

- 预置 6 张展台与室内设计作品，支持「全部 / 展台设计 / 室内设计 / 视频 / PPT」筛选。
- 作品库支持图片、视频、PPT 三种媒体；视频可播放，PPT 可下载。
- 管理员支持**批量上传图片**：一次选择多张 JPG / PNG / WebP（单张最大 12 MB，一次最多 20 张），可逐张修改名称、分类，也可统一设置分类；删除会同时移除文件。
- 管理员有独立的「上传视频」入口（MP4 / WebM，最大 200 MB，可上传封面）和「上传 PPT」入口（.pptx，最大 50 MB，可上传封面）；它们直接进入作品库，不进入生成资产区。
- 管理员也可以从「生成资产」把用户生成的图片、视频、PPT 选择加入作品库；发布按钮会明确显示「加入图片/视频/PPT 作品库」，媒体类型由资产自动识别。
- 从生成资产发布时不再询问设计分类：直接沿用资产自身的设计分类和媒体类型，一键加入作品库；批量发布也按每条资产自动判断。
- 管理员手动上传视频/PPT时仍需选择设计分类，因为上传文件本身不包含设计分类信息。
- 客户只读；每张卡片下方有「按此类型设计」，点击后跳转到文生图，并通过 `?ref=<id>` 自动带入所选作品。
- 点击作品图、参考图或生成结果可打开大图灯箱：支持左右切换、键盘方向键、Esc 关闭、点击空白处关闭和下载原图。
- 每张作品有爱心点赞：每个登录用户每张图只能赞一次，再次点击取消，卡片显示总点赞数。
- 卡片上有不可点击的「生成」计数，只有选择该作品作为参考并成功生成图片后才 +1。
- 作品整体按生成次数降序排名，次数相同按点赞数降序；卡片显示 `NO.x`，点赞后排名会实时更新。
- 作品元数据保存在 `DATABASE_URL` 指向的 SQLite 数据库（默认 `data/huamu.db`）；图片、视频、PPT、封面分别保存在 `data/gallery/` 下的 `images/`、`videos/`、`ppts/`、`posters/`。

![批量上传](docs/preview-batch-upload.webp)

![图片灯箱](docs/preview-lightbox.webp)

### 生成资产（管理员第五功能区）

- 所有用户和管理员生成的图片、视频、PPT 都会进入「生成资产」，仅管理员可见；
- 支持「全部 / 展台设计 / 室内设计 / 视频 / PPT」筛选；
- 显示生成人、分类、状态、生成时间和失败原因；
- 图片/视频可预览，PPT 可下载；
- 已完成资产可选择「加入作品库」；加入成功后会自动从「生成资产」移除，作品库保留独立副本；
- 每张资产卡片有独立删除按钮；
- 支持勾选/全选当前筛选，进行**批量删除**或**批量加入作品库**；
- 批量加入直接使用各资产自己的媒体类型和原设计分类；已发布和未完成的资产会跳过；
- 删除已发布资产时会同时从作品库移除，删除前会二次确认；有视频/PPT 任务正在处理时不允许删除；
- 首次启动会把 `data/generations/` 中已有的生成图片回填进资产库；
- 发布成功的资产不再留在「生成资产」中；作品库副本独立存在，之后删除作品库条目不会影响生成资产（因为源资产已按发布规则移除）。

客户端没有「生成资产」入口，也没有权限访问该页面。

### 我的产品（客户端，导航最后）

- 客户端左侧「我的产品」位于导航最后，只展示自己生成完成的图片、视频、PPT；
- 页面只读，不提供删除、发布、编辑等操作，只能查看大图/播放视频/下载 PPT；
- 点击生成后提示“完成后会出现在我的产品”；
- 生成完成后「我的产品」菜单出现红色未读气泡，数字为新增完成数量；
- 进入「我的产品」后标记已读，气泡清零；后续新完成内容重新累计；
- 客户端是否查看，不影响管理员在「生成资产」看到全部生成内容。

![生成资产](docs/preview-assets.webp)

### 图片生成后的视频与自动 PPT

- 文生图成功生成图片后，结果区新增「生成视频」按钮；
- 点击后弹出确认框，提示将消耗视频生成额度（**当前仅提醒，不扣减次数，不写额度数据库**）；
- 确认后后台创建两个任务：
  - 第一视角空间漫游视频：根据图片分类自动使用展台/室内第一视角提示词，明确无文字、无水印、无 logo；
  - 自动设计提案 PPT：由当前图片和设计参数生成，包含设计理念、材料、报价估算、施工计划；
- PPT 的内容由 DeepSeek 生成，排版由本地 `python-pptx` 完成，输出真实 `.pptx` 文件；DeepSeek 不可用时自动回退到内置内容；
- 结果区会显示视频/PPT 任务状态，完成后可直接播放/下载；
- 视频模型已接入 ToAPI 的 `doubao-seedance-1-0-pro-fast`，首帧图生视频、5 秒、无水印；

![第一视角视频帧](docs/preview-video.webp)
- 生成资产会同步出现在管理员第五功能区。

### 图生视频 / 生成 PPT（独立入口）

- 左侧「图生视频」「生成 PPT」已启用，不再只是占位页；
- 两个页面都有「添加图片」：
  - 客户端优先从「我的产品」选择自己生成完成的图片；
  - 管理员优先从「生成资产」选择已生成图片；
  - 如果列表没有合适图片，再使用下方「手动上传」作为兜底；
- 手动上传图片需要填写名称和设计分类，图片会作为一个图片资产保存，之后可以直接用于视频/PPT；
- 图生视频页选择图片后生成第一视角漫游视频，同时自动生成 PPT；
- 生成 PPT 页选择图片后只生成设计提案 PPT；
- 生成任务完成后进入「我的产品」或管理员「生成资产」，浏览器刷新后可以重新从产品中选图继续，不依赖文生图页面内存状态。

### 任务状态与功能区切换

- 侧边栏和页面内功能链接改为 SPA 导航，不再整页刷新；
- 在文生图生成过程中切换到作品库、生成资产、我的产品等区域，生成请求不会中断；
- 返回文生图时保留生成结果、视频/PPT 后台任务状态和完成后的播放/下载入口；
- 文生图结果与视频/PPT 任务会按用户写入浏览器本地状态，刷新页面后可以恢复；
- 图生视频与 PPT 本身由后台任务执行，切换页面后会继续生成，任务状态可恢复；
- 管理员端使用同一套状态保留逻辑，生成中的任务仍可在「生成资产」查看。

### 文生图

- 从作品库带入参考作品，或直接进入 `/text-to-image` 不选参考。
- 表单字段：空间类型、使用目的、面积、规模、长宽尺寸、层高、遮挡物、设计风格、补充需求。
- 生成后展示概念方案、空间参数、参考作品、可下载图片和智能体提示词。
- 生成结果区可直接创建第一视角视频，并自动生成设计提案 PPT；管理员统一在「生成资产」查看和发布。

### 智能体

```text
LangGraph: START -> prepare -> design_agent -> render -> END
```

- `design_agent` 使用专属系统提示词，只负责把展陈需求转写为文生图提示词；遇到图生视频、PPT、报价等请求会明确拒绝。
- 对话模型和图像模型全部在 `models_config.py` 中配置；填好 `.env` 里的密钥后，由 `ACTIVE_LLM` / `ACTIVE_IMAGE` 决定实际使用哪一套。
- 未配置对话模型时使用内置规则提示词；未配置图像模型时由本地 SVG 概念生成器输出方案板，界面会标注「概念方案」。
- 图像与提示词会保存到 `data/generations/`，记录中保留智能体系统提示词、生成提示词和完整参数。

## 演示账号

| 角色 | 账号 | 密码 |
| --- | --- | --- |
| 管理员 | `admin` | `Huamu@2026` |
| 客户 | `client` | `Huamu@2026` |

以上是 `.env.example` 模板中的默认值；实际以项目根目录 `.env` 为准。登录页的「一键登录」默认以管理员身份进入；客户使用 `.env` 中配置的客户账号登录。页面不回显任何账号密码。

## 快速开始

需要 Python 3.10+（已在 3.14 上验证）。

```bash
cd 华慕国际
cp .env.example .env      # 项目内已有一份 .env，可跳过
# 编辑 .env：数据库地址、账号密码、大模型密钥
.venv/bin/uvicorn main:app --reload
```

打开 <http://127.0.0.1:8000>，登录后进入作品库。

从零安装：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

## 配置

### 配置分层

| 文件 | 作用 |
| --- | --- |
| `.env` | 本地环境变量与密钥：数据库地址、账号密码、`SESSION_SECRET`、各家大模型 API Key。**不要提交到 Git。** |
| `.env.example` | 可提交的模板；新环境复制为 `.env` 后填写。 |
| `config.py` | 统一加载 `.env`，供应用读取配置；同时解析数据库路径。 |
| `models_config.py` | **所有大模型配置**：provider、base_url、model、超时、温度、最大 token、图像尺寸和密钥变量名；切换底层模型只改这里。 |

### 账号、数据库与会话

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./data/huamu.db` | 作品库数据库连接；当前数据层使用 SQLite |
| `ADMIN_USERNAME` | `admin` | 管理员账号（不区分大小写） |
| `ADMIN_PASSWORD` | `Huamu@2026` | 管理员密码 |
| `ADMIN_DISPLAY_NAME` | `管理员` | 管理员展示名 |
| `CLIENT_USERNAME` | `client` | 客户账号 |
| `CLIENT_PASSWORD` | `Huamu@2026` | 客户密码 |
| `CLIENT_DISPLAY_NAME` | `客户` | 客户展示名 |
| `SESSION_SECRET` | 自动生成 | 会话签名密钥；未设置时生成 `.session_secret`（权限 0600） |
| `QUICK_LOGIN` | `1` | 是否启用管理员一键登录；**生产环境请设为 `0`** |
| `TRUST_PROXY` | `0` | 反向代理后设为 `1`，读取 `X-Forwarded-Proto` / `X-Forwarded-For` |

### 大模型密钥与切换

模型地址、模型名、温度、超时、图像尺寸都集中在 `models_config.py`；`.env` 只放各家密钥：

| 变量 | 用途 |
| --- | --- |
| `LLM_API_KEY` | OpenAI 对话模型密钥 |
| `DEEPSEEK_API_KEY` | DeepSeek 对话模型密钥 |
| `QWEN_API_KEY` | 通义千问（DashScope 兼容接口）密钥 |
| `LOCAL_LLM_API_KEY` | 本地 OpenAI-compatible 模型密钥（可空） |
| `IMAGE_API_KEY` | OpenAI 图像模型密钥 |
| `ARK_API_KEY` | 火山方舟（豆包 Seedream）图像模型密钥 |
| `TOAPIS_API_KEY` | ToAPI 图像服务密钥（当前默认出图通道） |
| `CUSTOM_IMAGE_API_KEY` | 自定义图像服务密钥 |
| `VIDEO_API_KEY` | 视频模型密钥（ToAPI Seedance） |
| `DEEPSEEK_PPT_API_KEY` | DeepSeek PPT 内容生成密钥（当前启用） |
| `PPT_API_KEY` | 旧 ToAPI PPT key（暂未使用） |

切换示例（只改 `models_config.py`）：

```python
ACTIVE_LLM = "deepseek"     # openai / deepseek / qwen / local
ACTIVE_IMAGE = "toapis"     # openai / toapis / doubao / custom
ACTIVE_VIDEO = "toapis"     # 视频模型已启用
```

然后在 `.env` 填入 `DEEPSEEK_API_KEY` 即可；不需要改 `main.py` 或智能体代码。新增模型时在 `LLM_PROFILES` / `IMAGE_PROFILES` 里加一条配置即可。

> **重要：DeepSeek / OpenAI 等对话模型只负责写提示词，不能直接生成图片。** 真正的图片由 `IMAGE_PROFILES` 中的图像模型生成；未配置图像模型 Key 时，系统会输出本地 SVG 概念方案，而不是照片级效果图。DeepSeek 本身没有图像生成接口。

当前默认出图使用 ToAPI 的 `doubao-seedream-5-5` 模型：Base URL 为 `https://toapis.cn/v1`，在 `.env` 填 `TOAPIS_API_KEY`，`ACTIVE_IMAGE = "toapis"`。ToAPI 是异步任务接口，后端会在提交后轮询任务状态并下载结果图片。

视频配置在 `models_config.py` 的 `VIDEO_PROFILES` / `ACTIVE_VIDEO` 中，当前使用 ToAPI `doubao-seedance-1-0-pro-fast`，通过首帧图片上传 + 异步轮询生成；默认 `watermark=False`、`aspect_ratio=16:9`、`duration=5`、`resolution=720p`。

PPT 内容生成使用 DeepSeek：`.env` 中配置 `DEEPSEEK_PPT_API_KEY`，`models_config.py` 的 `PPT_PROFILES["deepseek"]` / `ACTIVE_PPT` 控制模型；DeepSeek 负责生成设计理念、分区、材料与施工内容，`python-pptx` 负责排版和报价表。

备用方案：火山方舟的 `doubao` 图像配置默认模型为 `doubao-seedream-5-0-flash-260915`，需要在[火山方舟控制台](https://console.volcengine.com/ark)开通对应 Seedream 图像模型后才能调用；仅创建 API Key 不等于已开通图像模型。

> 未配置图像模型时，功能仍可使用，输出为带「CONCEPT / 概念方案」标识的本地 SVG 方案板，适合界面演示和流程验证。密钥只在服务端读取，不会发送到浏览器。修改 `.env` 或 `models_config.py` 后请重启服务。

### 数据库

- 默认使用 SQLite：`DATABASE_URL=sqlite:///./data/huamu.db`。
- 作品库元数据在 `gallery_items` 表，图片仍在 `data/gallery/images/`。
- 首次启动自动建表并写入 6 条种子作品；`meta.seeded` 标记防止用户清空后再次自动写入。
- 当前数据层只实现了 SQLite；如需 MySQL / PostgreSQL，需要替换 `store.py` 的数据访问层并安装对应驱动，`DATABASE_URL` 已在 `.env` 中预留。

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/login` | 账号密码登录 |
| `POST` | `/api/quick-login` | 管理员一键登录（受 `QUICK_LOGIN` 控制） |
| `GET` | `/api/config` | 前端配置（一键登录开关） |
| `GET` | `/api/me` | 当前用户与角色 |
| `POST` | `/api/logout` | 退出登录 |
| `GET` | `/api/gallery` | 作品列表与当前用户是否管理员 |
| `GET` | `/api/gallery/{id}` | 单件作品 |
| `POST` | `/api/gallery` | 管理员上传单张图片（原始图片字节） |
| `POST` | `/api/gallery/batch` | 管理员批量上传（multipart：`files`、`titles`、`categories`） |
| `POST` | `/api/gallery/{id}/like` | 点赞 / 取消点赞，返回最新点赞数和排名 |
| `POST` | `/api/gallery/video` | 管理员上传视频（multipart：`file`、`poster`、`title`、`category`） |
| `POST` | `/api/gallery/ppt` | 管理员上传 PPT（multipart：`file`、`poster`、`title`、`category`） |
| `DELETE` | `/api/gallery/{id}` | 管理员删除作品 |
| `POST` | `/api/generate/text-to-image` | 文生图智能体生成 |
| `GET` | `/api/selectable-images` | 视频/PPT 选图：客户端返回我的产品图片，管理员返回全部生成图片 |
| `POST` | `/api/select-images/upload` | 手动上传一张图片并作为可选图片资产 |
| `POST` | `/api/generate/video` | 为生成图或选中的图片资产创建第一视角视频 + 自动 PPT 任务 |
| `POST` | `/api/generate/ppt` | 为选中的图片资产生成 PPT |
| `GET` | `/api/my-products` | 客户端查看自己生成完成的产品 |
| `GET` | `/api/my-products/unread` | 客户端未读产品数量 |
| `POST` | `/api/my-products/read` | 客户端标记我的产品已读 |
| `GET` | `/api/assets` | 管理员查看全部生成资产 |
| `GET` | `/api/assets/{id}` | 查看单个生成资产（管理员或资产所有者） |
| `GET` | `/api/assets/{id}/file` | 访问/下载资产文件 |
| `GET` | `/api/assets/{id}/poster` | 访问资产封面 |
| `POST` | `/api/assets/{id}/publish` | 管理员把生成资产加入作品库 |
| `DELETE` | `/api/assets/{id}` | 管理员单独删除生成资产（已发布会同步移除作品库） |
| `POST` | `/api/assets/batch-delete` | 管理员批量删除生成资产 |
| `POST` | `/api/assets/batch-publish` | 管理员批量加入作品库 |
| `GET` | `/media/gallery/{filename}` | 登录后访问作品图片 |
| `GET` | `/media/gallery/videos/{filename}` | 登录后访问作品视频 |
| `GET` | `/media/gallery/ppts/{filename}` | 登录后下载作品 PPT |
| `GET` | `/media/gallery/posters/{filename}` | 登录后访问视频/PPT 封面 |
| `GET` | `/media/generations/{filename}` | 登录后访问生成结果 |
| `GET` | `/healthz` | 健康检查 |

文生图请求示例：

```bash
curl -i -b cookies.txt -X POST http://127.0.0.1:8000/api/generate/text-to-image \
  -H 'Content-Type: application/json' \
  -d '{
    "reference_id": "seed-1",
    "space_type": "展台设计",
    "purpose": "品牌展示",
    "area": 120,
    "scale": "中型",
    "dimensions": "6m × 9m",
    "ceiling": "3.5m",
    "obstructions": "左侧有承重柱",
    "style": "自然原木",
    "requirements": "中岛陈列、洽谈区、可持续材料"
  }'
```

`reference_id` 可为 `null`，表示不选择参考作品。

响应包含：

- `generation.image_url`
- `generation.prompt`（智能体生成的图像提示词）
- `generation.agent_prompt`（专属系统提示词）
- `generation.engine`（`concept-svg` 或 `api:<model>`）
- `generation.notice`（如未配置图像模型时的说明）

## 目录结构

```text
华慕国际/
├── .env                       # 本地密钥与数据库（Git 忽略）
├── .env.example               # 可提交的环境变量模板
├── config.py                  # 加载 .env、应用配置、数据库路径
├── models_config.py           # 所有大模型配置与切换入口
├── main.py                    # FastAPI 路由、页面、作品库与生成接口
├── auth.py                    # 账号、角色、密码哈希、会话令牌、限流
├── store.py                   # SQLite 作品库、种子数据、媒体路径
├── agents/
│   ├── __init__.py
│   ├── text_to_image.py       # LangGraph 文生图智能体 + SVG 概念生成器
│   ├── ppt_agent.py           # DeepSeek 内容 + python-pptx 排版
│   └── video_agent.py         # ToAPI Seedance 首帧图生视频适配器
├── templates/
│   ├── login.html
│   └── app.html               # 登录后工作台（含生成资产第五区）
├── static/
│   ├── css/login.css
│   ├── css/app.css
│   ├── js/login.js
│   ├── js/app.js
│   ├── images/booth-*.webp
│   └── favicon.svg
├── data/
│   ├── huamu.db               # SQLite 作品库 + 生成资产（首次启动自动生成）
│   ├── gallery/images/        # 作品图片（种子 + 上传）
│   ├── gallery/videos/        # 作品视频
│   ├── gallery/ppts/          # 作品 PPT
│   ├── gallery/posters/       # 视频/PPT 封面
│   ├── assets/videos/         # 生成的待发布视频
│   ├── assets/ppts/           # 自动生成的 PPT
│   ├── assets/posters/        # 生成资产封面
│   └── generations/           # 文生图结果与记录
├── docs/                      # 预览图
├── test_main.http
├── requirements.txt
└── README.md
```

## 作品库与生成结果

- 图片上传只接受 JPG、PNG、WebP，服务端通过文件头校验，限制 12 MB；视频限制 200 MB，PPT 限制 50 MB。
- 媒体文件需要登录后访问，不能直接公开访问。
- 删除作品会删除元数据和对应图片文件。
- 作品元数据存在 `DATABASE_URL` 指向的 SQLite；生成资产在 `generated_assets` 表，文生图结果与 JSON 记录落在 `data/generations/`，视频/PPT 落在 `data/assets/`。
- `generated_assets` 连接文生图结果、视频任务、PPT 任务和作品库发布关系；历史生成图片会自动回填。
- 本地 SQLite + 文件存储适合单机演示；多实例部署建议替换为 PostgreSQL/MySQL + 对象存储。

## 测试

启动服务：

```bash
.venv/bin/uvicorn main:app --reload
```

用 PyCharm 打开 `test_main.http` 逐条运行，或：

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/login
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/dashboard   # 未登录 303
```

## 生产部署提示

- 修改 `ADMIN_PASSWORD` / `CLIENT_PASSWORD`，设置强随机 `SESSION_SECRET`，并设置 `QUICK_LOGIN=0`。
- 一键登录会绕过密码校验，只适用于演示环境。
- 使用 HTTPS；HTTPS 下会话 Cookie 会自动加 `Secure`。
- 账号当前保存在进程内，接入真实用户体系时请替换 `auth.USERS`。
- 登录限流为进程内计数；多 worker / 多实例建议改用 Redis。
- 作品库为本地 SQLite + 文件，多实例部署请替换为生产数据库 + 对象存储。
- 文生图接口会调用外部模型；请在服务端配置密钥、设置调用限额与内容审核，并遵循模型服务商的数据政策；模型切换统一改 `models_config.py`。
- 当前没有生成频率限制；正式上线前建议按用户 / IP 增加配额。
- 图像模型和 LLM 均可选；不配置时仍可使用本地概念方案完成流程演示。

## 后续扩展

- 视频模型已接入并完成完整流程测试；如需更换视频模型，在 `models_config.py` 修改 `VIDEO_PROFILES["toapis"].model` 或新增 profile。
- PPT 内容已接入 DeepSeek；如更换内容模型，修改 `PPT_PROFILES` / `ACTIVE_PPT`。
- 「图生视频」「生成 PPT」现在既可手动选图，也可从文生图结果区直接进入；管理员统一在「生成资产」查看。
- PPT 当前由 DeepSeek 生成内容、`python-pptx` 排版；若接入专门的 AI PPT 服务，可在 `agents/ppt_agent.py` 替换实现，资产/发布流程不变。
