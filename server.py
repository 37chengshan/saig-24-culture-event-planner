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
import time
from pathlib import Path
from typing import Any, Iterator

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from engine.llm_event import (
    generate_event_plan_live,
    generate_recap_with_llm,
    image_ai_enabled,
    llm_enabled,
    refine_event_plan_live,
)
from engine.planner import generate_event_plan, plan_to_markdown
from engine.poster_gen import generate_event_poster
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


_normalize_ai_labels_manifest()

app = FastAPI(title="SAIG item53 — 文化活动策划与报名助手 (#24)", version="2.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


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

    ev = get_event(temp_ev["id"], DB_PATH)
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
        ev = get_event(temp_ev["id"], DB_PATH)
        yield _fmt("done", {
            "ok": True,
            "event": ev,
            "poster": poster_meta,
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
    """Multi-turn iterative refinement of an existing event plan via DeepSeek Flash (SSE)."""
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
        t_ref = int((time.perf_counter() - t0) * 1000)

        conn = get_conn(DB_PATH)
        conn.execute(
            "UPDATE events SET start_time = ?, end_time = ?, venue = ?, capacity = ?, plan_json = ? WHERE id = ?",
            (
                updated_plan.get("start_time", ev["start_time"]),
                updated_plan.get("end_time", ev["end_time"]),
                updated_plan.get("venue", ev["venue"]),
                int(updated_plan.get("capacity", ev["capacity"])),
                json.dumps(updated_plan, ensure_ascii=False),
                event_id,
            ),
        )
        conn.commit()
        conn.close()

        fresh_ev = get_event(event_id, DB_PATH)
        yield _fmt("done", {
            "ok": True,
            "event": fresh_ev,
            "change_note": change_note,
            "model": updated_plan.get("generated_by", ""),
            "elapsed_ms": t_ref,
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
    return {"event": ev}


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
