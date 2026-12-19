"""FastAPI server for SAIG item53 (#24 Cultural Event Planner & Registration Assistant) on port 3053.
Upgraded for R11: real OpenDesign DeepSeek Flash free-input planning & multi-turn refinement,
10s fast degradation, Claude-style persisted conversation + thinking trace, QR registration with
phone/ID validation & privacy masking, duplicate/full-capacity guards, and CSV/Excel (.xlsx) exports.
"""
from __future__ import annotations

try:
    import fastapi as _fa_probe  # noqa: F401
except ModuleNotFoundError:
    import os as _os
    import sys as _sys
    from pathlib import Path as _P

    _venv_py = _P(__file__).resolve().parent / ".venv" / "bin" / "python"
    if _venv_py.is_file() and _P(_sys.executable).resolve() != _venv_py.resolve():
        _os.execv(str(_venv_py), [str(_venv_py), *_sys.argv])
    raise

import io
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Iterator

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageDraw, ImageOps
from pydantic import BaseModel, Field

from engine.llm_event import (
    generate_event_plan_live,
    generate_recap_with_llm,
    image_ai_enabled,
    llm_enabled,
    refine_event_plan_live,
)
from engine.planner import (
    _VENUE_MAP,
    _scale_materials_to_budget,
    check_prohibited_input,
    generate_event_plan,
    parse_free_event_prompt,
    plan_to_markdown,
    resolve_natural_date,
    sanitize_ad_copy,
)
from engine.poster_gen import (
    FALLBACK_PHOTOS,
    ITEM51_CLI,
    PHOTOS_DIR,
    _apply_builtin_dual_mark,
    _draw_real_qr_box,
    _wrap_cjk,
    generate_event_poster,
    load_cjk_pil_font,
)
from engine.qr_pure import render_qr_pil
from engine.registration_db import (
    DB_PATH,
    anonymize_event_attendees,
    append_event_chat_turn,
    checkin_attendee,
    create_event,
    dispatch_due_reminders,
    export_registrations_csv,
    export_registrations_xlsx,
    generate_ics,
    generate_post_event_summary,
    get_conn,
    get_event,
    init_db,
    list_events,
    register_attendee,
    save_event_chat_history,
)

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
OUTPUTS_DIR = BASE_DIR / "outputs"
OUTPUTS_REL = Path("outputs")
OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
init_db(DB_PATH)

MAX_PROMPT_LEN = 300


def _validate_user_input(raw_text: str, field_label: str = "输入内容") -> str:
    """Validate empty, too-short, overlong, and illegal/prohibited keywords with clear 400 messages."""
    txt = (raw_text or "").strip()
    if not txt:
        raise HTTPException(
            status_code=400,
            detail=f"{field_label}不能为空，请输入具体活动主题或修改需求（如：周六江汉路非遗市集 200 人）。",
        )
    if len(txt) < 2:
        raise HTTPException(
            status_code=400,
            detail=f"{field_label}过短（至少 2 个字），请补充活动名称或调整要点。",
        )
    if len(txt) > MAX_PROMPT_LEN:
        raise HTTPException(
            status_code=400,
            detail=f"{field_label}超出长度限制（当前 {len(txt)} 字，上限 {MAX_PROMPT_LEN} 字），请精简核心需求后再试。",
        )
    violation = check_prohibited_input(txt)
    if violation:
        raise HTTPException(
            status_code=400,
            detail=f"内容合规拦截：检测到违规敏感内容（{violation}），本助手仅支持合法合规的社区文化活动策划。",
        )
    return txt


def _to_repo_rel_output(raw_file: str, filename: str = "") -> str:
    """Normalize any absolute or cwd-prefixed output path to repo-relative 'outputs/<name>'."""
    cand_name = (filename or "").strip()
    if not cand_name and raw_file:
        p = Path(str(raw_file))
        if p.name and p.name not in (".", "outputs"):
            cand_name = p.name
    if cand_name:
        return f"outputs/{cand_name}"
    raw_str = str(raw_file or "").strip()
    try:
        rel = Path(raw_str).resolve().relative_to(BASE_DIR)
        return rel.as_posix()
    except Exception:
        return "outputs"


def _normalize_ai_labels_manifest() -> None:
    """Ensure outputs/ai-labels.json stores strictly repo-relative paths (zero absolute machine paths)."""
    manifest_path = OUTPUTS_DIR / "ai-labels.json"
    if not manifest_path.is_file():
        return
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return
    items = data if isinstance(data, list) else data.get("items", [])
    if not isinstance(items, list):
        return
    changed = False
    for it in items:
        if not isinstance(it, dict):
            continue
        norm_file = _to_repo_rel_output(str(it.get("file", "")), str(it.get("filename", "")))
        if it.get("file") != norm_file:
            it["file"] = norm_file
            changed = True
    if changed:
        payload = items if isinstance(data, list) else {**data, "items": items}
        manifest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _generate_poster_rel(
    plan: dict[str, Any],
    poster_name: str,
    *,
    event_code: str,
    event_id: int | str | None = None,
) -> dict[str, Any]:
    """Generate event poster using repo-relative output path and enforce relative ai-labels.json entries."""
    rel_out = OUTPUTS_REL / poster_name
    target_out = rel_out if Path.cwd().resolve() == BASE_DIR else (OUTPUTS_DIR / poster_name)
    meta = generate_event_poster(plan, target_out, event_code=event_code, event_id=event_id)
    _normalize_ai_labels_manifest()
    if isinstance(meta, dict):
        meta["poster_path"] = rel_out.as_posix()
    return meta


DEFAULT_PUBLIC_EVENT_BASE_URL = "https://culture.citygenius.top"


def _get_public_base_url() -> str:
    return (os.environ.get("PUBLIC_EVENT_BASE_URL") or DEFAULT_PUBLIC_EVENT_BASE_URL).strip().rstrip("/")


def _attach_poster_version(ev: dict[str, Any] | None, override_ts: int | None = None) -> dict[str, Any] | None:
    """Attach fresh millisecond timestamp & cache-busted poster_url while keeping poster_rel a clean filename."""
    if not ev or not isinstance(ev, dict):
        return ev
    raw_rel = str(ev.get("poster_rel") or "").strip()
    if raw_rel:
        pname = Path(raw_rel).name
        pfile = OUTPUTS_DIR / pname
        ts = override_ts or (int(pfile.stat().st_mtime_ns // 1_000_000) if pfile.is_file() else int(time.time() * 1000))
        ev["poster_updated_at"] = ts
        ev["poster_url"] = f"/outputs/{pname}?v={ts}"
    pub_base = _get_public_base_url()
    ev["qr_image_url"] = f"/api/events/{ev['id']}/qrcode.png"
    ev["register_url"] = f"/?event={ev['id']}&view=register"
    ev["public_register_url"] = f"{pub_base}/?event={ev['id']}&view=register"
    return ev


def _hm_to_min(hm: str) -> int | None:
    m = re.match(r"^(\d{1,2}):(\d{2})$", (hm or "").strip())
    if not m:
        return None
    h_v, m_v = int(m.group(1)), int(m.group(2))
    if 0 <= h_v <= 23 and 0 <= m_v <= 59:
        return h_v * 60 + m_v
    return None


def _min_to_hm(total_min: int) -> str:
    clamped = max(0, min(23 * 60 + 59, int(round(total_min))))
    return f"{clamped // 60:02d}:{clamped % 60:02d}"


def _reschedule_slots(schedule: list[dict[str, Any]], new_st: str, new_et: str) -> list[dict[str, Any]]:
    st_m = _hm_to_min(new_st)
    et_m = _hm_to_min(new_et)
    if st_m is None or et_m is None or et_m <= st_m or not schedule:
        return schedule
    n = len(schedule)
    span = et_m - st_m
    out: list[dict[str, Any]] = []
    for i, item in enumerate(schedule):
        s_i = st_m + int(round(span * i / n))
        e_i = et_m if i == n - 1 else (st_m + int(round(span * (i + 1) / n)))
        row = dict(item)
        row["time"] = f"{_min_to_hm(s_i)}–{_min_to_hm(e_i)}"
        out.append(row)
    return out


def _scale_qty_text(qty_str: str, ratio: float) -> str:
    s = str(qty_str or "").strip()
    m = re.match(r"^(\d+)\s*(.*)$", s)
    if not m:
        return s
    old_n = int(m.group(1))
    unit = m.group(2).strip()
    # Keep fixed 1-4 set equipment stable, scale per-capita consumables (>6)
    if old_n <= 4 and unit in ("套", "组", "台", "站"):
        return s
    new_n = max(1, int(round(old_n * ratio)))
    return f"{new_n} {unit}".strip()


def _apply_deterministic_refine_overrides(
    ev: dict[str, Any],
    updated_plan: dict[str, Any],
    instruction: str,
    *,
    llm_succeeded: bool = True,
) -> list[str]:
    """Lock original event title and deterministically guarantee explicit date/time/venue/capacity/budget updates."""
    changed_notes: list[str] = []
    orig_theme = str(ev["theme"])
    updated_plan["theme"] = orig_theme

    prev_plan = ev.get("plan") or {}
    old_date = str(ev.get("event_date") or prev_plan.get("event_date") or "2026-12-26")
    old_st = str(ev.get("start_time") or prev_plan.get("start_time") or "14:00")
    old_et = str(ev.get("end_time") or prev_plan.get("end_time") or "16:30")
    old_venue = str(ev.get("venue") or prev_plan.get("venue") or "")
    old_cap = int(ev.get("capacity") or prev_plan.get("capacity") or 30)
    old_bgt = int(prev_plan.get("estimated_budget_cny") or 0)
    old_bgt_lim = int(prev_plan.get("budget_limit_cny") or 0)

    updated_plan["event_date"] = str(updated_plan.get("event_date") or old_date)
    ins, w_ins = sanitize_ad_copy((instruction or "").strip())
    if w_ins:
        prev_cnt = int((updated_plan.get("ad_law_audit") or {}).get("sanitized_count") or 0)
        updated_plan["ad_law_audit"] = {"passed": True, "sanitized_count": prev_cnt + len(set(w_ins))}

    # 1. Date override
    parsed_d = resolve_natural_date(ins)
    if parsed_d:
        updated_plan["event_date"] = parsed_d
    if updated_plan["event_date"] != old_date:
        changed_notes.append(f"日期改为 {updated_plan['event_date']}")

    # 2. Time range override
    m_tr = re.search(r"(\d{1,2}:\d{2})\s*(?:[-–—~至到])\s*(\d{1,2}:\d{2})", ins)
    if m_tr:
        st_h, st_m = m_tr.group(1).split(":", 1)
        et_h, et_m = m_tr.group(2).split(":", 1)
        updated_plan["start_time"] = f"{int(st_h):02d}:{st_m}"
        updated_plan["end_time"] = f"{int(et_h):02d}:{et_m}"
    elif updated_plan.get("start_time") == old_st and updated_plan.get("end_time") == old_et:
        m_single_t = re.search(r"(?:时间|开场|开始|推迟|提前|改)[为到至在]?\s*(?:上午|下午|晚上|晚间)?\s*(\d{1,2}:\d{2})", ins)
        if m_single_t:
            st_h, st_m = m_single_t.group(1).split(":", 1)
            new_st = f"{int(st_h):02d}:{st_m}"
            dur = (_hm_to_min(old_et) or 1050) - (_hm_to_min(old_st) or 900)
            if dur <= 0:
                dur = 150
            new_st_m = _hm_to_min(new_st) or 900
            updated_plan["start_time"] = new_st
            updated_plan["end_time"] = _min_to_hm(new_st_m + dur)

    if updated_plan.get("start_time") != old_st or updated_plan.get("end_time") != old_et:
        if not llm_succeeded or updated_plan.get("schedule") == prev_plan.get("schedule"):
            updated_plan["schedule"] = _reschedule_slots(
                list(updated_plan.get("schedule") or []),
                str(updated_plan.get("start_time")),
                str(updated_plan.get("end_time")),
            )
        changed_notes.append(f"时段调至 {updated_plan['start_time']}–{updated_plan['end_time']}")

    # 3. Capacity override (supports 1..5000)
    m_cap = re.search(
        r"(?:(?:人数|规模|名额|席位|限额|容量|上限)\s*(?:改[为到成]|调整?[为到成]|增[加至到]|扩[容大]?[为到至]|缩减?[为到至]|减[少至到]|设[为成]|压到|控制在|定在)?\s*(\d{1,4})\s*(?:人|席|位)?|(?:改[为到成]|调整?[为到成]|增[加至到]|扩[容大]?[为到至]|缩减?[为到至]|减[少至到]|限)\s*(\d{1,4})\s*(?:人|席|位)|^(\d{1,4})\s*(?:人|席|位)$)",
        ins,
    )
    if m_cap:
        raw_num = m_cap.group(1) or m_cap.group(2) or m_cap.group(3)
        # Guard against matching "预算 2000" when unit is missing
        if raw_num and not re.search(rf"(?:预算|经费|费用|成本)[^\d]{{0,6}}{re.escape(raw_num)}(?!\s*[人席位])", ins):
            updated_plan["capacity"] = max(1, min(5000, int(raw_num)))

    new_cap = max(1, min(5000, int(updated_plan.get("capacity") or old_cap)))
    updated_plan["capacity"] = new_cap
    if new_cap != old_cap:
        changed_notes.append(f"人数规模改为 {new_cap} 人")
        # If local fallback or LLM left materials unchanged, scale material quantities & costs proportionally
        prev_mats = prev_plan.get("materials") or []
        cur_mats = updated_plan.get("materials") or []
        if cur_mats and (not llm_succeeded or cur_mats == prev_mats):
            cap_ratio = max(0.25, min(6.0, new_cap / float(max(1, old_cap))))
            scaled_mats = []
            for m in cur_mats:
                rm = dict(m)
                rm["qty"] = _scale_qty_text(str(rm.get("qty") or ""), cap_ratio)
                old_c = int(rm.get("est_cost_cny") or 0)
                rm["est_cost_cny"] = max(20, int(round(old_c * (0.35 + 0.65 * cap_ratio)))) if old_c > 0 else 0
                scaled_mats.append(rm)
            updated_plan["materials"] = scaled_mats
            updated_plan["estimated_budget_cny"] = sum(int(x["est_cost_cny"]) for x in scaled_mats)

    # 4. Venue override
    m_ven = re.search(
        r"(?:(?:地点|场地|位置|地址)\s*(?:改[为到成在]|换[为到成]|移[至到]|调整[为到成]|设在)|(?:换到|移到|移至|改在|改到))\s*([^，,。；;\n]{3,42})",
        ins,
    )
    if m_ven:
        cand_v = m_ven.group(1).strip()
        if (
            not re.match(r"^\d{1,2}:\d{2}", cand_v)
            and not re.match(r"^\d+\s*[人席位元]", cand_v)
            and not resolve_natural_date(cand_v)
        ):
            for kw, full_v in _VENUE_MAP:
                if cand_v == kw:
                    cand_v = full_v
                    break
            updated_plan["venue"] = cand_v
    if str(updated_plan.get("venue") or "") != old_venue:
        changed_notes.append(f"场地更新为 {updated_plan['venue']}")

    # 5. Budget ceiling / target override
    m_bgt = re.search(
        r"(?:预算|经费|费用|成本)\s*(?:上限)?\s*(?:加到|提高到|放宽到|压到|控制在|降到|改[为到成]|调整?[为到成]|设[为成]|定[为在]|不超过|以内|上限[为是]?|:|：)?\s*(\d{2,6})\s*元?",
        ins,
    )
    if m_bgt:
        target_bgt = max(50, int(m_bgt.group(1)))
        is_ceiling = bool(re.search(r"上限|不超过|以内|控制在|压到|降到", ins))
        updated_plan["budget_limit_cny"] = target_bgt
        mats = [dict(x) for x in (updated_plan.get("materials") or [])]
        cur_bgt = sum(int(x.get("est_cost_cny") or 0) for x in mats)
        if mats and cur_bgt > 0:
            if cur_bgt > target_bgt or (not is_ceiling and cur_bgt != target_bgt) or (not llm_succeeded and cur_bgt != target_bgt):
                ratio = target_bgt / float(cur_bgt)
                scaled = [max(10, int(round(int(x.get("est_cost_cny") or 0) * ratio))) for x in mats]
                diff = target_bgt - sum(scaled)
                idx_max = max(range(len(scaled)), key=lambda i: scaled[i])
                scaled[idx_max] = max(10, scaled[idx_max] + diff)
                for x, sv in zip(mats, scaled):
                    x["est_cost_cny"] = sv
                updated_plan["materials"] = mats
                updated_plan["estimated_budget_cny"] = sum(scaled)
            else:
                updated_plan["estimated_budget_cny"] = cur_bgt
        if target_bgt != old_bgt_lim or int(updated_plan.get("estimated_budget_cny") or 0) != old_bgt:
            changed_notes.append(
                f"预算上限设为 ¥{target_bgt}（当前物料总计 ¥{updated_plan.get('estimated_budget_cny', 0)}）"
                if is_ceiling
                else f"物料预算调整为 ¥{updated_plan.get('estimated_budget_cny', target_bgt)}"
            )
    elif updated_plan.get("budget_limit_cny"):
        # Enforce pre-existing budget ceiling on subsequent capacity/material refinements!
        lim = int(updated_plan["budget_limit_cny"])
        mats_now = [dict(x) for x in (updated_plan.get("materials") or [])]
        if sum(int(x.get("est_cost_cny") or 0) for x in mats_now) > lim:
            mats_now = _scale_materials_to_budget(mats_now, lim)
            updated_plan["materials"] = mats_now
            updated_plan["estimated_budget_cny"] = sum(int(x.get("est_cost_cny") or 0) for x in mats_now)
            changed_notes.append(f"物料总预算已控制在既有上限 ¥{lim} 内")

    # Sync promo copy dates, times, venue & capacity
    if changed_notes:
        pc = dict(updated_plan.get("promo_copy") or {})
        nd = str(updated_plan.get("event_date") or old_date)
        ns = str(updated_plan.get("start_time") or old_st)
        ne = str(updated_plan.get("end_time") or old_et)
        nv = str(updated_plan.get("venue") or old_venue)
        nc = int(updated_plan.get("capacity") or old_cap)
        for k in ("wechat", "xiaohongshu", "community_notice"):
            if k in pc and isinstance(pc[k], str) and pc[k]:
                txt = pc[k]
                if old_date and nd != old_date:
                    txt = txt.replace(old_date, nd)
                if old_venue and nv != old_venue:
                    txt = txt.replace(old_venue, nv)
                if old_st in txt and (ns != old_st or ne != old_et):
                    txt = (
                        txt.replace(f"{old_st}–{old_et}", f"{ns}–{ne}")
                        .replace(f"{old_st}-{old_et}", f"{ns}–{ne}")
                        .replace(old_st, ns)
                    )
                if str(old_cap) in txt and nc != old_cap:
                    txt = re.sub(rf"{old_cap}\s*([人席位个])", rf"{nc} \1", txt)
                pc[k], _ = sanitize_ad_copy(txt)
        if not pc.get("wechat"):
            pc["wechat"], _ = sanitize_ad_copy(
                f"{nd} {ns}–{ne}，相约{nv}参与「{orig_theme}」（限 {nc} 席，海报扫码直达预约，会后自动清除个人信息）。"
            )
        updated_plan["promo_copy"] = pc

    return changed_notes


def _redraw_poster_text_layer_local(
    ev: dict[str, Any],
    updated_plan: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    """Locally redraw the 1080x1620 poster's lower editorial text layer + scannable QR code + dual AI marks
    via Pillow in milliseconds, strictly preserving the original top hero backdrop and original event title."""
    w, h, hero_h = 1080, 1620, 980
    white = (255, 255, 255)
    brand = (31, 95, 91)
    accent = (217, 91, 56)
    ink = (22, 32, 31)
    muted = (96, 110, 108)
    line_col = (232, 236, 235)

    event_id = ev["id"]
    event_code = str(ev.get("event_code") or f"EVT-{event_id}")
    orig_theme = str(ev.get("theme") or "江岸文化沙龙")
    poster_name = Path(str(ev.get("poster_rel") or "")).name or f"{event_code}_poster.png"
    abs_poster_path = OUTPUTS_DIR / poster_name
    rel_out = OUTPUTS_REL / poster_name
    target_out = rel_out if Path.cwd().resolve() == BASE_DIR else abs_poster_path

    used_ai_visual = False
    idx = abs(hash(event_code + orig_theme)) % len(FALLBACK_PHOTOS)
    fallback_fname, fallback_credit = FALLBACK_PHOTOS[idx]
    visual_credit = f"实拍摄影：{fallback_credit}"
    hero_top: Image.Image | None = None

    if abs_poster_path.is_file():
        try:
            with Image.open(abs_poster_path) as prev_im:
                info = prev_im.info or {}
                aigc_txt = str(info.get("AIGC") or "")
                lbl_txt = str(info.get("AIGC_Label") or "")
                if "AI生成主视觉" in lbl_txt or "Seedream" in aigc_txt:
                    used_ai_visual = True
                    visual_credit = "主视觉：AI 实时生成（Seedream Flash）"
                if prev_im.width == w and prev_im.height >= hero_h:
                    hero_top = prev_im.convert("RGB").crop((0, 0, w, hero_h)).copy()
        except Exception:
            hero_top = None

    canvas = Image.new("RGB", (w, h), white)
    if hero_top is not None:
        canvas.paste(hero_top, (0, 0))
        draw = ImageDraw.Draw(canvas)
    else:
        photo_p = PHOTOS_DIR / fallback_fname
        if photo_p.is_file():
            bg_im = Image.open(photo_p).convert("RGB")
        else:
            bg_im = Image.new("RGB", (w, hero_h), (42, 66, 64))
            visual_credit = "自有编辑版式背景"
        hero_fitted = ImageOps.fit(bg_im, (w, hero_h), method=Image.Resampling.LANCZOS)
        canvas.paste(hero_fitted, (0, 0))
        scrim = Image.new("RGBA", (w, hero_h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(scrim)
        for y in range(hero_h):
            if y < 140:
                alpha = int(115 * (1.0 - y / 140.0))
                sd.line([(0, y), (w, y)], fill=(12, 22, 21, alpha))
            elif y > hero_h - 420:
                t = (y - (hero_h - 420)) / 420.0
                alpha = int(218 * (t ** 1.35))
                sd.line([(0, y), (w, y)], fill=(12, 22, 21, alpha))
        canvas_rgba = canvas.convert("RGBA")
        canvas_rgba.alpha_composite(scrim, (0, 0))
        canvas = canvas_rgba.convert("RGB")
        draw = ImageDraw.Draw(canvas)
        f_eyebrow = load_cjk_pil_font(26)
        eyebrow = f"{ev.get('host') or updated_plan.get('host', '江岸区墨以文化')}  ·  在地文化活动"
        draw.text((64, 48), eyebrow, font=f_eyebrow, fill=white)
        f_title = load_cjk_pil_font(60)
        f_sub = load_cjk_pil_font(28)
        title_lines = _wrap_cjk(orig_theme, f_title, draw, w - 128)[:2]
        subtitle = str(
            updated_plan.get("poster_subtitle")
            or (ev.get("plan") or {}).get("poster_subtitle")
            or "在地文化体验 · 预约席位开放"
        )
        title_block_h = len(title_lines) * 76 + 56
        ty = hero_h - title_block_h - 44
        for ln in title_lines:
            draw.text((64, ty), ln, font=f_title, fill=white)
            ty += 76
        draw.text((64, ty + 6), subtitle, font=f_sub, fill=(235, 245, 243))

    info_y = hero_h + 44
    f_k = load_cjk_pil_font(24)
    f_v = load_cjk_pil_font(26)

    sched = updated_plan.get("schedule") or []
    hl_parts = [str(s.get("phase") or s.get("item") or "").strip() for s in sched[:3] if (s.get("phase") or s.get("item"))]
    hl_text = " → ".join(hl_parts) if hl_parts else "主题导览与互动体验"

    ev_date_str = str(updated_plan.get("event_date") or ev.get("event_date") or "")
    st_str = str(updated_plan.get("start_time") or ev.get("start_time") or "")
    et_str = str(updated_plan.get("end_time") or ev.get("end_time") or "")
    venue_str = str(updated_plan.get("venue") or ev.get("venue") or "")
    cap_val = int(updated_plan.get("capacity") or ev.get("capacity") or 30)

    meta_rows = [
        ("时间", f"{ev_date_str}  {st_str}–{et_str}"),
        ("地点", venue_str),
        ("规模", f"限 {cap_val} 人（免费预约 · 报满即止）"),
        ("流程", hl_text),
    ]
    for k_lbl, val in meta_rows:
        draw.text((64, info_y), k_lbl, font=f_k, fill=brand)
        wrapped = _wrap_cjk(val, f_v, draw, w - 210)[:2]
        for wi, wl in enumerate(wrapped):
            draw.text((146, info_y - 2 + wi * 38), wl, font=f_v, fill=ink)
        info_y += max(50, len(wrapped) * 38 + 14)

    host_origin = _get_public_base_url()
    reg_url = f"{host_origin}/?event={event_id}&view=register"

    foot_y = h - 252
    draw.line([(64, foot_y), (w - 64, foot_y)], fill=line_col, width=2)
    _draw_real_qr_box(canvas, 64, foot_y + 22, 164, reg_url=reg_url, ink=ink)

    f_cta = load_cjk_pil_font(28)
    f_small = load_cjk_pil_font(21)
    draw.text((248, foot_y + 28), "扫码直达预约席位", font=f_cta, fill=brand)
    draw.text((248, foot_y + 72), f"活动编号：{event_code}  ·  {visual_credit}", font=f_small, fill=ink)
    draw.text((248, foot_y + 108), "隐私保护：报名信息仅用于本次活动签到与行前提醒", font=f_small, fill=muted)
    draw.text((248, foot_y + 142), "活动结束后自动清除个人信息，不作跨活动营销", font=f_small, fill=muted)
    draw.rectangle([64, hero_h, 148, hero_h + 5], fill=accent)

    abs_poster_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        raw_tmp = Path(tmp.name)
    canvas.save(raw_tmp, format="PNG")

    label_txt = "AI生成主视觉与海报 · 墨以文化" if used_ai_visual else "AI辅助生成海报 · 墨以文化"
    model_used = "Seedream-5-Flash+墨以海报/2.0" if used_ai_visual else "墨以活动策划工具/2.0"
    src_desc = (
        "Seedream AI 实时生成主题视觉 + 墨以文化编辑排版"
        if used_ai_visual
        else f"Wikimedia Commons 实拍（{visual_credit}）+ AI 辅助排版"
    )

    try:
        if ITEM51_CLI.exists():
            proc = subprocess.run(
                [
                    str(ITEM51_CLI),
                    "mark",
                    str(raw_tmp),
                    str(target_out),
                    "--producer",
                    "江岸区墨以文化·活动策划助手",
                    "--model",
                    model_used,
                    "--label",
                    label_txt,
                    "--position",
                    "br",
                    "--order-id",
                    "#24",
                    "--work-title",
                    f"{event_code}_{orig_theme[:20]}",
                    "--source",
                    src_desc,
                    "--register",
                    "--manifest",
                    str(abs_poster_path.parent / "ai-labels.json"),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            mark_info = json.loads(proc.stdout)
        else:
            mark_info = _apply_builtin_dual_mark(
                raw_tmp,
                abs_poster_path,
                label=label_txt,
                producer="江岸区墨以文化·活动策划助手",
                model_name=model_used,
                work_title=f"{event_code}_{orig_theme[:20]}",
                source_desc=src_desc,
            )
    finally:
        raw_tmp.unlink(missing_ok=True)

    _normalize_ai_labels_manifest()
    return poster_name, {
        "poster_path": rel_out.as_posix(),
        "width": w,
        "height": h,
        "qr_url": reg_url,
        "ai_visual": used_ai_visual,
        "visual_credit": visual_credit,
        "aigc": mark_info.get("implicit_written", {}),
    }


_normalize_ai_labels_manifest()

app = FastAPI(title="江岸文化活动策划与报名助手", version="2.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def _no_cache_outputs_middleware(request: Request, call_next):
    resp = await call_next(request)
    if request.url.path.startswith("/outputs/") or request.url.path.endswith("/qrcode.png"):
        resp.headers["Cache-Control"] = "no-cache, must-revalidate"
    return resp


class EventCreateReq(BaseModel):
    theme: str = Field(default="")
    event_date: str = Field(default="2026-12-28")
    start_time: str = Field(default="19:30")
    end_time: str = Field(default="21:30")
    venue: str = Field(default="江岸区青岛路10号·平和打包厂 2F 中庭", max_length=120)
    capacity: int = Field(default=36, ge=1, le=5000)
    host: str = Field(default="江岸区墨以文化", max_length=60)
    budget_limit_cny: int | None = Field(default=None)
    auto_parse: bool = Field(default=False)


class RegCreateReq(BaseModel):
    attendee_name: str = Field(default="")
    phone: str = Field(default="")
    id_card: str = Field(default="")
    contact_alias: str = Field(default="")
    consent_single_event: bool = False


class CheckinReq(BaseModel):
    rating: int | None = Field(default=None, ge=1, le=5)
    feedback: str = Field(default="", max_length=200)


class RefineReq(BaseModel):
    instruction: str = Field(default="")
    history: list[dict[str, str]] = Field(default_factory=list)


def ensure_zero_cold_start_demo() -> None:
    """Ensure at least one open, authentic Jiang'an demo event exists so first load is zero-cold-start."""
    events = list_events(DB_PATH)
    open_evs = [e for e in events if not e.get("anonymized")]
    if open_evs:
        return

    plan = generate_event_plan(
        theme="江岸老街·百年红砖拓印与城市漫步沙龙",
        event_date="2026-12-26",
        start_time="14:00",
        end_time="16:30",
        venue="江岸区黎黄陂路·巴公房子一楼庭院",
        capacity=30,
        host="江岸区墨以文化",
    )
    init_chat = [{
        "q": "江岸老街·百年红砖拓印与城市漫步沙龙 30 人",
        "note": "已生成 6 段在地走读与手作排期、5 项物料预算清单及 1080×1620 AI 标识海报。",
        "steps": [
            {"title": "解析活动要素与内容检查", "sub": "2026-12-26 14:00–16:30 · 限额 30 人 · 用语规范", "status": "已完成"},
            {"title": "生成排期表、物料清单与真码海报", "sub": f"{len(plan['schedule'])} 段流程 · 物料预算 ¥{plan['estimated_budget_cny']} · AI 内容标识已添加", "status": "已完成"},
        ],
        "elapsed": 1200,
        "budget": plan["estimated_budget_cny"],
        "budgetLimit": 0,
        "cap": 30,
        "dateOnly": "2026-12-26",
        "timeRange": "14:00–16:30",
        "venue": plan["venue"],
        "degraded": False,
    }]
    poster_name = "EVT-SAMPLE-01_poster.png"
    code = "EVT-SAMPLE-01"
    existing_codes = {e.get("event_code") for e in events}
    if code in existing_codes:
        code = None
    ev = create_event(plan, poster_rel=poster_name, event_code=code, chat_history=init_chat, db_path=DB_PATH)
    poster_name = f"{ev['event_code']}_poster.png"
    _generate_poster_rel(plan, poster_name, event_code=ev["event_code"], event_id=ev["id"])
    conn = get_conn(DB_PATH)
    conn.execute("UPDATE events SET poster_rel = ? WHERE id = ?", (poster_name, ev["id"]))
    conn.commit()
    conn.close()

    demo_regs = [
        ("林清", "13871236219", "420102199605182341", 5, "巴公房子历史脉络讲得很扎实，红砖拓印很有纪念感。"),
        ("陈默", "13971083045", "", 5, "黎黄陂路漫步节奏舒缓，行前提醒很贴心。"),
    ]
    for name, ph, idc, rating, fb in demo_regs:
        res = register_attendee(ev["id"], name, "", True, phone=ph, id_card=idc, db_path=DB_PATH)
        checkin_attendee(res["registration"]["id"], rating=rating, feedback=fb, db_path=DB_PATH)
    dispatch_due_reminders(ev["id"], db_path=DB_PATH)


try:
    ensure_zero_cold_start_demo()
except Exception as _seed_exc:
    print(f"[item53] demo check warning: {_seed_exc!r}", flush=True)


def _resolve_create_params(req: EventCreateReq) -> dict[str, Any]:
    raw_prompt = _validate_user_input(req.theme, "活动主题")
    if req.auto_parse:
        parsed = parse_free_event_prompt(
            raw_prompt,
            default_date=req.event_date or "2026-12-26",
            default_start=req.start_time or "14:30",
            default_end=req.end_time or "17:00",
            default_venue=req.venue or "江岸区黎黄陂路·巴公房子一楼庭院",
            default_capacity=req.capacity or 30,
        )
        if req.budget_limit_cny and not parsed.get("budget_limit_cny"):
            parsed["budget_limit_cny"] = req.budget_limit_cny
        parsed["host"] = req.host or "江岸区墨以文化"
        return parsed

    clean_t, ad_hits = sanitize_ad_copy(raw_prompt)
    return {
        "theme": clean_t,
        "raw_prompt": raw_prompt,
        "event_date": req.event_date or "2026-12-26",
        "start_time": req.start_time or "14:00",
        "end_time": req.end_time or "16:30",
        "venue": req.venue or "江岸区黎黄陂路·巴公房子一楼庭院",
        "capacity": max(1, min(5000, int(req.capacity or 30))),
        "budget_limit_cny": req.budget_limit_cny,
        "host": req.host or "江岸区墨以文化",
        "ad_hits": ad_hits,
    }


def _build_initial_turn(raw_prompt: str, ev: dict[str, Any], plan: dict[str, Any], elapsed_ms: int) -> dict[str, Any]:
    ad_cnt = int((plan.get("ad_law_audit") or {}).get("sanitized_count") or 0)
    degraded = bool(plan.get("degraded"))
    degraded_reason = str(plan.get("degraded_reason") or "")
    bgt = int(plan.get("estimated_budget_cny") or 0)
    bgt_lim = int(plan.get("budget_limit_cny") or 0)
    clean_q, _ = sanitize_ad_copy(raw_prompt)
    note_parts = [
        f"已为「{ev['theme']}」生成完整执行方案：{ev['event_date']} {ev['start_time']}–{ev['end_time']}，地点位于{ev['venue']}，限额 {ev['capacity']} 人，共 {len(plan.get('schedule') or [])} 段流程、{len(plan.get('materials') or [])} 项物料清单（总预算 ¥{bgt}" + (f"，上限 ¥{bgt_lim}" if bgt_lim else "") + "）。"
    ]
    if ad_cnt > 0:
        note_parts.append(f"已自动优化 {ad_cnt} 处夸大用语。")
    return {
        "q": clean_q,
        "note": " ".join(note_parts),
        "steps": [
            {
                "title": "解析活动需求与内容检查",
                "sub": f"{ev['event_date']} {ev['start_time']}–{ev['end_time']} · {ev['capacity']} 人 · {ev['venue'][:16]}",
                "status": f"优化{ad_cnt}处用语" if ad_cnt else "已通过",
            },
            {
                "title": "生成分时段流程表与物料预算清单",
                "sub": f"{len(plan.get('schedule') or [])} 段排期 · {len(plan.get('materials') or [])} 项物料 · 合计 ¥{bgt}",
                "status": "快速生成" if degraded else "已完成",
            },
            {
                "title": "合成 1080×1620 真码海报与报名链接",
                "sub": "嵌入式扫码直达页 + AI 内容标识已就绪",
                "status": "已合成",
            },
        ],
        "elapsed": elapsed_ms,
        "budget": bgt,
        "budgetLimit": bgt_lim,
        "cap": ev["capacity"],
        "dateOnly": ev["event_date"],
        "timeRange": f"{ev['start_time']}–{ev['end_time']}",
        "venue": ev["venue"],
        "adFilteredCount": ad_cnt,
        "degraded": degraded,
        "degradedReason": degraded_reason,
    }


@app.get("/api/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "port": int(os.environ.get("PORT", "3053")),
        "offline_ready": True,
        "llm_enabled": llm_enabled(),
        "llm_model": os.environ.get("LLM_MODEL") or "deepseek-v4.1-flash-eco",
        "image_ai_enabled": image_ai_enabled(),
    }


@app.get("/api/events")
def api_list_events() -> dict[str, object]:
    raw = list_events(DB_PATH)
    seen: set[str] = set()
    deduped = []
    for item in raw:
        key = (item.get("theme") or "").strip()
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        _attach_poster_version(item)
        deduped.append(item)
    return {"items": deduped}


@app.post("/api/events")
def api_create_event(req: EventCreateReq, request: Request) -> dict[str, object]:
    t0 = time.perf_counter()
    params = _resolve_create_params(req)
    sim_to = request.headers.get("x-simulate-upstream-timeout") == "1"
    plan = generate_event_plan_live(
        theme=params["theme"],
        event_date=params["event_date"],
        start_time=params["start_time"],
        end_time=params["end_time"],
        venue=params["venue"],
        capacity=params["capacity"],
        host=params["host"],
        budget_limit_cny=params.get("budget_limit_cny"),
        simulate_timeout=sim_to,
    )
    if params.get("ad_hits"):
        prev_c = int((plan.get("ad_law_audit") or {}).get("sanitized_count") or 0)
        plan["ad_law_audit"] = {"passed": True, "sanitized_count": max(prev_c, len(set(params["ad_hits"])))}

    temp_ev = create_event(plan, poster_rel="", db_path=DB_PATH)
    code = temp_ev["event_code"]
    poster_name = f"{code}_poster.png"
    poster_meta = _generate_poster_rel(plan, poster_name, event_code=code, event_id=temp_ev["id"])

    conn = get_conn(DB_PATH)
    conn.execute("UPDATE events SET poster_rel = ? WHERE id = ?", (poster_name, temp_ev["id"]))
    conn.commit()
    conn.close()

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    turn1 = _build_initial_turn(params["raw_prompt"], temp_ev, plan, elapsed_ms)
    save_event_chat_history(temp_ev["id"], [turn1], db_path=DB_PATH)

    ev = _attach_poster_version(get_event(temp_ev["id"], DB_PATH))
    return {
        "ok": True,
        "event": ev,
        "poster": poster_meta,
        "degraded": bool(plan.get("degraded")),
        "degraded_reason": plan.get("degraded_reason", ""),
    }


@app.post("/api/events/stream")
def api_create_event_stream(req: EventCreateReq, request: Request) -> StreamingResponse:
    """SSE endpoint streaming live DeepSeek Flash event planning + poster & QR synthesis."""
    params = _resolve_create_params(req)
    sim_to = request.headers.get("x-simulate-upstream-timeout") == "1"

    def _gen() -> Iterator[str]:
        def _fmt(ev_name: str, data: dict[str, Any]) -> str:
            return f"event: {ev_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

        t0 = time.perf_counter()
        yield _fmt("step", {
            "stage": "parsing",
            "title": "解析活动需求与内容检查",
            "sub": f"{params['event_date']} {params['start_time']}–{params['end_time']} · 规模 {params['capacity']} 人 · {params['venue'][:16]}",
            "ms": int((time.perf_counter() - t0) * 1000),
        })
        yield _fmt("step", {
            "stage": "planning",
            "title": "生成分时段流程表与物料预算清单",
            "sub": f"正在围绕「{params['theme']}」编制 {params['capacity']} 人规模排期与物料配比…",
            "ms": int((time.perf_counter() - t0) * 1000),
        })

        plan = generate_event_plan_live(
            theme=params["theme"],
            event_date=params["event_date"],
            start_time=params["start_time"],
            end_time=params["end_time"],
            venue=params["venue"],
            capacity=params["capacity"],
            host=params["host"],
            budget_limit_cny=params.get("budget_limit_cny"),
            simulate_timeout=sim_to,
        )
        if params.get("ad_hits"):
            prev_w = list((plan.get("ad_law_audit") or {}).get("replaced_words") or [])
            plan["ad_law_audit"] = {"passed": True, "replaced_words": sorted(set(prev_w + params["ad_hits"]))}

        t_plan = int((time.perf_counter() - t0) * 1000)
        yield _fmt("step", {
            "stage": "plan_done",
            "title": "流程排期与物料预算编制完成",
            "sub": f"{len(plan.get('schedule', []))} 段流程 · {len(plan.get('materials', []))} 项物料 · 预算 ¥{plan.get('estimated_budget_cny', 0)}",
            "degraded": bool(plan.get("degraded")),
            "ms": t_plan,
        })

        t1 = time.perf_counter()
        yield _fmt("step", {
            "stage": "poster",
            "title": "合成 1080×1620 真码海报与报名链接",
            "sub": "绘制文字层、光学可扫报名二维码与 AI 内容标识…",
            "ms": 0,
        })
        temp_ev = create_event(plan, poster_rel="", db_path=DB_PATH)
        code = temp_ev["event_code"]
        poster_name = f"{code}_poster.png"
        poster_meta = _generate_poster_rel(plan, poster_name, event_code=code, event_id=temp_ev["id"])

        conn = get_conn(DB_PATH)
        conn.execute("UPDATE events SET poster_rel = ? WHERE id = ?", (poster_name, temp_ev["id"]))
        conn.commit()
        conn.close()

        t_poster = int((time.perf_counter() - t1) * 1000)
        total_ms = int((time.perf_counter() - t0) * 1000)
        turn1 = _build_initial_turn(params["raw_prompt"], temp_ev, plan, total_ms)
        save_event_chat_history(temp_ev["id"], [turn1], db_path=DB_PATH)

        poster_ts = int(time.time() * 1000)
        ev = _attach_poster_version(get_event(temp_ev["id"], DB_PATH), override_ts=poster_ts)
        yield _fmt("done", {
            "ok": True,
            "event": ev,
            "turn": turn1,
            "poster": poster_meta,
            "poster_updated_at": poster_ts,
            "poster_url": f"/outputs/{poster_name}?v={poster_ts}",
            "degraded": bool(plan.get("degraded")),
            "degraded_reason": plan.get("degraded_reason", ""),
            "plan_ms": t_plan,
            "poster_ms": t_poster,
            "total_ms": total_ms,
        })

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream; charset=utf-8",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/events/{event_id}/refine/stream")
def api_refine_event_stream(event_id: int, req: RefineReq, request: Request) -> StreamingResponse:
    """Multi-turn iterative refinement of an existing event plan + local Pillow poster text-layer redraw."""
    clean_ins_raw = _validate_user_input(req.instruction, "修改指令")
    ev = get_event(event_id, DB_PATH)
    if not ev:
        raise HTTPException(status_code=404, detail="活动不存在")
    sim_to = request.headers.get("x-simulate-upstream-timeout") == "1"

    def _gen() -> Iterator[str]:
        def _fmt(ev_name: str, data: dict[str, Any]) -> str:
            return f"event: {ev_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

        t0 = time.perf_counter()
        yield _fmt("step", {
            "stage": "refining",
            "title": "对照原方案联动调整流程与物料清单",
            "sub": clean_ins_raw[:32],
            "ms": 0,
        })

        degraded = False
        degraded_reason = ""
        try:
            updated_plan, change_note = refine_event_plan_live(
                ev["plan"],
                clean_ins_raw,
                req.history,
                simulate_timeout=sim_to,
            )
            local_notes = _apply_deterministic_refine_overrides(ev, updated_plan, clean_ins_raw, llm_succeeded=True)
            if local_notes:
                summary_join = "、".join(local_notes)
                if summary_join not in change_note:
                    change_note = f"{change_note}（{summary_join}）" if change_note else f"已同步更新：{summary_join}"
        except Exception as exc:
            print(f"[item53 server] refine fast fallback (<=10s) due to: {exc!r}", flush=True)
            degraded = True
            is_to = isinstance(exc, TimeoutError) or "timed out" in str(exc).lower() or "超时" in str(exc)
            degraded_reason = (
                "生成超时，已快速更新方案、流程表、物料清单与海报文字层。"
                if is_to
                else "AI 服务暂时繁忙，已快速应用本次修改。"
            )
            updated_plan = json.loads(json.dumps(ev.get("plan") or {}))
            updated_plan["degraded"] = True
            updated_plan["degraded_reason"] = degraded_reason
            local_notes = _apply_deterministic_refine_overrides(ev, updated_plan, clean_ins_raw, llm_succeeded=False)
            clean_short, _ = sanitize_ad_copy(clean_ins_raw[:36])
            change_note = (
                "已同步更新：" + "、".join(local_notes) + "，流程表、物料清单与真码海报已重绘。"
                if local_notes
                else f"已按「{clean_short}」完成方案调整并重绘真码海报。"
            )

        t_ref = int((time.perf_counter() - t0) * 1000)

        poster_name = Path(str(ev.get("poster_rel") or "")).name or f"{ev['event_code']}_poster.png"
        conn = get_conn(DB_PATH)
        conn.execute(
            "UPDATE events SET event_date = ?, start_time = ?, end_time = ?, venue = ?, capacity = ?, plan_json = ?, poster_rel = ? WHERE id = ?",
            (
                updated_plan.get("event_date", ev["event_date"]),
                updated_plan.get("start_time", ev["start_time"]),
                updated_plan.get("end_time", ev["end_time"]),
                updated_plan.get("venue", ev["venue"]),
                int(updated_plan.get("capacity", ev["capacity"])),
                json.dumps(updated_plan, ensure_ascii=False),
                poster_name,
                event_id,
            ),
        )
        conn.commit()
        conn.close()

        t1 = time.perf_counter()
        poster_name, poster_meta = _redraw_poster_text_layer_local(ev, updated_plan)
        t_poster = int((time.perf_counter() - t1) * 1000)
        total_ms = int((time.perf_counter() - t0) * 1000)
        poster_ts = int(time.time() * 1000)

        yield _fmt("step", {
            "stage": "poster_redraw",
            "title": "重绘海报文字层与真二维码",
            "sub": f"{updated_plan.get('event_date', ev['event_date'])} {updated_plan.get('start_time', ev['start_time'])}–{updated_plan.get('end_time', ev['end_time'])} · 限 {updated_plan.get('capacity', ev['capacity'])} 人",
            "ms": t_poster,
        })

        ad_cnt = int((updated_plan.get("ad_law_audit") or {}).get("sanitized_count") or 0)
        bgt_now = int(updated_plan.get("estimated_budget_cny") or 0)
        bgt_lim = int(updated_plan.get("budget_limit_cny") or 0)
        clean_ins_disp, _ = sanitize_ad_copy(clean_ins_raw)
        turn_obj = {
            "q": clean_ins_disp,
            "note": change_note,
            "steps": [
                {
                    "title": "对照原方案联动调整流程与物料清单",
                    "sub": f"限额 {updated_plan.get('capacity')} 人 · 物料 ¥{bgt_now}" + (f" / 上限 ¥{bgt_lim}" if bgt_lim else ""),
                    "status": "快速生成" if degraded else "已完成",
                },
                {
                    "title": "重绘海报文字层与真二维码",
                    "sub": f"{updated_plan.get('event_date')} {updated_plan.get('start_time')}–{updated_plan.get('end_time')} · {str(updated_plan.get('venue', ''))[:16]}",
                    "status": "已重绘",
                },
            ],
            "elapsed": total_ms,
            "budget": bgt_now,
            "budgetLimit": bgt_lim,
            "cap": int(updated_plan.get("capacity") or ev["capacity"]),
            "dateOnly": str(updated_plan.get("event_date") or ev["event_date"]),
            "timeRange": f"{updated_plan.get('start_time', ev['start_time'])}–{updated_plan.get('end_time', ev['end_time'])}",
            "venue": str(updated_plan.get("venue") or ev["venue"]),
            "adFilteredCount": ad_cnt,
            "degraded": degraded,
            "degradedReason": degraded_reason,
        }
        if not (ev.get("chat_history") or []):
            init_turn = _build_initial_turn(ev["theme"], ev, ev.get("plan") or {}, 0)
            save_event_chat_history(event_id, [init_turn, turn_obj], db_path=DB_PATH)
        else:
            append_event_chat_turn(event_id, turn_obj, db_path=DB_PATH)

        fresh_ev = _attach_poster_version(get_event(event_id, DB_PATH), override_ts=poster_ts)
        yield _fmt("done", {
            "ok": True,
            "event": fresh_ev,
            "turn": turn_obj,
            "poster": poster_meta,
            "poster_updated_at": poster_ts,
            "poster_url": f"/outputs/{poster_name}?v={poster_ts}",
            "change_note": change_note,
            "degraded": degraded,
            "degraded_reason": degraded_reason,
            "plan_ms": t_ref,
            "poster_ms": t_poster,
            "elapsed_ms": total_ms,
        })

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream; charset=utf-8",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/events/{event_id}")
def api_get_event(event_id: int) -> dict[str, object]:
    ev = get_event(event_id, DB_PATH)
    if not ev:
        raise HTTPException(status_code=404, detail="活动不存在")
    return {"event": _attach_poster_version(ev)}


import asyncio
import threading

_SSE_LOCK = threading.Lock()
_SSE_SUBSCRIBERS: dict[int, list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]]] = {}


def _mask_bigscreen_name(raw_name: str) -> str:
    s = (raw_name or "").strip()
    if not s:
        return "参与者*"
    if "已隐藏" in s or "已脱敏" in s or "*" in s:
        return s
    if len(s) <= 2:
        return s[0] + "*"
    return s[0] + "**"


def _build_bigscreen_snapshot(event_id: int) -> dict[str, Any] | None:
    ev = _attach_poster_version(get_event(event_id, DB_PATH))
    if not ev:
        return None
    regs = list(ev.get("registrations") or [])
    total = len(regs)
    by_created = list(reversed(regs))
    seq_map = {r["id"]: idx + 1 for idx, r in enumerate(by_created)}
    feed_items = []
    for r in regs:
        is_ci = bool(r.get("checked_in"))
        ts = (r.get("checked_in_at") if is_ci and r.get("checked_in_at") else r.get("created_at")) or ""
        feed_items.append({
            "id": r["id"],
            "seq": seq_map.get(r["id"], 1),
            "reg_code": r.get("reg_code") or "",
            "masked_name": _mask_bigscreen_name(str(r.get("attendee_name") or "")),
            "action": "checkin" if is_ci else "register",
            "checked_in": is_ci,
            "ts": ts,
        })
    feed_items.sort(key=lambda x: (str(x["ts"]), int(x["id"])), reverse=True)
    return {
        "event_id": ev["id"],
        "event_code": ev["event_code"],
        "theme": ev["theme"],
        "event_date": ev["event_date"],
        "start_time": ev["start_time"],
        "end_time": ev["end_time"],
        "venue": ev["venue"],
        "capacity": ev["capacity"],
        "anonymized": bool(ev.get("anonymized")),
        "registered_count": total,
        "checked_in_count": int(ev.get("checked_in_count") or 0),
        "poster_url": ev.get("poster_url") or "",
        "qr_image_url": ev.get("qr_image_url") or f"/api/events/{event_id}/qrcode.png",
        "public_register_url": ev.get("public_register_url") or f"{_get_public_base_url()}/?event={event_id}&view=register",
        "feed": feed_items[:24],
    }


def _broadcast_event_sse(event_id: int, trigger: str, reg_row: dict[str, Any] | None = None) -> None:
    snap = _build_bigscreen_snapshot(event_id)
    if not snap:
        return
    payload = {
        **snap,
        "trigger": trigger,
        "latest": {
            "id": reg_row.get("id"),
            "reg_code": reg_row.get("reg_code"),
            "masked_name": _mask_bigscreen_name(str(reg_row.get("attendee_name") or "")),
            "action": trigger,
        } if isinstance(reg_row, dict) else None,
        "server_ts": int(time.time() * 1000),
    }
    with _SSE_LOCK:
        subs = list(_SSE_SUBSCRIBERS.get(int(event_id), []))
    for loop, q in subs:
        try:
            loop.call_soon_threadsafe(q.put_nowait, payload)
        except Exception:
            pass


def _render_summary_pdf_bytes(ev: dict[str, Any], summary: dict[str, Any]) -> bytes:
    """Render a crisp 1-page A4 (1240x1754 @ 150 DPI) editorial post-event summary PDF."""
    w, h = 1240, 1754
    img = Image.new("RGB", (w, h), (250, 249, 246))
    d = ImageDraw.Draw(img)
    ink = (22, 32, 31)
    muted = (96, 108, 106)
    brand = (31, 95, 91)
    green = (13, 122, 95)
    amber = (180, 83, 9)
    line_c = (226, 230, 228)

    f_tag = load_cjk_pil_font(22)
    f_h1 = load_cjk_pil_font(42)
    f_meta = load_cjk_pil_font(22)
    f_sec = load_cjk_pil_font(28)
    f_kpi_num = load_cjk_pil_font(54)
    f_kpi_lbl = load_cjk_pil_font(21)
    f_body = load_cjk_pil_font(23)

    d.rounded_rectangle([64, 56, w - 64, h - 56], radius=24, fill=(255, 255, 255), outline=line_c, width=2)
    d.text((108, 98), f"{ev.get('host', '江岸区墨以文化')} · 活动后一页复盘报告", font=f_tag, fill=brand)
    title_lines = _wrap_cjk(str(ev.get("theme") or "文化活动小结"), f_h1, d, w - 216)[:2]
    y = 140
    for ln in title_lines:
        d.text((108, y), ln, font=f_h1, fill=ink)
        y += 56
    meta_str = f"时间：{ev.get('event_date', '')} {ev.get('start_time', '')}–{ev.get('end_time', '')}    地点：{ev.get('venue', '')}"
    for mln in _wrap_cjk(meta_str, f_meta, d, w - 216)[:2]:
        d.text((108, y + 8), mln, font=f_meta, fill=muted)
        y += 34
    y += 28
    d.line([(108, y), (w - 108, y)], fill=line_c, width=2)
    y += 32

    mt = summary.get("metrics") or {}
    total_reg = mt.get("total_registered", len(ev.get("registrations") or []))
    cap = mt.get("capacity", ev.get("capacity", 36))
    att_pct = mt.get("attendance_rate_pct", 0.0)
    avg_rat = mt.get("avg_rating") or '待收集'

    kpis = [
        ("报名席位", f"{total_reg} / {cap}", brand),
        ("现场到场率", f"{att_pct}%", green),
        ("平均满意度", f"{avg_rat} / 5.0", amber),
    ]
    box_w = (w - 216 - 40) // 3
    for idx, (klbl, kval, kcol) in enumerate(kpis):
        bx = 108 + idx * (box_w + 20)
        d.rounded_rectangle([bx, y, bx + box_w, y + 150], radius=16, fill=(248, 249, 248), outline=line_c, width=2)
        d.text((bx + 28, y + 24), klbl, font=f_kpi_lbl, fill=muted)
        d.text((bx + 28, y + 66), kval, font=f_kpi_num, fill=kcol)
    y += 192

    md_raw = str(summary.get("markdown") or "")
    clean_lines = []
    for raw_ln in md_raw.splitlines():
        s = raw_ln.strip()
        if not s or s.startswith("# ") or s.startswith("|---") or s.startswith("| 指标"):
            continue
        s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
        s = re.sub(r"^#+\s*", "【章节】", s)
        if s.startswith("|") and s.endswith("|"):
            cols = [c.strip() for c in s.strip("|").split("|")]
            if len(cols) >= 2:
                s = f"• {cols[0]}：{cols[1]}"
        elif s.startswith("- "):
            s = "• " + s[2:].strip()
        clean_lines.append(s)

    for ln in clean_lines:
        if y > h - 130:
            break
        if ln.startswith("【章节】"):
            y += 14
            d.text((108, y), ln.replace("【章节】", ""), font=f_sec, fill=brand)
            y += 46
        else:
            for wln in _wrap_cjk(ln, f_body, d, w - 216)[:3]:
                d.text((108, y), wln, font=f_body, fill=ink)
                y += 36
            y += 6

    buf = io.BytesIO()
    img.save(buf, format="PDF", resolution=150.0)
    return buf.getvalue()


class TicketCodeCheckinReq(BaseModel):
    code: str = Field(default="")
    rating: int | None = Field(default=None, ge=1, le=5)
    feedback: str = Field(default="", max_length=200)


@app.get("/api/events/{event_id}/qrcode.png")
def api_event_qrcode(event_id: int, request: Request) -> Response:
    ev = get_event(event_id, DB_PATH)
    if not ev:
        raise HTTPException(status_code=404, detail="活动不存在")
    base = _get_public_base_url()
    reg_url = f"{base}/?event={event_id}&view=register"
    qr_im = render_qr_pil(reg_url, box_px=420, ink=(17, 24, 39), bg=(255, 255, 255), quiet_modules=3)
    buf = io.BytesIO()
    qr_im.save(buf, format="PNG")
    return Response(
        content=buf.getvalue(),
        media_type="image/png",
        headers={"Cache-Control": "no-cache, must-revalidate"},
    )


@app.get("/api/registrations/{reg_code}/qrcode.png")
def api_ticket_qrcode(reg_code: str) -> Response:
    code_clean = re.sub(r"[^A-Za-z0-9\-_:]", "", (reg_code or "").strip())[:48]
    if not code_clean:
        raise HTTPException(status_code=400, detail="无效签到码")
    qr_im = render_qr_pil(code_clean, box_px=340, ink=(17, 24, 39), bg=(255, 255, 255), quiet_modules=3)
    buf = io.BytesIO()
    qr_im.save(buf, format="PNG")
    return Response(
        content=buf.getvalue(),
        media_type="image/png",
        headers={"Cache-Control": "no-cache, must-revalidate"},
    )


@app.get("/api/events/{event_id}/wall")
def api_event_wall_snapshot(event_id: int) -> dict[str, Any]:
    snap = _build_bigscreen_snapshot(event_id)
    if not snap:
        raise HTTPException(status_code=404, detail="活动不存在")
    return {"ok": True, **snap}


@app.get("/api/events/{event_id}/stream")
async def api_event_live_stream(event_id: int, request: Request) -> StreamingResponse:
    init_snap = _build_bigscreen_snapshot(event_id)
    if not init_snap:
        raise HTTPException(status_code=404, detail="活动不存在")

    loop = asyncio.get_running_loop()
    q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=64)
    with _SSE_LOCK:
        _SSE_SUBSCRIBERS.setdefault(int(event_id), []).append((loop, q))

    async def _gen():
        try:
            yield f"event: snapshot\ndata: {json.dumps(init_snap, ensure_ascii=False)}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    pkt = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield f"event: roster_update\ndata: {json.dumps(pkt, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            with _SSE_LOCK:
                subs = _SSE_SUBSCRIBERS.get(int(event_id), [])
                if (loop, q) in subs:
                    subs.remove((loop, q))

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream; charset=utf-8",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@app.get("/api/events/{event_id}/registrations.csv")
def api_export_csv(event_id: int) -> Response:
    try:
        fname, payload = export_registrations_csv(event_id, db_path=DB_PATH)
        return Response(
            content=payload,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/events/{event_id}/registrations.xlsx")
def api_export_xlsx(event_id: int) -> Response:
    try:
        fname, payload = export_registrations_xlsx(event_id, db_path=DB_PATH)
        return Response(
            content=payload,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/events/{event_id}/plan.md")
def api_plan_md(event_id: int):
    ev = get_event(event_id, DB_PATH)
    if not ev:
        raise HTTPException(status_code=404, detail="活动不存在")
    return PlainTextResponse(
        plan_to_markdown(ev["plan"]),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{ev["event_code"]}-plan.md"'},
    )


@app.get("/api/events/{event_id}/calendar.ics")
def api_ics(event_id: int):
    ev = get_event(event_id, DB_PATH)
    if not ev:
        raise HTTPException(status_code=404, detail="活动不存在")
    return PlainTextResponse(
        generate_ics(ev),
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{ev["event_code"]}.ics"'},
    )


@app.post("/api/events/{event_id}/register")
def api_register(event_id: int, req: RegCreateReq) -> dict[str, object]:
    try:
        res = register_attendee(
            event_id,
            req.attendee_name,
            req.contact_alias,
            req.consent_single_event,
            phone=req.phone,
            id_card=req.id_card,
            db_path=DB_PATH,
        )
        _broadcast_event_sse(event_id, "register", res.get("registration"))
        return {"ok": True, **res}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/events/{event_id}/reminders/dispatch")
def api_dispatch_reminders(event_id: int) -> dict[str, object]:
    return dispatch_due_reminders(event_id, db_path=DB_PATH)


@app.post("/api/registrations/{reg_id}/checkin")
def api_checkin(reg_id: int, req: CheckinReq) -> dict[str, object]:
    try:
        updated = checkin_attendee(reg_id, rating=req.rating, feedback=req.feedback, db_path=DB_PATH)
        if updated.get("event_id"):
            _broadcast_event_sse(int(updated["event_id"]), "checkin", updated)
        return {"ok": True, "registration": updated}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/events/{event_id}/checkin-by-code")
def api_checkin_by_code(event_id: int, req: TicketCodeCheckinReq) -> dict[str, object]:
    raw_c = (req.code or "").strip().upper()
    if ":" in raw_c:
        raw_c = raw_c.split(":")[-1].strip()
    if not raw_c:
        raise HTTPException(status_code=400, detail="请输入或扫描电子票签到码")
    ev = get_event(event_id, DB_PATH)
    if not ev:
        raise HTTPException(status_code=404, detail="活动不存在")
    hit = None
    for r in ev.get("registrations") or []:
        rc = str(r.get("reg_code") or "").upper()
        nm = str(r.get("attendee_name") or "")
        if rc == raw_c or (len(raw_c) >= 4 and rc.endswith(raw_c)) or nm == (req.code or "").strip():
            hit = r
            break
    if not hit:
        raise HTTPException(status_code=404, detail=f"未找到匹配的本场电子票或报名人：{req.code}")
    updated = checkin_attendee(int(hit["id"]), rating=req.rating, feedback=req.feedback, db_path=DB_PATH)
    _broadcast_event_sse(event_id, "checkin", updated)
    return {"ok": True, "registration": updated}


@app.get("/api/events/{event_id}/summary")
def api_summary(event_id: int, live: bool = True) -> dict[str, object]:
    try:
        base = generate_post_event_summary(event_id, db_path=DB_PATH)
        if live:
            ev = get_event(event_id, DB_PATH)
            if ev:
                return generate_recap_with_llm(ev, base)
        return base
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/events/{event_id}/summary.md")
def api_summary_md(event_id: int, live: bool = False) -> PlainTextResponse:
    try:
        sm = api_summary(event_id, live=live)
        code = str(sm.get("event_code") or f"EVT-{event_id}")
        return PlainTextResponse(
            str(sm.get("markdown") or ""),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{code}-summary.md"'},
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/events/{event_id}/summary.pdf")
def api_summary_pdf(event_id: int, live: bool = False) -> Response:
    ev = get_event(event_id, DB_PATH)
    if not ev:
        raise HTTPException(status_code=404, detail="活动不存在")
    sm = generate_post_event_summary(event_id, db_path=DB_PATH)
    if live:
        sm = generate_recap_with_llm(ev, sm)
    pdf_bytes = _render_summary_pdf_bytes(ev, sm)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{ev["event_code"]}-summary.pdf"'},
    )


@app.post("/api/events/{event_id}/anonymize")
def api_anonymize(event_id: int) -> dict[str, object]:
    res = anonymize_event_attendees(event_id, db_path=DB_PATH)
    _broadcast_event_sse(event_id, "anonymize")
    return res


app.mount("/outputs", StaticFiles(directory=str(OUTPUTS_DIR)), name="outputs")
app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(str(WEB_DIR / "index.html"))


if __name__ == "__main__":
    import argparse
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "3053")))
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port)
