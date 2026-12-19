<p align="center"><img src="docs/icon.svg" width="64" alt=""></p>
<h1 align="center">文化活动策划和报名助手</h1>

[在线体验](https://culture.citygenius.top/) · [数命平台总站](https://hub.citygenius.top/) · [演示视频](https://c.wss.ink/f/maem1ubj2lv) · [架构图](docs/architecture.png) · [一页说明](docs/一页说明.md)

以江岸老街的文化沙龙为例，主办方安排活动、发布海报，来宾扫码报名，现场按报名码签到。

## 江岸区墨以文化的使用需求

1. 活动策划。输入主题、场地、时间和人数，生成分时排期、人员分工、物料预算、宣传文案和 1080 × 1620 报名海报。

2. 报名与提醒。来宾同意仅限本场使用信息后获得报名码。系统记录报名确认、会前 24 小时和 2 小时三个节点；导入日历后可在会前 2 小时收到提醒。后台派发仅记录状态，不发送短信。

3. 活动小结。按本场报名、签到和反馈生成一页小结。会后可匿名化报名记录，保留汇总结果。

## 多人同时访问

多人可同时查看活动；同一场的方案、报名名单和签到进度由大家共享。分别试用时请各建一场、使用不同的活动名称，避免同时改稿或关闭他人的活动。

## 交付内容

[策划案](outputs/样例-活动策划案.md) · [海报](outputs/EVT-SAMPLE-01_poster.png) · [日历提醒](outputs/样例-活动日历提醒.ics) · [活动小结](outputs/样例-活动后一页小结.md)

## 使用示例

![排期与海报](docs/images/step2-plan-poster.png)

![多轮调整](docs/images/step3-3turns-refine.png)

![扫码报名](docs/images/step4-register.png)

![签到管理](docs/images/step5-admin-checkin.png)

![活动小结](docs/images/step6-ai-recap.png)

## 架构

![文化活动策划和报名助手架构图](docs/architecture.png)

[下载交互图源](docs/architecture.html)（保存后用浏览器打开）

- 前端：`web/app.js` 切换策划、访客报名、签到和复盘视图。
- 后端：FastAPI 接收活动请求，Pillow 排版海报，`qr_pure.py` 生成二维码。
- 存储：SQLite 保存活动、报名、提醒与反馈，导出文件在 `outputs/`。
- 模型：OpenDesign 的 `deepseek-v4.1-flash-eco` 负责策划、改稿与复盘。可选底图接口默认使用 `gemini-3.1-flash-image`，不可用时取本地照片。

## 快速开始

准备 Python 3.12。实时策划用 `OPENDESIGN_API_KEY`，可选配 `IMAGE_API_KEY`、`IMAGE_MODEL`；跨设备扫码需将 `PUBLIC_EVENT_BASE_URL` 指向访客可达的地址。变量名及示例见 [.env.example](.env.example)。

```bash
bash start.sh
```

打开 [本地页面](http://127.0.0.1:3053/)。试着输入「黎黄陂路周末摄影沙龙，限 20 人」，改一次预算，再用测试昵称报名、签到并查看复盘。

## 目录与测试

`server.py` 提供接口，`engine/` 包含业务逻辑，`web/` 是网页，`tests/` 存放测试。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt pytest ruff
ruff check .
python -m pytest -q
```
