# 文化活动策划和报名助手（#24）

面向中小型文化沙龙与在地活动策划，输入活动主题即可实时生成可落地排期、物料预算、三端无违禁词宣传文案与 1080×1620 AI 双标海报；支持多轮追问迭代修改方案、在线报名与自动 3 段提醒、现场签到核验、会后一键脱敏与 AI 深度复盘小结。

![文化活动策划与多轮修改主界面](docs/images/step3-3turns-refine.png)

| 零假数据空白工作台 | 报名签到与隐私脱敏后台 |
| :---: | :---: |
| ![空白工作台](docs/images/step1-blank.png) | ![管理后台](docs/images/step5-admin-checkin.png) |

---

## 验收标准对照表

> 验收标准与分值严格对照《SAIG 现场赛订单手册》#24 原文：

| 验收标准（手册原文） | 分值 | 我们怎么做到的 | 实测证据 |
| --- | :---: | --- | --- |
| 策划案可执行 | 35 | 调用 DeepSeek Flash 围绕输入主题实时生成分时段排期、物料预算明细、角色分工、应急预案及公众号/小红书/群通知三端文案（内置广告法极限词自动清洗）；支持连续多轮追问在同一方案上精准迭代修改并导出 Markdown 策划案。 | 实测「武汉黎黄陂路冬至胶片摄影与手冲咖啡沙龙」第 1 轮生成 ¥2790/20 席 → 第 2 轮追问压预算至 ¥1200、改 15:00–17:30 → 第 3 轮扩 40 席加雨天室内备选，导出 `.md` 4197B（HTTP 200），见 [3 轮迭代修改实测](docs/images/step3-3turns-refine.png) |
| 报名和提醒跑通 | 30 | 每场活动自动生成在线报名表、唯一签到码、标准 `.ics` 日历导出与 3 段提醒队列（T-24h / T-3h / 开场前）；后台实时同步前台报名，支持发送提醒、填反馈签到与一键脱敏。 | 前台报名「陈知行」即时落库 SQLite 并在后台显示，触发提醒+核验签到后复盘签到率实时更新至 100%，`.ics` 导出 HTTP 200，见 [前台报名](docs/images/step4-register.png) 与 [签到后台](docs/images/step5-admin-checkin.png) |
| 海报可用 | 20 | 调用 Seedream Flash 实时生成主题主视觉（离线降级内置实拍建筑摄影），合成 1080×1620 杂志风竖版海报，自带活动时间/地点/名额/二维码，并自动写入显式角标与 GB 45438-2025 PNG 隐式元数据。 | 生成 1080×1620 PNG（1.88MB，HTTP 200 可直接下载打印），见 [海报与排期预览](docs/images/step2-plan-poster.png) |
| 说明完整 | 15 | 提供 `start.sh`/`start.bat`、Docker Compose、`.env.example`、全按钮实测表与全新目录从零启动截图。 | 见 [全新目录从零启动截图](docs/images/quickstart-terminal.png) 与本 README |

### 红线自查

- **报名信息只用于本活动**：✅ 报名表单强制勾选「仅用于本次活动签到与提醒」（未勾选接口直接返回 HTTP 400 拦截）；不收集真实手机号/身份证；后台内置「会后脱敏 →」一键匿名化清空可识别信息。

---

## 快速开始（三步跑起来）

### 方式一：本地一键启动（推荐）

**1. 准备环境变量**：

```bash
cp .env.example .env
# 编辑 .env，填入 OPENDESIGN_API_KEY、IMAGE_API_BASE、IMAGE_API_KEY
```

**2. 一键启动服务**：

```bash
# macOS / Linux
./start.sh

# Windows
start.bat
```

**3. 浏览器打开**：
- 活动策划与报名端：`http://127.0.0.1:3053/`
- 报名签到与脱敏后台：`http://127.0.0.1:3053/?view=admin`
- 健康检查：`http://127.0.0.1:3053/api/health`
- 默认无需登录账号，首次打开即零假数据的空白工作台。

### 方式二：Docker Compose 一条命令启动

```bash
cp .env.example .env
docker compose up --build
```

### 环境变量说明（`.env.example`）

| 变量名 | 必填 | 默认值 | 说明 |
| --- | :---: | --- | --- |
| `HOST` | 否 | `127.0.0.1` | 监听地址 |
| `PORT` | 否 | `3053` | 监听端口 |
| `OPENDESIGN_API_KEY` | 在线模式必填 | 空 | OpenDesign API Key（或任意 OpenAI 兼容 `LLM_API_KEY`），用于实时策划、多轮追问修改与活动后深度复盘 |
| `LLM_BASE_URL` | 否 | 官方地址 | 自定义兼容 OpenAI 协议的 LLM 网关地址 |
| `LLM_MODEL` | 否 | `deepseek-v4.1-flash-eco` | 对话模型名 |
| `IMAGE_API_BASE` | 在线生图可选 | 空 | 兼容 `/v1/images/generations` 协议的 AI 生图地址；留空自动降级实拍摄影 |
| `IMAGE_API_KEY` | 在线生图可选 | 空 | AI 生图 API Key |
| `IMAGE_MODEL` | 否 | `byte-plus-seedream-5-flash` | 生图模型名 |
| `SAIG_OFFLINE_EVAL` | 否 | `0` | 设为 `1` 强制离线确定性模式 |

![全新目录按 README 从零启动终端实测](docs/images/quickstart-terminal.png)

---

## 网页怎么用

### 第 1 步：空白起步，输入活动主题
打开 `http://127.0.0.1:3053/`，先选择活动日期与预计名额，在输入框输入活动主题（或点左侧参考主题填入），点击发送。

![第 1 步：空白工作台](docs/images/step1-blank.png)

### 第 2 步：实时生成策划案、预算条与 1080×1620 双标海报
系统通过 SSE 实时完成策划案编制、广告法合规自检与 AI 双标海报合成；右栏立即展示 2:3 高清海报、时间轴、预算构成横向比例条及公众号/小红书/群通知三端文案（支持一键复制和下载 PNG / `.md` / `.ics`）。

![第 2 步：首轮方案与双标海报](docs/images/step2-plan-poster.png)

### 第 3 步：连续多轮追问修改方案
无需重头生成，在当前会话继续发指令（如「把总预算压到 1200 元以内，时间改到 15:00-17:30」「名额扩到 40 人并加雨天室内备选」），右侧排期、预算和席位实时更新，刷新浏览器后所有轮次完整保留。

![第 3 步：连续 3 轮追问修改](docs/images/step3-3turns-refine.png)

### 第 4 步：游客在线报名获取签到码
切换到右栏「报名」标签，填写姓名与联系方式并勾选单活动隐私授权后提交，即时生成唯一签到码并写入 SQLite。

![第 4 步：在线报名](docs/images/step4-register.png)

### 第 5 步：后台发送提醒、核验签到与会后脱敏
点击左侧「报名签到后台」，实时看到前台提交的报名记录；可一键触发 3 段提醒、填写现场反馈并完成签到，活动结束后点「会后脱敏 →」彻底匿名化敏感信息。

![第 5 步：报名签到后台](docs/images/step5-admin-checkin.png)

### 第 6 步：一键生成活动后 AI 复盘小结
切到右栏「复盘」标签点击「AI 复盘」，系统结合 SQLite 真实到场率、评分与参与者原话反馈，生成结构化复盘与 3 条下期改进建议。

![第 6 步：AI 深度复盘小结](docs/images/step6-ai-recap.png)

### 第 7 步：开启新对话与历史会话切换
点击左侧栏顶部「新对话」清空中间与右侧画布，开始下一场新活动；所有旧活动按主题去重保存在「历史会话」，随时一键切回完整历史（滚动主内容区时左侧栏始终锁定不动）。

| 新对话空白态 | 滚动到底部侧栏锁定 |
| :---: | :---: |
| ![新对话](docs/images/step7-new-chat.png) | ![侧栏锁定](docs/images/step8-sidebar-sticky.png) |

---

## 部署到服务器

### 1. 云主机运行
使用 `docker compose up -d --build` 或 systemd 托管 `./start.sh`。

### 2. Nginx 反向代理（关闭 SSE 缓冲）与 HTTPS
```nginx
server {
    listen 80;
    server_name events.example.com;

    location / {
        proxy_pass http://127.0.0.1:3053;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 180s;
    }
}
```
使用 Certbot 开启 HTTPS：
```bash
sudo certbot --nginx -d events.example.com
```

### 3. 健康检查接口
- `GET /api/health` 返回 HTTP 200：
  `{"status":"ok","port":3053,"offline_ready":true,"llm_enabled":true,"llm_model":"deepseek-v4.1-flash-eco","image_ai_enabled":true}`

---

## 模型、引擎与评测

### 模型与引擎卡

| 组件 | 模型 / 引擎 | 运行方式 | 输入 → 输出 | 实测指标 |
| --- | --- | --- | --- | --- |
| 活动策划与多轮修改 | `deepseek-v4.1-flash-eco` (`engine/llm_event.py`) | OpenDesign OpenAI 兼容接口（SSE 流式，失败显式提示重试） | 主题或修改指令 + 当前方案 JSON → 排期/预算/三端文案 | 首轮 ~5–11s，多轮迭代 3.6–5.4s |
| 海报主视觉生图 | `byte-plus-seedream-5-flash` + Pillow (`engine/poster_gen.py`) | 云端生图 + 本地 1080×1620 排版双标（无 Key 自动降级实拍图） | 英文视觉提示词 + 活动信息 → 1080×1620 AI 双标 PNG | 输出 1.7–1.9MB 可印 PNG，自动写入 PNG `iTXt`/`tEXt` 元数据 |
| 报名、提醒与脱敏 | SQLite (`engine/registration_db.py`) | 纯本地离线持久化 | 报名/签到/脱敏请求 → 签到码、`.ics` 日历、脱敏状态 | 全按钮端到端实测 15/15 通过 |

### 离线自动化测试

```bash
source .venv/bin/activate
SAIG_OFFLINE_EVAL=1 python3 tests/test_item53.py
```

---

## 目录结构、技术栈与致谢

```text
.
├── server.py                # FastAPI 主服务（SSE 策划/多轮修改、报名、提醒、签到、脱敏、导出）
├── engine/
│   ├── llm_event.py         # DeepSeek Flash 策划、多轮修改、深度复盘与 Seedream 生图
│   ├── poster_gen.py        # 1080×1620 海报排版与自包含 GB 45438-2025 双标识写入
│   ├── planner.py           # 离线兜底策划与广告法极限词清洗
│   └── registration_db.py   # SQLite 报名、签到、3 段提醒、.ics 日历与一键脱敏
├── web/                     # 三栏工作室前端 + 管理后台
├── docs/images/             # 文档截图与实测终端图
├── start.sh / start.bat
├── Dockerfile / docker-compose.yml
├── requirements.txt
└── .env.example
```

- **技术栈**：Python 3.12 · FastAPI · Uvicorn · Pillow · SQLite · SSE 流式前端
- **开源许可证**：[MIT License](LICENSE)
- **致谢与素材声明**：内置离线兜底建筑摄影来源于 Wikimedia Commons（Towerman CC BY-SA 3.0 / Windmemories CC BY-SA 4.0），均已在海报与代码内完整署名。
