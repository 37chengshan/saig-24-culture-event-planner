<p align="center"><img src="docs/icon.svg" width="64" alt=""></p>
<h1 align="center">文化活动策划和报名助手</h1>

把沙龙主题变成一张带报名码的海报，现场扫码签到，散场后直接看出席率与反馈。

[▶ 在线体验](https://culture.citygenius.top/) · [🏠 数命平台总站](https://hub.citygenius.top/) · ▶ 演示视频：待补

## 对照赛题

| 要求 | 实现方式 | 状态 |
| --- | --- | :---: |
| 输入主题，出策划案、宣传文案、海报 | 排期、分工、预算与三种宣传文案可一起修改，海报叠加活动信息和报名二维码。 | ✅ |
| 生成报名表和自动提醒 | 报名后生成三条提醒记录；导入日历可提前两小时提醒。后台派发只更新本地状态，没有短信或邮件送达回执。 | ⚠️ |
| 活动后出一页小结 | 按场次统计报名、到场、评分与反馈，生成可导出的一页小结。 | ✅ |

### 验收标准

| 标准 | 分值 | 实测证据 |
| --- | ---: | --- |
| 策划案可执行 | 35 | [样例策划案](outputs/样例-活动策划案.md)；[连续三轮改稿](docs/images/step3-3turns-refine.png)。 |
| 报名和提醒跑通 | 30 | [报名](docs/images/step4-register.png) → [签到](docs/images/step5-admin-checkin.png)；[日历文件](outputs/样例-活动日历提醒.ics) 含 `TRIGGER:-PT120M`。 |
| 海报可用 | 20 | [1080 × 1620 海报样例](outputs/EVT-SAMPLE-01_poster.png)，打印前请扫码核对目标地址。 |
| 说明完整 | 15 | [一页说明](docs/一页说明.md) 和 [会后小结](outputs/样例-活动后一页小结.md)。 |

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

## 目录结构

```text
.
├── Dockerfile
├── LICENSE
├── README.md
├── data/
│   └── events.db
├── docker-compose.yml
├── docs/
│   ├── architecture.html
│   ├── architecture.png
│   ├── icon.svg
│   ├── images/
│   └── 一页说明.md
├── engine/
│   ├── __init__.py
│   ├── llm_event.py
│   ├── planner.py
│   ├── poster_gen.py
│   ├── qr_pure.py
│   └── registration_db.py
├── outputs/
│   ├── EVT-1218-1521_poster.png
│   ├── EVT-1218-3515_poster.png
│   ├── EVT-1218-3B2B_poster.png
│   ├── EVT-1218-3E4D_poster.png
│   ├── EVT-1218-47AE_poster.png
│   ├── EVT-1218-A4B4_poster.png
│   ├── EVT-1218-CBE2_poster.png
│   ├── EVT-1218-D38A_poster.png
│   ├── EVT-1218-F091_poster.png
│   ├── EVT-1218-FA5A_poster.png
│   ├── EVT-SAMPLE-01_poster.png
│   ├── ai-labels.json
│   ├── 样例-活动后一页小结.md
│   ├── 样例-活动日历提醒.ics
│   └── 样例-活动策划案.md
├── requirements.txt
├── server.py
├── start.bat
├── start.sh
├── tests/
│   └── test_item53.py
└── web/
    ├── app.js
    ├── assets/
    ├── index.html
    └── styles.css
```

## 合规与红线

- **报名信息只用于本活动**：服务端检查单场授权，按活动编号去重，电话和证件号以掩码及去重摘要保存。活动结束后执行匿名化，另行清理导出的名单；演示请用虚构资料。

## 截图

![排期与海报](docs/images/step2-plan-poster.png)

![多轮调整预算](docs/images/step3-3turns-refine.png)

![访客报名](docs/images/step4-register.png)

![签到管理](docs/images/step5-admin-checkin.png)

![会后复盘](docs/images/step6-ai-recap.png)
