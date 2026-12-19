#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

export PUBLIC_EVENT_BASE_URL="${PUBLIC_EVENT_BASE_URL:-https://culture.citygenius.top}"

PY_BIN=".venv/bin/python"
if [ ! -x "$PY_BIN" ]; then
  PY_BIN="$(command -v python3.12 || command -v python3)"
fi

"$PY_BIN" - <<'PY'
from __future__ import annotations

import json
import os
from pathlib import Path

from engine.planner import generate_event_plan, plan_to_markdown
from engine.poster_gen import generate_event_poster
from engine.registration_db import (
    DB_PATH,
    checkin_attendee,
    create_event,
    dispatch_due_reminders,
    generate_ics,
    generate_post_event_summary,
    get_conn,
    get_event,
    init_db,
    register_attendee,
)

ROOT = Path.cwd().resolve()
OUT = ROOT / "outputs"
OUT.mkdir(parents=True, exist_ok=True)
PUBLIC_BASE = (os.environ.get("PUBLIC_EVENT_BASE_URL") or "https://culture.citygenius.top").strip().rstrip("/")

for p in OUT.glob("EVT-*_poster.png"):
    if p.name not in ("EVT-SAMPLE-01_poster.png", "EVT-DEMO-02_poster.png"):
        p.unlink(missing_ok=True)

init_db(DB_PATH)
conn = get_conn(DB_PATH)
conn.executescript(
    """
    DELETE FROM reminders;
    DELETE FROM registrations;
    DELETE FROM events;
    DELETE FROM sqlite_sequence WHERE name IN ('events', 'registrations', 'reminders');
    """
)
conn.commit()
conn.close()

plan1 = generate_event_plan(
    theme="黎黄陂路冬夜蓝调手冲咖啡交流夜",
    event_date="2026-12-28",
    start_time="19:30",
    end_time="21:30",
    venue="江岸区青岛路10号·平和打包厂 2F 中庭",
    capacity=36,
    host="江岸区墨以文化",
)
plan1["poster_subtitle"] = "百年工业红砖庭院 · 冬夜手冲风味品鉴 · 邻里音乐雅集"
chat1 = [
    {
        "q": "黎黄陂路冬夜蓝调手冲咖啡交流夜 36 人，12月28日晚在平和打包厂2F",
        "note": f"已为「黎黄陂路冬夜蓝调手冲咖啡交流夜」生成完整执行方案：2026-12-28 19:30–21:30，地点位于江岸区青岛路10号·平和打包厂 2F 中庭，限额 36 人，共 {len(plan1['schedule'])} 段流程、{len(plan1['materials'])} 项物料清单（总预算 ¥{plan1['estimated_budget_cny']}）。",
        "steps": [
            {"title": "活动要素解析与广告法极限词核验", "sub": "2026-12-28 19:30–21:30 · 限额 36 人 · 极限词 0 检出", "status": "已通过"},
            {"title": "分时段执行排期与物料预算编制", "sub": f"{len(plan1['schedule'])} 段流程 · {len(plan1['materials'])} 项物料 · 预算 ¥{plan1['estimated_budget_cny']}", "status": "已完成"},
            {"title": "1080×1620 公网真码海报与电子票通道合成", "sub": f"扫码域名 {PUBLIC_BASE}", "status": "已合成"},
        ],
        "elapsed": 1150,
        "budget": plan1["estimated_budget_cny"],
        "budgetLimit": 0,
        "cap": 36,
        "dateOnly": "2026-12-28",
        "timeRange": "19:30–21:30",
        "venue": plan1["venue"],
        "adFilteredCount": 0,
        "degraded": False,
    }
]
ev1 = create_event(plan1, poster_rel="EVT-SAMPLE-01_poster.png", event_code="EVT-SAMPLE-01", chat_history=chat1, db_path=DB_PATH)
meta1 = generate_event_poster(
    plan1,
    OUT / "EVT-SAMPLE-01_poster.png",
    event_code="EVT-SAMPLE-01",
    event_id=ev1["id"],
    base_url=PUBLIC_BASE,
)

attendees1 = [
    ("林清", "13871236219", "420102199605182341", True, 5, "平和打包厂二楼灯光与手冲咖啡氛围极好，蓝调选曲很有老汉口冬夜韵味。"),
    ("陈默", "13971083045", "", True, 5, "扫码领电子票入场不到十秒，冲煮分享环节干货满满。"),
    ("周予安", "13627145890", "", True, 5, "行前提醒很贴心，认识了同住黎黄陂路附近的咖啡同好。"),
    ("苏晚", "13545091823", "", False, None, ""),
    ("沈知行", "18627039412", "", False, None, ""),
]
for name, ph, idc, do_ci, rating, fb in attendees1:
    r = register_attendee(ev1["id"], name, "", True, phone=ph, id_card=idc, db_path=DB_PATH)
    if do_ci:
        checkin_attendee(r["registration"]["id"], rating=rating, feedback=fb, db_path=DB_PATH)
dispatch_due_reminders(ev1["id"], db_path=DB_PATH)

plan2 = generate_event_plan(
    theme="巴公房子（1901–1910）百年红砖拓印与街巷走读沙龙",
    event_date="2026-12-30",
    start_time="14:30",
    end_time="17:00",
    venue="江岸区黎黄陂路·巴公房子一楼庭院",
    capacity=36,
    host="江岸区墨以文化",
)
chat2 = [
    {
        "q": "巴公房子（1901–1910）百年红砖拓印与街巷走读沙龙 36 人",
        "note": f"已为「巴公房子（1901–1910）百年红砖拓印与街巷走读沙龙」生成完整执行方案：限额 36 人，物料预算 ¥{plan2['estimated_budget_cny']}。",
        "steps": [
            {"title": "活动要素解析与合规核验", "sub": "2026-12-30 14:30–17:00 · 限额 36 人", "status": "已通过"},
            {"title": "排期、预算与公网真码海报合成", "sub": f"扫码域名 {PUBLIC_BASE}", "status": "已完成"},
        ],
        "elapsed": 980,
        "budget": plan2["estimated_budget_cny"],
        "budgetLimit": 0,
        "cap": 36,
        "dateOnly": "2026-12-30",
        "timeRange": "14:30–17:00",
        "venue": plan2["venue"],
        "adFilteredCount": 0,
        "degraded": False,
    }
]
ev2 = create_event(plan2, poster_rel="EVT-DEMO-02_poster.png", event_code="EVT-DEMO-02", chat_history=chat2, db_path=DB_PATH)
generate_event_poster(
    plan2,
    OUT / "EVT-DEMO-02_poster.png",
    event_code="EVT-DEMO-02",
    event_id=ev2["id"],
    base_url=PUBLIC_BASE,
)
for name, ph in [("许知远", "13720194831"), ("陆星河", "15927183042")]:
    r2 = register_attendee(ev2["id"], name, "", True, phone=ph, db_path=DB_PATH)
    checkin_attendee(r2["registration"]["id"], rating=5, feedback="巴公房子1901–1910建筑史考据严谨，拓印体验很棒。", db_path=DB_PATH)
dispatch_due_reminders(ev2["id"], db_path=DB_PATH)

ev1_full = get_event(ev1["id"], DB_PATH)
sum1 = generate_post_event_summary(ev1["id"], DB_PATH)
(OUT / "样例-活动策划案.md").write_text(plan_to_markdown(plan1), encoding="utf-8")
(OUT / "样例-活动后一页小结.md").write_text(sum1["markdown"], encoding="utf-8")
(OUT / "样例-活动日历提醒.ics").write_text(generate_ics(ev1_full), encoding="utf-8")

manifest_p = OUT / "ai-labels.json"
if manifest_p.is_file():
    try:
        raw_m = json.loads(manifest_p.read_text(encoding="utf-8"))
        items = raw_m if isinstance(raw_m, list) else raw_m.get("items", [])
        kept = []
        for it in items:
            if not isinstance(it, dict):
                continue
            fn = Path(str(it.get("file") or it.get("filename") or "")).name
            if fn and (OUT / fn).is_file():
                it["file"] = f"outputs/{fn}"
                kept.append(it)
        manifest_p.write_text(json.dumps({"items": kept}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass

print(json.dumps({
    "reset": "ok",
    "events_seeded": 2,
    "primary_event": ev1["event_code"],
    "primary_qr_url": meta1.get("qr_url"),
    "registered": ev1_full["registered_count"],
    "checked_in": ev1_full["checked_in_count"],
}, ensure_ascii=False))
PY
