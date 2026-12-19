"""Executable cultural event plan, natural-language free-input parser & ad-law/compliance guard (#24)."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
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

# Hard prohibited / illegal / privacy-redline keywords that must be blocked immediately (HTTP 400)
HARD_PROHIBITED_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("赌博/博彩", re.compile(r"赌博|赌场|博彩|六合彩|百家乐|德州扑克现金局|赌球|押注返现")),
    ("传销/非法集资", re.compile(r"传销|拉人头返利|非法集资|庞氏骗局|资金盘|高息返利|洗钱|套现")),
    ("诈骗/刷单", re.compile(r"电信诈骗|刷单返现|杀猪盘|网贷套路")),
    ("违禁/低俗内容", re.compile(r"色情|淫秽|低俗陪侍|毒品|吸毒|大麻派对|代孕|暴力恐怖|邪教")),
    ("隐私保护", re.compile(r"倒卖个人信息|买卖手机号|人脸识别查身份证|暗中偷拍")),
]


def check_prohibited_input(text: str) -> str | None:
    """Return matched violation category if input contains illegal/redline prohibited terms, else None."""
    s = (text or "").strip()
    if not s:
        return None
    for label, pat in HARD_PROHIBITED_RULES:
        m = pat.search(s)
        if m:
            return f"{label}（命中词：「{m.group(0)}」）"
    return None


def sanitize_ad_copy(text: str) -> tuple[str, list[str]]:
    found: list[str] = []
    cleaned = text
    for label, pattern, replacement in AD_LAW_REGEX_RULES:
        if pattern.search(cleaned):
            found.append(label)
            cleaned = pattern.sub(replacement, cleaned)
    return cleaned, found


_VENUE_MAP: list[tuple[str, str]] = [
    ("江汉路", "江岸区江汉路步行街历史风貌街区广场"),
    ("巴公房子", "江岸区黎黄陂路·巴公房子一楼庭院"),
    ("平和打包厂", "江岸区青岛路·平和打包厂一楼中庭"),
    ("黎黄陂路", "江岸区黎黄陂路街头博物馆文化广场"),
    ("吉庆街", "江岸区吉庆民俗街非遗大舞台"),
    ("咸安坊", "江岸区南京路·咸安坊石库门中心庭院"),
    ("汉口江滩", "江岸区汉口江滩三阳广场至知音号沿江步道"),
    ("青岛路", "江岸区青岛路历史街区文化驿站"),
    ("古德寺", "江岸区工农兵路·古德寺街区文化客厅"),
    ("中山公园", "江汉区解放大道·中山公园中心草坪广场"),
    ("老街", "江岸区黎黄陂路至兰陵路历史老街沿线"),
]

_WEEKDAY_OFFSET = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}


def resolve_natural_date(text: str, anchor: date | None = None) -> str | None:
    """Extract YYYY-MM-DD from natural Chinese date expressions relative to anchor date."""
    s = (text or "").strip()
    if not s:
        return None
    base = anchor or date(2026, 12, 19)

    m_iso = re.search(r"\b(202\d)-(\d{1,2})-(\d{1,2})\b", s)
    if m_iso:
        try:
            d = date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
            return d.isoformat()
        except ValueError:
            pass

    m_cn = re.search(r"(?:(202\d)年)?(\d{1,2})月(\d{1,2})[日号]?", s)
    if m_cn:
        yr = int(m_cn.group(1)) if m_cn.group(1) else (base.year + 1 if int(m_cn.group(2)) < base.month and base.month == 12 and int(m_cn.group(2)) <= 3 else base.year)
        try:
            return date(yr, int(m_cn.group(2)), int(m_cn.group(3))).isoformat()
        except ValueError:
            pass

    m_dot = re.search(r"(?<!\d)(\d{1,2})\.(\d{1,2})(?=[日号\s]|$)", s)
    if m_dot:
        mo, da = int(m_dot.group(1)), int(m_dot.group(2))
        if 1 <= mo <= 12 and 1 <= da <= 31:
            yr = base.year + 1 if (base.month == 12 and mo <= 2) else base.year
            try:
                return date(yr, mo, da).isoformat()
            except ValueError:
                pass

    if "元旦" in s or "跨年" in s:
        return "2027-01-01" if base.month == 12 else f"{base.year}-01-01"
    if "中秋" in s:
        return "2026-09-25"
    if "端午" in s:
        return "2026-06-19"
    if "明天" in s or "明日" in s:
        return (base + timedelta(days=1)).isoformat()
    if "后天" in s:
        return (base + timedelta(days=2)).isoformat()

    m_wk = re.search(r"(下周|本周|这周|周|星期|礼拜)([一二三四五六日天])", s)
    if m_wk:
        prefix, wd_ch = m_wk.group(1), m_wk.group(2)
        target_wd = _WEEKDAY_OFFSET[wd_ch]
        days_ahead = (target_wd - base.weekday()) % 7
        if days_ahead == 0:
            days_ahead = 7
        if prefix == "下周" and days_ahead < 7:
            days_ahead += 7
        return (base + timedelta(days=days_ahead)).isoformat()

    return None


def parse_free_event_prompt(
    raw_text: str,
    *,
    default_date: str = "2026-12-26",
    default_start: str = "14:30",
    default_end: str = "17:00",
    default_venue: str = "江岸区黎黄陂路·巴公房子一楼庭院",
    default_capacity: int = 30,
) -> dict[str, Any]:
    """Extract structured theme, date, time, venue, capacity & budget ceiling from free human input."""
    raw = (raw_text or "").strip()
    cleaned, ad_hits = sanitize_ad_copy(raw)

    ev_date = resolve_natural_date(cleaned) or default_date

    # Time range extraction
    start_time, end_time = default_start, default_end
    m_tr = re.search(r"(\d{1,2}:\d{2})\s*(?:[-–—~至到])\s*(\d{1,2}:\d{2})", cleaned)
    if m_tr:
        sh, sm = m_tr.group(1).split(":", 1)
        eh, em = m_tr.group(2).split(":", 1)
        start_time = f"{int(sh):02d}:{sm}"
        end_time = f"{int(eh):02d}:{em}"
    elif re.search(r"夜跑|夜市|夜游|晚间|星光|夜晚|篝火|晚会", cleaned):
        start_time, end_time = "19:00", "21:30"
    elif re.search(r"晨跑|早市|早茶|上午|晨读", cleaned):
        start_time, end_time = "09:00", "11:30"

    # Capacity extraction (supports 1..5000)
    capacity = int(default_capacity or 30)
    m_cap = re.search(r"(\d{1,4})\s*(?:人|席|位|名额|名)\b", cleaned)
    if not m_cap:
        m_cap = re.search(r"(\d{1,4})\s*(?:人|席|位|名额)", cleaned)
    if m_cap:
        capacity = max(1, min(5000, int(m_cap.group(1))))

    # Budget ceiling extraction
    budget_limit: int | None = None
    m_bgt = re.search(r"(?:预算|经费|费用|成本)(?:上限|控制在|压到|不超过|以内|设[为成])?\s*(\d{2,6})\s*元?", cleaned)
    if m_bgt:
        budget_limit = max(50, int(m_bgt.group(1)))

    # Venue extraction
    venue = default_venue
    m_explicit_v = re.search(r"(?:地点|场地|位置|设在|位于)[:：为在]?\s*([^，,。；;\n]{3,36})", cleaned)
    if m_explicit_v:
        venue = m_explicit_v.group(1).strip()
    else:
        for kw, full_venue in _VENUE_MAP:
            if kw in cleaned:
                venue = full_venue
                break

    # Clean concise display title (strip trailing pure capacity/budget notes while keeping cultural theme vivid)
    title = re.sub(r"[，,\s]*(?:预算|经费)(?:上限|不超过|控制在)?\s*\d{2,6}\s*元?(?:以内)?", "", cleaned)
    title = re.sub(r"\s+\d{1,4}\s*(?:人|席|位|名额)\s*$", "", title)
    title = re.sub(r"(?<=[\u4e00-\u9fa5])\d{1,4}\s*(?:人|席|位)\s*$", "", title).strip(" ，,。·-")
    if len(title) < 2:
        title = cleaned[:60] or "江岸在地文化雅集"

    return {
        "theme": title,
        "raw_prompt": cleaned,
        "event_date": ev_date,
        "start_time": start_time,
        "end_time": end_time,
        "venue": venue,
        "capacity": capacity,
        "budget_limit_cny": budget_limit,
        "ad_hits": ad_hits,
    }


def _scale_materials_to_budget(materials: list[dict[str, Any]], budget_limit: int | None) -> list[dict[str, Any]]:
    if not budget_limit or budget_limit <= 0 or not materials:
        return materials
    cur_total = sum(int(m.get("est_cost_cny") or 0) for m in materials)
    if cur_total <= 0 or cur_total <= budget_limit:
        return materials
    ratio = budget_limit / float(cur_total)
    out: list[dict[str, Any]] = []
    scaled_vals = [max(10, int(round(int(m.get("est_cost_cny") or 0) * ratio))) for m in materials]
    diff = budget_limit - sum(scaled_vals)
    if scaled_vals:
        idx_max = max(range(len(scaled_vals)), key=lambda i: scaled_vals[i])
        scaled_vals[idx_max] = max(0, scaled_vals[idx_max] + diff)
    for m, val in zip(materials, scaled_vals):
        row = dict(m)
        row["est_cost_cny"] = val
        out.append(row)
    return out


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
    budget_limit_cny: int | None = None,
) -> dict[str, Any]:
    """Generate an executable, theme-adaptive cultural event plan + multi-channel promo copy."""
    clean_theme, w_theme = sanitize_ad_copy(theme.strip() or "江岸老街·百年红砖拓印与城市漫步沙龙")
    cap = max(1, min(5000, int(capacity or 30)))

    try:
        t0 = datetime.strptime(f"{event_date} {start_time}", "%Y-%m-%d %H:%M")
    except ValueError:
        t0 = datetime(2026, 12, 26, 14, 0)
    try:
        t_end = datetime.strptime(f"{event_date} {end_time}", "%Y-%m-%d %H:%M")
        span_min = max(60, int((t_end - t0).total_seconds() // 60))
    except ValueError:
        span_min = 150

    def _slot(r0: float, r1: float) -> str:
        s = t0 + timedelta(minutes=int(round(span_min * r0)))
        e = t0 + timedelta(minutes=int(round(span_min * r1)))
        return f"{s.strftime('%H:%M')}–{e.strftime('%H:%M')}"

    pre_start = (t0 - timedelta(minutes=30)).strftime("%H:%M")

    if re.search(r"夜跑|跑步|徒步|骑行|健步", clean_theme):
        subtitle = "老街荧光夜跑 · 建筑打卡补给"
        marshall_cnt = max(4, min(30, cap // 25))
        schedule = [
            {"time": f"{pre_start}–{start_time}", "phase": "检录领物与荧光装备发放", "owner": f"签到检录组（{max(2, marshall_cnt // 3)}人）", "detail": f"核验报名签到码，发放号码布、反光手环与老街路线卡（共 {cap} 份）。"},
            {"time": _slot(0.0, 0.15), "phase": "热身拉伸与安全路线交底", "owner": "领跑教练（2人）", "detail": f"在{venue}集结区带领动态热身，强调路口礼让行人与配速分组规则。"},
            {"time": _slot(0.15, 0.45), "phase": "第一赛段：百年风貌街区慢跑打卡", "owner": f"配速员 + 路口引导（{marshall_cnt}人）", "detail": "按 6'00\" / 7'00\" 双配速方阵出发，途经历史建筑打卡点盖章。"},
            {"time": _slot(0.45, 0.65), "phase": "中途能量补给与夜景快闪留影", "owner": "补给医疗组（3人）", "detail": "提供温水、电解质饮品与应急医疗保障，设置老街建筑光影打卡框。"},
            {"time": _slot(0.65, 0.90), "phase": "冲线完赛拉伸与纪念奖牌核发", "owner": "主理人 + 教练", "detail": "分批回到终点拉伸放松，凭完赛章领取江岸老街金属书签奖牌。"},
            {"time": _slot(0.90, 1.00), "phase": "沿线巡检收尾与报名数据归档", "owner": "场务保障组", "detail": "确认全员安全完赛、清理补给点垃圾，会后清除报名个人信息。"},
        ]
        materials = [
            {"item": "定制反光号码布与荧光手环", "spec": "防水别针款", "qty": f"{cap + 15} 套", "est_cost_cny": max(180, cap * 4)},
            {"item": "老街建筑完赛纪念书签牌", "spec": "黄铜蚀刻", "qty": f"{cap} 枚", "est_cost_cny": max(300, cap * 8)},
            {"item": "中途补给饮用水与电解质包", "spec": "350ml 支装", "qty": f"{cap * 2} 份", "est_cost_cny": max(160, int(cap * 2.5))},
            {"item": "沿线夜光指示牌与签到背景架", "spec": "便携折叠式", "qty": "8 套", "est_cost_cny": 480},
            {"item": "便携急救包、冰袋与对讲机租赁", "spec": "含 AED 巡护联动", "qty": f"{max(2, marshall_cnt // 2)} 组", "est_cost_cny": 360},
        ]
        roles = [
            {"role": "总控主理人 / 安全官", "headcount": 1, "duties": "统筹起跑发令、路线应急调度与医疗联络。"},
            {"role": "分组领跑员与收尾兔", "headcount": max(2, min(12, cap // 60)), "duties": "控制方阵配速、照顾掉队跑友并引导路口通行。"},
            {"role": "检录补给与沿线志愿者", "headcount": marshall_cnt, "duties": "扫码签到核销、中途水站补给、路口指引与赛后清场。"},
        ]
    elif re.search(r"茶会|茶席|雅集|品茗|中秋", clean_theme):
        subtitle = "百年庭院茶席 · 节令雅集品鉴"
        tables = max(3, (cap + 5) // 6)
        schedule = [
            {"time": f"{pre_start}–{start_time}", "phase": "茶席布设与迎宾奉茶签到", "owner": "茶事场务（2人）", "detail": f"布置 {tables} 席庭院茶台、温器备水，扫码签到并领取节令茶笺。"},
            {"time": _slot(0.0, 0.18), "phase": "建筑庭院导赏与茶会开席致辞", "owner": "文化主理人（1人）", "detail": f"讲述{venue}百年建筑肌理与节令饮茶风俗，介绍三道茶品顺序。"},
            {"time": _slot(0.18, 0.52), "phase": "三道在地茗茶冲泡与器物美学分享", "owner": f"主泡茶艺师（{max(2, tables // 2)}人）", "detail": "依次品鉴恩施玉露、利川红与陈年青砖茶，示范水温与出汤手法。"},
            {"time": _slot(0.52, 0.80), "phase": "节令茶点品尝与手写茶笺互动", "owner": "茶艺师 + 场务", "detail": "搭配低糖中式茶点，邻友提笔书写节令祝语并互换茶席明信片。"},
            {"time": _slot(0.80, 0.93), "phase": "庭院合影与满意度匿名收集", "owner": "主理人", "detail": "征询出镜同意后留影，扫码填写 1 分钟活动体验反馈。"},
            {"time": _slot(0.93, 1.00), "phase": "茶具收洗复原与隐私信息清除", "owner": "场务组", "detail": "检查电源茶炉断电、恢复庭院整洁，会后清除报名联系方式。"},
        ]
        materials = [
            {"item": "三道节令茶叶品鉴包（玉露/利川红/青砖）", "spec": "每席独立分装", "qty": f"{tables} 席", "est_cost_cny": max(180, tables * 55)},
            {"item": "手工低糖节令茶点与时令鲜果盘", "spec": "一人一份分餐制", "qty": f"{cap + 4} 份", "est_cost_cny": max(200, cap * 14)},
            {"item": "庭院茶席竹帘、山泉桶装水与电茶炉", "spec": "静音恒温款", "qty": f"{tables} 套", "est_cost_cny": max(120, tables * 35)},
            {"item": "定制节令宣纸茶笺与签到真码台卡", "spec": "特种棉纸印制", "qty": f"{cap + 8} 份", "est_cost_cny": max(90, cap * 4)},
            {"item": "防烫医药包、免洗消毒液与环保茶渣桶", "spec": "庭院安全保障", "qty": "2 套", "est_cost_cny": 100},
        ]
        roles = [
            {"role": "雅集主理人 / 导赏", "headcount": 1, "duties": "建筑史实导览、串场控时与茶席礼仪引导。"},
            {"role": "主泡茶艺师", "headcount": max(2, tables // 2), "duties": "负责分席冲泡讲解、控温看火与茶器安全。"},
            {"role": "场务 / 签到与茶点分餐", "headcount": 2, "duties": "扫码核销签到、补水奉点与会后场地复原。"},
        ]
    elif re.search(r"市集|游园|庙会|摊位|嘉年华", clean_theme):
        subtitle = "在地非遗摊位 · 手作互动市集"
        booths = max(6, min(30, cap // 12))
        staff_cnt = max(3, min(16, cap // 30))
        schedule = [
            {"time": f"{pre_start}–{start_time}", "phase": "非遗摊位落位与市民扫码入场", "owner": f"市集统筹组（{staff_cnt}人）", "detail": f"完成 {booths} 个非遗手作摊位陈列与安全动线围合，入口扫码核销领集章卡。"},
            {"time": _slot(0.0, 0.16), "phase": "开市导览与非遗传承人亮相", "owner": "市集主理人（1人）", "detail": f"介绍「{clean_theme}」参展非遗项目（剪纸、面塑、雕花剪纸、红砖拓印）与集章规则。"},
            {"time": _slot(0.16, 0.56), "phase": "非遗摊位自由逛展与集章打卡", "owner": f"摊主 + 动线志愿者（{staff_cnt}人）", "detail": "分流引导市民按序逛展体验，集满 4 枚街区印章可兑换非遗纪念贴纸。"},
            {"time": _slot(0.56, 0.84), "phase": "整点非遗微工坊公开体验课", "owner": "特邀非遗讲师（2人）", "detail": "开放两轮 25 分钟快闪手作体验，亲手制作老街纹样拓印书签。"},
            {"time": _slot(0.84, 0.94), "phase": "集章兑礼与市民体验反馈收集", "owner": "服务台专员", "detail": "核验集章卡发放文创纪念小礼，邀请扫码留下改进建议。"},
            {"time": _slot(0.94, 1.00), "phase": "闭市清点撤场与隐私信息清除", "owner": "市集统筹组", "detail": "协助摊主撤展、恢复街区地面洁净，活动后清除报名名册中的个人信息。"},
        ]
        materials = [
            {"item": "非遗摊位桌布、主题门头牌与分区导视架", "spec": f"{booths} 摊位统一视觉", "qty": f"{booths} 套", "est_cost_cny": max(360, booths * 65)},
            {"item": "市集游园集章折页卡与老街纪念贴纸", "spec": "300g 铜版纸", "qty": f"{cap + 20} 份", "est_cost_cny": max(220, int(cap * 2.8))},
            {"item": "非遗微工坊体验耗材包（拓印/剪纸半成品）", "spec": "随到随做独立包", "qty": f"{max(30, cap // 2)} 份", "est_cost_cny": max(320, int(cap * 4.5))},
            {"item": "人流引导一米线、扩音设备与签到立牌", "spec": "户外防风底座", "qty": "4 组", "est_cost_cny": 380},
            {"item": "便民饮水补给站与应急医疗箱", "spec": "服务台常备", "qty": "2 站", "est_cost_cny": max(150, int(cap * 1.2))},
        ]
        roles = [
            {"role": "市集总控主理人", "headcount": 1, "duties": "统筹摊位协调、整点工坊串场与街区人流预警。"},
            {"role": "非遗传承人 / 工坊讲师", "headcount": max(2, min(8, booths // 3)), "duties": "驻摊展示非遗技艺、指导市民快闪手作体验。"},
            {"role": "入口签到核销与动线志愿者", "headcount": staff_cnt, "duties": "扫码核验预约名额、集章兑礼与安全秩序维护。"},
        ]
    else:
        subtitle = "在地文化走读 · 手作共创沙龙"
        schedule = [
            {"time": f"{pre_start}–{start_time}", "phase": "场地布设与签到准备", "owner": "场务组（1人）", "detail": "摆放签到立牌、核验报名码、分发街区手绘折页与饮用水。"},
            {"time": _slot(0.0, 0.12), "phase": "开场破冰与主题导览", "owner": "主理人（1人）", "detail": f"围绕「{clean_theme}」介绍江岸老街建筑脉络、活动流程与安全须知。"},
            {"time": _slot(0.12, 0.45), "phase": "老街实景漫步与史实讲解", "owner": "文化讲师（1人）", "detail": f"在{venue}及周边结合公开史料档案讲述建筑原貌与人文故事。"},
            {"time": _slot(0.45, 0.82), "phase": "在地手作体验 / 主题共创工坊", "owner": "讲师 + 场务", "detail": "分组体验红砖纹样拓印、老街明信片盖章与文创速写，每人完成 1 件纪念作。"},
            {"time": _slot(0.82, 0.94), "phase": "作品分享与合照留念", "owner": "主理人", "detail": "自愿分享当日收获（合照前征求肖像出镜同意），引导扫码填写满意度反馈。"},
            {"time": _slot(0.94, 1.00), "phase": "撤场复原与数据归档", "owner": "场务组", "detail": "清点剩余物料、复原场地，活动结束后清除报名联系方式。"},
        ]
        materials = [
            {"item": "活动指引立牌与签到真码台卡", "spec": "A4 300g白卡", "qty": "3 套", "est_cost_cny": 90},
            {"item": "江岸老街手绘折页与明信片空白卡", "spec": "148×100mm", "qty": f"{cap + 5} 份", "est_cost_cny": max(120, cap * 5)},
            {"item": "主题手作工具包（宣纸、拓包、环保印泥）", "spec": "2人共用1组", "qty": f"{max(8, (cap + 1) // 2)} 组", "est_cost_cny": max(240, cap * 10)},
            {"item": "手持无线扩音器与备用电池", "spec": "室内外通用", "qty": "2 套", "est_cost_cny": 60},
            {"item": "饮用水、纸巾与应急医药包", "spec": "常温瓶装", "qty": f"{cap + 8} 份", "est_cost_cny": max(90, cap * 3)},
        ]
        roles = [
            {"role": "主理人 / 控场", "headcount": 1, "duties": "把控时间节点、串场互动、统筹应急响应。"},
            {"role": "文化讲师 / 体验指导", "headcount": max(1, cap // 40), "duties": "史实讲解（严守公开出处）、指导分组体验。"},
            {"role": "场务 / 签到与拍摄", "headcount": max(1, cap // 35), "duties": "扫码核销签到、物料补给、过程记录与会后小结收集。"},
        ]

    materials = _scale_materials_to_budget(materials, budget_limit_cny)
    total_budget = sum(int(m["est_cost_cny"]) for m in materials)

    contingency = [
        f"天气与场地预案：如遇降雨大风，提前 12 小时通过行前提醒通知切换至{venue}室内备选空间或调整动线。",
        f"容量与秩序预案：报名系统严格锁定 {cap} 人上限并拦截重复提交；现场按签到码分批核销入场。",
        "隐私与安全预案：手机号与证件信息全程隐藏展示，仅限本场活动核验使用，会后自动清除。",
    ]

    promo_wechat = (
        f"【江岸文化邀约｜{clean_theme}】\n"
        f"相约{venue}，在百年街区风貌与邻里烟火气中开启一场沉浸式在地文化体验。\n"
        f"• 时间：{event_date} {start_time}–{end_time}\n"
        f"• 地点：{venue}\n"
        f"• 规模：限 {cap} 位（扫码实名/手机号隐藏预约，报满即止）\n"
        f"• 隐私承诺：报名信息仅用于本场签到与行前提醒，活动后自动清除。"
    )
    promo_xhs = (
        f"武汉活动预告｜一起来参加「{clean_theme}」吧！\n"
        f"现场既有走心互动与在地文化体验，还能收获专属纪念小礼～\n"
        f"时间：{event_date} {start_time}–{end_time} | 地点：{venue} | 限额 {cap} 人\n"
        f"#武汉周末去哪儿 #江岸文化 #汉口老街 #城市文化活动"
    )
    promo_notice = (
        f"【社区活动通知】{host}将于 {event_date} {start_time}–{end_time} 在{venue}举办「{clean_theme}」，"
        f"面向{audience}开放 {cap} 个预约名额，欢迎扫活动二维码在线报名。"
    )

    promo_wechat, w1 = sanitize_ad_copy(promo_wechat)
    promo_xhs, w2 = sanitize_ad_copy(promo_xhs)
    promo_notice, w3 = sanitize_ad_copy(promo_notice)
    all_filtered = sorted(set(w_theme + w1 + w2 + w3))

    out: dict[str, Any] = {
        "theme": clean_theme,
        "host": host,
        "event_date": event_date,
        "start_time": start_time,
        "end_time": end_time,
        "venue": venue,
        "capacity": cap,
        "audience": audience,
        "poster_subtitle": subtitle,
        "schedule": schedule,
        "materials": materials,
        "estimated_budget_cny": total_budget,
        "roles": roles,
        "contingency": contingency,
        "promo_copy": {
            "wechat": promo_wechat,
            "xiaohongshu": promo_xhs,
            "community_notice": promo_notice,
            "ad_law_filtered_count": len(all_filtered),
        },
        "ad_law_audit": {
            "passed": True,
            "sanitized_count": len(all_filtered),
        },
    }
    if budget_limit_cny:
        out["budget_limit_cny"] = int(budget_limit_cny)
    return out


def plan_to_markdown(plan: dict[str, Any]) -> str:
    bgt_line = f"- **预计物料成本**：¥{plan['estimated_budget_cny']}（不含场地）"
    if plan.get("budget_limit_cny"):
        bgt_line += f" · 预算上限 ¥{plan['budget_limit_cny']}"
    lines = [
        f"# 活动执行策划案：{plan['theme']}",
        "",
        f"- **主办方**：{plan['host']}",
        f"- **时间**：{plan['event_date']} {plan['start_time']}–{plan['end_time']}",
        f"- **地点**：{plan['venue']}",
        f"- **面向人群**：{plan.get('audience', '武汉市民与文化爱好者')}（上限 {plan['capacity']} 人）",
        bgt_line,
        "",
        "## 一、执行流程时刻表",
        "| 时间 | 环节 | 负责分工 | 执行要点 |",
        "|---|---|---|---|",
    ]
    for s in plan["schedule"]:
        lines.append(f"| {s.get('time', '')} | {s.get('phase', '')} | {s.get('owner', '')} | {s.get('detail', '')} |")

    lines += ["", "## 二、物料与预算清单", "| 物料 | 规格 | 数量 | 预估费用（元） |", "|---|---|---|---:|"]
    for m in plan["materials"]:
        lines.append(f"| {m.get('item', '')} | {m.get('spec', '')} | {m.get('qty', '')} | {m.get('est_cost_cny', 0)} |")

    lines += ["", "## 三、执行分工"]
    for r in plan.get("roles", []):
        lines.append(f"- **{r.get('role', '')}（{r.get('headcount', 1)}人）**：{r.get('duties', '')}")

    lines += ["", "## 四、应急与安全预案"]
    for c in plan.get("contingency", []):
        lines.append(f"- {c}")

    pc = plan.get("promo_copy") or {}
    lines += [
        "",
        "## 五、多渠道宣传文案（已作用语规范检查）",
        "### 公众号/社群文案",
        str(pc.get("wechat") or ""),
        "",
        "### 小红书笔记文案",
        str(pc.get("xiaohongshu") or ""),
    ]
    return "\n".join(lines) + "\n"
