"""FastAPI server for SAIG item53 (#24 Cultural Event Planner & Registration Assistant) on port 3053.
Upgraded with real DeepSeek Flash planning/recap + real AI editorial poster generation + SSE stream.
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
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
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
from engine.planner import generate_event_plan, plan_to_markdown, sanitize_ad_copy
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
from engine.registration_db import (
    DB_PATH,
    anonymize_event_attendees,
    checkin_attendee,
    create_event,
    dispatch_due_reminders,
    generate_ics,
    generate_post_event_summary,
    get_conn,
    get_event,
    init_db,
    list_events,
    register_attendee,
)

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
OUTPUTS_DIR = BASE_DIR / "outputs"
OUTPUTS_REL = Path("outputs")
OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
init_db(DB_PATH)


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
    return ev


def _apply_deterministic_refine_overrides(
    ev: dict[str, Any],
    updated_plan: dict[str, Any],
    instruction: str,
) -> None:
    """Lock original event title and supplement explicit time/venue/capacity tweaks when unchanged."""
    updated_plan["theme"] = ev["theme"]
    updated_plan["event_date"] = str(updated_plan.get("event_date") or ev.get("event_date") or "2026-12-26")

    ins = (instruction or "").strip()
    if (
        updated_plan.get("start_time") == ev.get("start_time")
        and updated_plan.get("end_time") == ev.get("end_time")
    ):
        m_tr = re.search(r"(\d{1,2}:\d{2})\s*(?:[-–—~至到])\s*(\d{1,2}:\d{2})", ins)
        if m_tr:
            st_h, st_m = m_tr.group(1).split(":", 1)
            et_h, et_m = m_tr.group(2).split(":", 1)
            updated_plan["start_time"] = f"{int(st_h):02d}:{st_m}"
            updated_plan["end_time"] = f"{int(et_h):02d}:{et_m}"

    try:
        cur_cap = int(updated_plan.get("capacity", ev.get("capacity", 30)))
    except Exception:
        cur_cap = int(ev.get("capacity", 30))
    if cur_cap == int(ev.get("capacity", 30)):
        m_cap = re.search(
            r"(?:人数|规模|名额|席位|限额|限)\s*(?:改[为到成]|调整[为到成]|增至|缩减[为到]|调[为到]|设[为成]|压到|控制在)?\s*(\d{1,3})\s*(?:人|席|位)",
            ins,
        )
        if m_cap:
            updated_plan["capacity"] = max(5, min(200, int(m_cap.group(1))))

    if str(updated_plan.get("venue") or "") == str(ev.get("venue") or ""):
        m_ven = re.search(
            r"(?:地点|场地|位置|地址)\s*(?:改[为到成]|换[为到成]|移[至到]|调整[为到成]|设在)\s*([^，,。；;\n]{3,48})",
            ins,
        )
        if m_ven:
            updated_plan["venue"] = m_ven.group(1).strip()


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

    host_origin = (os.environ.get("PUBLIC_EVENT_BASE_URL") or "http://127.0.0.1:3053").strip().rstrip("/")
    reg_url = f"{host_origin}/?event={event_id}&view=register"

    foot_y = h - 252
    draw.line([(64, foot_y), (w - 64, foot_y)], fill=line_col, width=2)
    _draw_real_qr_box(canvas, 64, foot_y + 22, 164, reg_url=reg_url, ink=ink)

    f_cta = load_cjk_pil_font(28)
    f_small = load_cjk_pil_font(21)
    draw.text((248, foot_y + 28), "扫码直达预约席位", font=f_cta, fill=brand)
    draw.text((248, foot_y + 72), f"活动编号：{event_code}  ·  {visual_credit}", font=f_small, fill=ink)
    draw.text((248, foot_y + 108), "隐私红线：报名信息仅用于本次活动签到与行前提醒", font=f_small, fill=muted)
    draw.text((248, foot_y + 142), "活动结束后一键脱敏归档，不作跨活动营销", font=f_small, fill=muted)
    draw.rectangle([64, hero_h, 148, hero_h + 5], fill=accent)

    abs_poster_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        raw_tmp = Path(tmp.name)
    canvas.save(raw_tmp, format="PNG")

    label_txt = "AI生成主视觉与海报 · 墨以文化" if used_ai_visual else "AI辅助生成海报 · 墨以文化"
    model_used = "Seedream-5-Flash+SAIG-Poster/2.0" if used_ai_visual else "SAIG-Item53-PosterGen/2.0"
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
                    "江岸区墨以文化·SAIG活动策划助手",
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
                producer="江岸区墨以文化·SAIG活动策划助手",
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

app = FastAPI(title="SAIG item53 — 文化活动策划与报名助手 (#24)", version="2.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def _no_cache_outputs_middleware(request: Request, call_next):
    resp = await call_next(request)
    if request.url.path.startswith("/outputs/"):
        resp.headers["Cache-Control"] = "no-cache, must-revalidate"
    return resp


class EventCreateReq(BaseModel):
    theme: str = Field(..., min_length=2, max_length=120)
    event_date: str = Field(default="2026-12-26")
    start_time: str = Field(default="14:00")
    end_time: str = Field(default="16:30")
    venue: str = Field(default="江岸区黎黄陂路·巴公房子一楼庭院及平和打包厂", max_length=120)
    capacity: int = Field(default=30, ge=5, le=200)
    host: str = Field(default="江岸区墨以文化", max_length=60)


class RegCreateReq(BaseModel):
    attendee_name: str = Field(..., min_length=1, max_length=40)
    contact_alias: str = Field(..., min_length=2, max_length=60)
    consent_single_event: bool = False


class CheckinReq(BaseModel):
    rating: int | None = Field(default=None, ge=1, le=5)
    feedback: str = Field(default="", max_length=200)


class RefineReq(BaseModel):
    instruction: str = Field(..., min_length=2, max_length=240)
    history: list[dict[str, str]] = Field(default_factory=list)


def seed_default_sample() -> dict[str, Any]:
    """Ensure one complete Jiang'an sample event exists with realistic virtual registrations & summary."""
    events = list_events(DB_PATH)
    if events:
        return get_event(events[0]["id"], DB_PATH)  # type: ignore

    plan = generate_event_plan(
        theme="江岸老街·百年红砖拓印与城市漫步沙龙",
        event_date="2026-12-26",
        start_time="14:00",
        end_time="16:30",
        venue="江岸区黎黄陂路·巴公房子一楼庭院及平和打包厂",
        capacity=30,
        host="江岸区墨以文化",
    )
    poster_name = "EVT-SAMPLE-01_poster.png"
    ev = create_event(plan, poster_rel=poster_name, event_code="EVT-SAMPLE-01", db_path=DB_PATH)
    _generate_poster_rel(plan, poster_name, event_code="EVT-SAMPLE-01", event_id=ev["id"])

    samples = [
        ("林清（虚拟）", "wx-demo-linqing", 5, "巴公房子历史出处讲得特别清楚，红砖拓印很有成就感。"),
        ("陈默（虚拟）", "wx-demo-chenmo", 5, "黎黄陂路到平和打包厂的路线安排松弛有度，提醒很及时。"),
        ("周晚（虚拟）", "wx-demo-zhouwan", 4, "建议下次多准备几种拱窗印章模板。"),
    ]
    for name, alias, rating, fb in samples:
        res = register_attendee(ev["id"], name, alias, True, db_path=DB_PATH)
        checkin_attendee(res["registration"]["id"], rating=rating, feedback=fb, db_path=DB_PATH)
    dispatch_due_reminders(ev["id"], db_path=DB_PATH)
    return get_event(ev["id"], DB_PATH)  # type: ignore


# Production tool mode: no pre-seeded fake events/attendees on startup.
# All data originates strictly from real user creation, registration & check-in.


@app.get("/api/health")
def health() -> dict[str, object]:
    import os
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
    # Deduplicate by normalized theme (keep newest id per theme)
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
def api_create_event(req: EventCreateReq) -> dict[str, object]:
    plan = generate_event_plan_live(
        theme=req.theme,
        event_date=req.event_date,
        start_time=req.start_time,
        end_time=req.end_time,
        venue=req.venue,
        capacity=req.capacity,
        host=req.host,
    )
    temp_ev = create_event(plan, poster_rel="", db_path=DB_PATH)
    code = temp_ev["event_code"]
    poster_name = f"{code}_poster.png"
    poster_meta = _generate_poster_rel(plan, poster_name, event_code=code, event_id=temp_ev["id"])

    conn = get_conn(DB_PATH)
    conn.execute("UPDATE events SET poster_rel = ? WHERE id = ?", (poster_name, temp_ev["id"]))
    conn.commit()
    conn.close()

    ev = _attach_poster_version(get_event(temp_ev["id"], DB_PATH))
    return {"ok": True, "event": ev, "poster": poster_meta}


@app.post("/api/events/stream")
def api_create_event_stream(req: EventCreateReq) -> StreamingResponse:
    """SSE endpoint streaming live DeepSeek Flash event planning + real AI poster generation steps."""
    def _gen() -> Iterator[str]:
        def _fmt(ev_name: str, data: dict[str, Any]) -> str:
            return f"event: {ev_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

        t0 = time.perf_counter()
        yield _fmt("step", {
            "stage": "planning",
            "title": "DeepSeek Flash 实时生成专属策划案与三端文案",
            "sub": f"正在围绕「{req.theme}」编制分时段排期、物料预算与应急预案…",
            "ms": 0,
        })
        try:
            plan = generate_event_plan_live(
                theme=req.theme,
                event_date=req.event_date,
                start_time=req.start_time,
                end_time=req.end_time,
                venue=req.venue,
                capacity=req.capacity,
                host=req.host,
            )
        except Exception as exc:
            yield _fmt("error", {"error": True, "message": "模型暂不可用，请稍后重试", "detail": str(exc)[:120]})
            return
        t_plan = int((time.perf_counter() - t0) * 1000)
        yield _fmt("step", {
            "stage": "plan_done",
            "title": "策划案与广告法合规自检完成",
            "sub": f"{len(plan.get('schedule', []))} 段流程 · 预算 ¥{plan.get('estimated_budget_cny', 0)} · 模型：{plan.get('generated_by', '')}",
            "ms": t_plan,
        })

        t1 = time.perf_counter()
        yield _fmt("step", {
            "stage": "poster",
            "title": "生成 1080×1620 主题海报并写入 AI 双重标识",
            "sub": "调用 AI 生图合成主视觉并写入显式角标与 GB 45438-2025 PNG 隐式元数据…",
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
        poster_ts = int(time.time() * 1000)
        ev = _attach_poster_version(get_event(temp_ev["id"], DB_PATH), override_ts=poster_ts)
        yield _fmt("done", {
            "ok": True,
            "event": ev,
            "poster": poster_meta,
            "poster_updated_at": poster_ts,
            "poster_url": f"/outputs/{poster_name}?v={poster_ts}",
            "model": plan.get("generated_by", ""),
            "plan_ms": t_plan,
            "poster_ms": t_poster,
            "total_ms": int((time.perf_counter() - t0) * 1000),
        })

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream; charset=utf-8",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/events/{event_id}/refine/stream")
def api_refine_event_stream(event_id: int, req: RefineReq) -> StreamingResponse:
    """Multi-turn iterative refinement of an existing event plan + millisecond local Pillow poster text-layer redraw."""
    ev = get_event(event_id, DB_PATH)
    if not ev:
        raise HTTPException(status_code=404, detail="活动不存在")

    def _gen() -> Iterator[str]:
        def _fmt(ev_name: str, data: dict[str, Any]) -> str:
            return f"event: {ev_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

        t0 = time.perf_counter()
        yield _fmt("step", {"stage": "refining", "title": "基于上轮方案迭代调整", "sub": req.instruction[:26], "ms": 0})
        try:
            updated_plan, change_note = refine_event_plan_live(ev["plan"], req.instruction, req.history)
        except Exception as exc:
            yield _fmt("error", {"error": True, "message": "模型暂不可用，请稍后重试", "detail": str(exc)[:120]})
            return
        _apply_deterministic_refine_overrides(ev, updated_plan, req.instruction)
        t_ref = int((time.perf_counter() - t0) * 1000)

        poster_name = Path(str(ev.get("poster_rel") or "")).name or f"{ev['event_code']}_poster.png"
        conn = get_conn(DB_PATH)
        conn.execute(
            "UPDATE events SET start_time = ?, end_time = ?, venue = ?, capacity = ?, plan_json = ?, poster_rel = ? WHERE id = ?",
            (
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
        poster_ts = int(time.time() * 1000)

        yield _fmt("step", {
            "stage": "poster_redraw",
            "title": "本地重绘海报文字层与真二维码",
            "sub": f"{updated_plan.get('start_time', ev['start_time'])}–{updated_plan.get('end_time', ev['end_time'])} · {str(updated_plan.get('venue', ev['venue']))[:18]}",
            "ms": t_poster,
        })

        fresh_ev = _attach_poster_version(get_event(event_id, DB_PATH), override_ts=poster_ts)
        yield _fmt("done", {
            "ok": True,
            "event": fresh_ev,
            "poster": poster_meta,
            "poster_updated_at": poster_ts,
            "poster_url": f"/outputs/{poster_name}?v={poster_ts}",
            "change_note": change_note,
            "model": updated_plan.get("generated_by", ""),
            "plan_ms": t_ref,
            "poster_ms": t_poster,
            "elapsed_ms": int((time.perf_counter() - t0) * 1000),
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
        res = register_attendee(event_id, req.attendee_name, req.contact_alias, req.consent_single_event, db_path=DB_PATH)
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
        return {"ok": True, "registration": updated}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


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


@app.post("/api/events/{event_id}/anonymize")
def api_anonymize(event_id: int) -> dict[str, object]:
    return anonymize_event_attendees(event_id, db_path=DB_PATH)


app.mount("/outputs", StaticFiles(directory=str(OUTPUTS_DIR)), name="outputs")
app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(str(WEB_DIR / "index.html"))


if __name__ == "__main__":
    import argparse
    import os
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "3053")))
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port)
