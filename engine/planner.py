"""Executable cultural event plan & ad-law-clean promo copy generator (#24)."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

# Ad-law superlative / forbidden words filter (negative-lookahead regex avoids mangling "第一步/第一场/第一时间")
FORBIDDEN_AD_WORDS = [
    "最正宗", "第一", "最强", "最佳", "最好", "顶级", "极品", "国家级唯一", "绝对", "百分百",
    "史无前例", "全网最低", "治愈", "特效", "包治",
]

AD_LAW_REGEX_RULES: list[tuple[str, re.Pattern[str], str]] = [
    ("国家级唯一", re.compile(r"国家级唯一|全国唯一|行业唯一"), "特色"),
    ("最正宗", re.compile(r"最正宗"), "地道"),
    ("全网最低", re.compile(r"全网最低|全城最低|史上最低"), "惠民"),
    ("史无前例", re.compile(r"史无前例|空前绝后"), "难得"),
    (
        "第一",
        re.compile(
            r"第一(?!步|次|天|场|届|期|位|幕|讲|课|集|季|辑|阶段|轮|时间|站|印象|视角|人称|线|手|页|章|节|排|组|批|季度|周|年|层|栋|展厅|环节)"
        ),
        "精选",
    ),
    ("最强", re.compile(r"最强|最牛|最顶尖"), "高水准"),
    ("最佳", re.compile(r"最佳(?!实践|观赏期)"), "优选"),
    ("最好", re.compile(r"最好(?!提前|穿)"), "精选"),
    ("顶级", re.compile(r"顶级|顶尖级"), "高品质"),
    ("极品", re.compile(r"极品"), "精品"),
    ("绝对", re.compile(r"绝对(?!值|零度)"), "充分"),
    ("百分百", re.compile(r"百分百|100%\s*(?:必得|包过|有效|治愈)"), "用心"),
    ("包治", re.compile(r"包治百病|包治"), "舒缓"),
    ("治愈", re.compile(r"治愈(?!系)"), "放松"),
    ("特效", re.compile(r"特效(?!药)"), "特色"),
]


def sanitize_ad_copy(text: str) -> tuple[str, list[str]]:
    found: list[str] = []
    cleaned = text
    for label, pattern, replacement in AD_LAW_REGEX_RULES:
        if pattern.search(cleaned):
            found.append(label)
            cleaned = pattern.sub(replacement, cleaned)
    return cleaned, found


def generate_event_plan(
    *,
    theme: str,
    event_date: str = "2026-12-26",
    start_time: str = "14:00",
    end_time: str = "16:30",
    venue: str = "江岸区黎黄陂路·巴公房子一楼庭院及平和打包厂",
    capacity: int = 30,
    host: str = "江岸区墨以文化",
    audience: str = "汉口在地文化爱好者、文创青年及周边市民",
) -> dict[str, Any]:
    """Generate an executable, minute-by-minute cultural event plan + multi-channel promo copy."""
    clean_theme, _ = sanitize_ad_copy(theme.strip() or "江岸老街·百年红砖拓印与城市漫步沙龙")

    # Parse start time for accurate timetable
    try:
        t0 = datetime.strptime(f"{event_date} {start_time}", "%Y-%m-%d %H:%M")
    except ValueError:
        t0 = datetime(2026, 12, 26, 14, 0)

    def _slot(offset_min: int, dur_min: int) -> str:
        s = t0 + timedelta(minutes=offset_min)
        e = s + timedelta(minutes=dur_min)
        return f"{s.strftime('%H:%M')}–{e.strftime('%H:%M')}"

    schedule = [
        {"time": _slot(-30, 30), "phase": "场地布设与签到准备", "owner": "场务组（1人）", "detail": "摆放签到立牌、核验报名码、分发街区手绘折页与饮用水。"},
        {"time": _slot(0, 15), "phase": "开场破冰与主题导览", "owner": "主理人（1人）", "detail": f"围绕「{clean_theme}」介绍江岸老街建筑脉络、活动流程与安全须知。"},
        {"time": _slot(15, 50), "phase": "老街实景漫步与史实讲解", "owner": "文化讲师（1人）", "detail": "沿黎黄陂路—巴公房子—平和打包厂步行导览，结合公开档案讲述建筑原貌与历史故事。"},
        {"time": _slot(65, 55), "phase": "在地手作体验 / 主题共创工坊", "owner": "讲师 + 场务", "detail": "分组体验红砖纹样拓印、老街明信片盖章与文创灵感速写，每人完成 1 件可带走纪念作。"},
        {"time": _slot(120, 20), "phase": "作品分享与合照留念", "owner": "主理人", "detail": "自愿分享当日收获（合照前征求肖像出镜同意），引导扫码填写 1 分钟匿名满意度反馈。"},
        {"time": _slot(140, 10), "phase": "撤场复原与数据归档", "owner": "场务组", "detail": "清点剩余物料、复原场地，活动结束后 7 日内脱敏归档报名联系方式。"},
    ]

    materials = [
        {"item": "活动指引立牌与签到台卡", "spec": "A4 300g白卡", "qty": "3 套", "est_cost_cny": 90},
        {"item": "江岸老街手绘折页与明信片空白卡", "spec": "148×100mm", "qty": f"{capacity + 5} 份", "est_cost_cny": 180},
        {"item": "拓印工具包（宣纸、拓包、环保印泥、印章）", "spec": "2人共用1组", "qty": f"{max(8, capacity // 2)} 组", "est_cost_cny": 360},
        {"item": "手持无线扩音器与备用电池", "spec": "室内外通用", "qty": "2 套", "est_cost_cny": 0},
        {"item": "饮用水、纸巾与应急医药包", "spec": "常温瓶装", "qty": f"{capacity + 10} 份", "est_cost_cny": 120},
    ]
    total_budget = sum(m["est_cost_cny"] for m in materials)

    roles = [
        {"role": "主理人 / 控场", "headcount": 1, "duties": "把控时间节点、串场互动、统筹应急响应。"},
        {"role": "文化讲师 / 体验指导", "headcount": 1, "duties": "史实讲解（严守公开出处）、指导手作体验。"},
        {"role": "场务 / 签到与拍摄", "headcount": 1, "duties": "扫码核销签到、物料补给、过程记录与会后小结收集。"},
    ]

    contingency = [
        "雨雪大风预案：提前 12 小时通过自动提醒队列通知调整至室内空间（巴公房子一楼展厅/平和打包厂室内工坊），步行环节改为建筑图纸沙龙。",
        "人数超额/爽约预案：报名上限锁死并开启 5 位候补席；T-24h 与 T-2h 自动发送行前提醒确认到场。",
        "隐私与安全预案：报名信息严格限定本活动签到与提醒使用；现场准备急救包，明确疏散通道。",
    ]

    promo_wechat = (
        f"【周末江岸小聚｜{clean_theme}】\n"
        f"在黎黄陂路的法桐树影与百年清水红砖之间，用两个半小时走读老汉口建筑细节，亲手印制一张属于自己的老街文创明信片。\n"
        f"• 时间：{event_date} {start_time}–{end_time}\n"
        f"• 地点：{venue}\n"
        f"• 规模：限 {capacity} 位（免费预约，报满即止）\n"
        f"• 隐私承诺：报名信息仅用于本次活动签到与行前提醒，活动后脱敏归档。"
    )
    promo_xhs = (
        f"周末去哪逛？来江岸老街参加「{clean_theme}」吧！\n"
        f"边走边听巴公房子、黎黄陂路、平和打包厂的真实建筑故事，还能现场亲手做红砖纹样拓印带回家～\n"
        f"时间：{event_date} {start_time} | 地点：{venue} | 限额 {capacity} 人\n"
        f"#武汉周末去哪儿 #江岸老街 #黎黄陂路 #巴公房子 #城市漫步 #墨以文化"
    )
    promo_notice = (
        f"【活动通知】{host}将于 {event_date} {start_time} 在{venue}举办「{clean_theme}」，"
        f"面向{audience}开放 {capacity} 个预约名额。欢迎扫码或在线登记参与。"
    )

    promo_wechat, w1 = sanitize_ad_copy(promo_wechat)
    promo_xhs, w2 = sanitize_ad_copy(promo_xhs)
    promo_notice, w3 = sanitize_ad_copy(promo_notice)

    return {
        "theme": clean_theme,
        "host": host,
        "event_date": event_date,
        "start_time": start_time,
        "end_time": end_time,
        "venue": venue,
        "capacity": capacity,
        "audience": audience,
        "schedule": schedule,
        "materials": materials,
        "estimated_budget_cny": total_budget,
        "roles": roles,
        "contingency": contingency,
        "promo_copy": {
            "wechat": promo_wechat,
            "xiaohongshu": promo_xhs,
            "community_notice": promo_notice,
            "ad_law_filtered": list(set(w1 + w2 + w3)),
        },
    }


def plan_to_markdown(plan: dict[str, Any]) -> str:
    lines = [
        f"# 活动执行策划案：{plan['theme']}",
        "",
        f"- **主办方**：{plan['host']}",
        f"- **时间**：{plan['event_date']} {plan['start_time']}–{plan['end_time']}",
        f"- **地点**：{plan['venue']}",
        f"- **面向人群**：{plan['audience']}（上限 {plan['capacity']} 人）",
        f"- **预计物料成本**：¥{plan['estimated_budget_cny']}（不含场地）",
        "",
        "## 一、执行流程时刻表",
        "| 时间 | 环节 | 负责分工 | 执行要点 |",
        "|---|---|---|---|",
    ]
    for s in plan["schedule"]:
        lines.append(f"| {s['time']} | {s['phase']} | {s['owner']} | {s['detail']} |")

    lines += ["", "## 二、物料与预算清单", "| 物料 | 规格 | 数量 | 预估费用（元） |", "|---|---|---|---:|"]
    for m in plan["materials"]:
        lines.append(f"| {m['item']} | {m['spec']} | {m['qty']} | {m['est_cost_cny']} |")

    lines += ["", "## 三、最小执行分工（3 人即可落地）"]
    for r in plan["roles"]:
        lines.append(f"- **{r['role']}（{r['headcount']}人）**：{r['duties']}")

    lines += ["", "## 四、应急与合规预案"]
    for c in plan["contingency"]:
        lines.append(f"- {c}")

    lines += [
        "",
        "## 五、多渠道宣传文案（已过广告法极限词过滤）",
        "### 公众号/社群文案",
        plan["promo_copy"]["wechat"],
        "",
        "### 小红书笔记文案",
        plan["promo_copy"]["xiaohongshu"],
    ]
    return "\n".join(lines) + "\n"
