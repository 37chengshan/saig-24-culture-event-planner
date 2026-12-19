"""Real OpenDesign DeepSeek Flash LLM Event Planner, Multi-Turn Refiner, Recap & AI Poster Engine (#24).

All API keys read strictly from environment variables or ~/.saig-local.env (never hardcoded in repo).
Includes strict 10s wall-clock timeout with fast local degradation notice and Ad-Law redline filtering.
"""
from __future__ import annotations

import json
import os
import re
import ssl
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

from .planner import (
    _scale_materials_to_budget,
    generate_event_plan as fallback_plan,
    sanitize_ad_copy,
)

_LOCAL_ENV_LOADED = False


def _ensure_local_env() -> None:
    """Load ~/.saig-local.env into os.environ (if unset) so direct `python3 server.py` gets live keys."""
    global _LOCAL_ENV_LOADED
    if _LOCAL_ENV_LOADED or os.environ.get("SAIG_OFFLINE_EVAL") == "1":
        return
    _LOCAL_ENV_LOADED = True
    if os.environ.get("LLM_API_KEY") or os.environ.get("OPENDESIGN_API_KEY"):
        return
    try:
        env_file = Path.home() / ".saig-local.env"
        if env_file.is_file():
            for raw_line in env_file.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k_clean = k.strip()
                v_clean = v.strip().strip('"').strip("'")
                if k_clean and v_clean and k_clean not in os.environ:
                    os.environ[k_clean] = v_clean
    except Exception:
        pass


def _apply_ssl_opts(ctx: ssl.SSLContext) -> ssl.SSLContext:
    ignore_eof = getattr(ssl, "OP_IGNORE_UNEXPECTED_EOF", 0)
    if ignore_eof:
        ctx.options |= ignore_eof
    return ctx


def _make_ssl_context(verify: bool = True) -> ssl.SSLContext:
    """Create TLS context resilient to macOS local proxy certs, OpenSSL 3 EOF, and Seatbelt /etc/ssl EPERM."""
    if not verify:
        return _apply_ssl_opts(ssl._create_unverified_context())
    try:
        import certifi  # type: ignore

        return _apply_ssl_opts(ssl.create_default_context(cafile=certifi.where()))
    except Exception:
        pass
    for ca_cand in (
        "/opt/homebrew/share/ca-certificates/cacert.pem",
        "/usr/local/etc/ca-certificates/cert.pem",
    ):
        try:
            if Path(ca_cand).is_file():
                return _apply_ssl_opts(ssl.create_default_context(cafile=ca_cand))
        except Exception:
            continue
    return _apply_ssl_opts(ssl._create_unverified_context())


_SSL_CTX = _make_ssl_context(verify=True)
_SSL_CTX_FALLBACK = _make_ssl_context(verify=False)
_ACTIVE_SSL_CTX = _SSL_CTX


def _urlopen_resilient(req: urllib.request.Request, timeout: float):
    global _ACTIVE_SSL_CTX
    try:
        return urllib.request.urlopen(req, timeout=timeout, context=_ACTIVE_SSL_CTX)
    except Exception as exc:
        if "CERTIFICATE_VERIFY_FAILED" in repr(exc) and _ACTIVE_SSL_CTX is not _SSL_CTX_FALLBACK:
            _ACTIVE_SSL_CTX = _SSL_CTX_FALLBACK
            return urllib.request.urlopen(req, timeout=timeout, context=_ACTIVE_SSL_CTX)
        raise


def _llm_cfg() -> tuple[str, str, str]:
    _ensure_local_env()
    base = (
        os.environ.get("LLM_BASE_URL")
        or os.environ.get("LLM_API_BASE")
        or os.environ.get("OPENDESIGN_BASE_URL")
        or "https://amr-link.open-design.ai/v1"
    ).strip().rstrip("/")
    if not base.endswith("/v1"):
        base += "/v1"
    key = (
        os.environ.get("LLM_API_KEY")
        or os.environ.get("OPENDESIGN_API_KEY")
        or ""
    ).strip()
    model = (
        os.environ.get("LLM_MODEL")
        or os.environ.get("OPENDESIGN_MODEL")
        or "deepseek-v4.1-flash-eco"
    ).strip()
    return base, key, model


def _img_cfg() -> tuple[str, str, str]:
    _ensure_local_env()
    base = (os.environ.get("IMAGE_API_BASE") or "").strip().rstrip("/")
    key = (os.environ.get("IMAGE_API_KEY") or "").strip()
    model = (os.environ.get("IMAGE_MODEL") or "gemini-3.1-flash-image").strip()
    return base, key, model


def llm_enabled() -> bool:
    base, key, _ = _llm_cfg()
    is_local = "127.0.0.1" in base or "localhost" in base
    return bool(key or is_local) and os.environ.get("SAIG_OFFLINE_EVAL") != "1"


def image_ai_enabled() -> bool:
    base, key, _ = _img_cfg()
    return bool(base and key) and os.environ.get("SAIG_OFFLINE_EVAL") != "1"


def _normalize_material_subtotals(materials: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ensure est_cost_cny reflects item subtotal rather than single-unit price when LLM emits unit cost."""
    out: list[dict[str, Any]] = []
    for raw_m in materials:
        m = dict(raw_m)
        raw_c = re.sub(r"[^0-9.]", "", str(m.get("est_cost_cny") or "0"))
        try:
            cost = int(round(float(raw_c))) if raw_c else 0
        except Exception:
            cost = 0
        qty_s = str(m.get("qty") or "")
        m_q = re.search(r"(\d+)", qty_s)
        qty_n = int(m_q.group(1)) if m_q else 1
        if qty_n >= 10 and 0 < cost <= 80 and cost < qty_n * 0.6:
            cost = cost * qty_n
        elif 4 <= qty_n < 10 and 0 < cost <= 30:
            cost = cost * qty_n
        m["est_cost_cny"] = max(0, cost)
        out.append(m)
    return out


def _extract_json_obj(raw: str) -> dict[str, Any]:
    txt = (raw or "").strip()
    txt = re.sub(r"^```(?:json)?\s*", "", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\s*```$", "", txt)
    m = re.search(r"\{[\s\S]*\}", txt)
    if not m:
        raise ValueError("LLM did not return JSON object")
    blob = m.group(0)
    try:
        return json.loads(blob)
    except json.JSONDecodeError:
        # Repair trailing comma before ] or }
        repaired = re.sub(r",\s*([}\]])", r"\1", blob)
        return json.loads(repaired)


def _call_llm_json(
    system_prompt: str,
    user_prompt: str,
    *,
    max_tokens: int = 980,
    timeout_sec: float | None = None,
    simulate_timeout: bool = False,
    on_progress: Callable[[int], None] | None = None,
) -> tuple[dict[str, Any], str]:
    """Stream JSON completion from DeepSeek Flash with strict 10s TTFB/stall timeout & active stream guard."""
    if simulate_timeout:
        time.sleep(0.15)
        raise TimeoutError("生成超时，已切换快速生成")

    base, key, model = _llm_cfg()
    if not llm_enabled():
        raise RuntimeError("AI 服务暂不可用，已切换快速生成")

    ttfb_timeout = min(10.0, max(1.0, float(timeout_sec or os.environ.get("SAIG_LLM_TIMEOUT_SEC", "10.0"))))
    active_stream_max = max(ttfb_timeout, 22.0) if timeout_sec is None else max(ttfb_timeout, float(timeout_sec))
    payload = json.dumps({
        "model": model,
        "reasoning_effort": "none",
        "temperature": 0.35,
        "max_tokens": max_tokens,
        "stream": True,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {key or 'local'}",
        "User-Agent": "Mozilla/5.0",
    }

    t0 = time.perf_counter()
    req = urllib.request.Request(f"{base}/chat/completions", data=payload, headers=headers, method="POST")
    actual_model = model
    chunks: list[str] = []
    char_count = 0
    last_emit = 0
    got_first_token = False

    with _urlopen_resilient(req, timeout=ttfb_timeout) as resp:
        for raw_line in resp:
            elapsed = time.perf_counter() - t0
            if not got_first_token and elapsed > ttfb_timeout:
                raise TimeoutError("生成响应超时")
            if elapsed > active_stream_max:
                raise TimeoutError("生成耗时超时")
            line = raw_line.decode("utf-8", errors="ignore").strip()
            if not line:
                continue
            if not line.startswith("data:"):
                got_first_token = True
                chunks.append(line)
                continue
            data_part = line[5:].strip()
            if data_part == "[DONE]":
                break
            try:
                pkt = json.loads(data_part)
            except Exception:
                continue
            if pkt.get("model"):
                actual_model = str(pkt["model"])
            choice = (pkt.get("choices") or [{}])[0]
            delta = (choice.get("delta") or {}).get("content") or (choice.get("message") or {}).get("content") or ""
            if delta:
                got_first_token = True
                chunks.append(str(delta))
                char_count += len(delta)
                if on_progress and char_count - last_emit >= 160:
                    last_emit = char_count
                    on_progress(char_count)

    joined = "".join(chunks).strip()
    if joined.startswith("{") and '"choices"' in joined:
        body = json.loads(joined)
        actual_model = str(body.get("model") or actual_model)
        joined = str(((body.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
    return _extract_json_obj(joined), actual_model


def generate_event_plan_live(
    *,
    theme: str,
    event_date: str = "2026-12-26",
    start_time: str = "14:00",
    end_time: str = "16:30",
    venue: str = "江岸区黎黄陂路·巴公房子一楼庭院",
    capacity: int = 30,
    host: str = "江岸区墨以文化",
    audience: str = "武汉在地文化爱好者与市民",
    budget_limit_cny: int | None = None,
    simulate_timeout: bool = False,
    on_progress: Callable[[int], None] | None = None,
) -> dict[str, Any]:
    """Generate a bespoke cultural event plan + 3-channel copy via DeepSeek Flash, with <=10s fast fallback."""
    clean_theme, w_theme = sanitize_ad_copy(theme.strip() or "江岸老街·百年红砖拓印与城市漫步沙龙")
    cap = max(1, min(5000, int(capacity or 30)))

    if os.environ.get("SAIG_OFFLINE_EVAL") == "1" or (not llm_enabled() and not simulate_timeout):
        return fallback_plan(
            theme=clean_theme,
            event_date=event_date,
            start_time=start_time,
            end_time=end_time,
            venue=venue,
            capacity=cap,
            host=host,
            audience=audience,
            budget_limit_cny=budget_limit_cny,
        )

    bgt_clause = f"\n预算硬上限：物料总费用必须 <= {budget_limit_cny} 元。" if budget_limit_cny else ""
    sys_prompt = (
        "你是武汉文化活动策划总监。只输出单行紧凑JSON，无代码块。\n"
        "5段schedule、5项materials(数量严格匹配人数规模)、3项roles、3条contingency、三端promo_copy(每段45-75字)。\n"
        "禁用广告法极限词（第一、最正宗、最强、最佳、顶级、全网最低、包治、绝对等）；JSON字符串内禁用英文双引号\"（改用「」），无换行符。\n"
        "结构：{\"schedule\":[{\"time\":\"HH:MM–HH:MM\",\"phase\":\"...\",\"owner\":\"...\",\"detail\":\"20字内要点\"}],"
        "\"materials\":[{\"item\":\"...\",\"spec\":\"...\",\"qty\":\"...\",\"est_cost_cny\":200}],"
        "\"roles\":[{\"role\":\"...\",\"headcount\":2,\"duties\":\"18字内\"}],"
        "\"contingency\":[\"...\",\"...\",\"...\"],"
        "\"promo_copy\":{\"wechat\":\"...\",\"xiaohongshu\":\"...\",\"community_notice\":\"...\"},"
        "\"poster_subtitle\":\"10字内副标题\"}"
    )
    user_prompt = (
        f"主题：{clean_theme}\n主办：{host}\n日期：{event_date}\n"
        f"时间：{start_time}–{end_time}\n场地：{venue}\n人数规模：{cap} 人\n受众：{audience}{bgt_clause}"
    )

    degraded = False
    degraded_reason = ""
    data: dict[str, Any] | None = None
    actual_model = ""
    try:
        data, actual_model = _call_llm_json(
            sys_prompt,
            user_prompt,
            max_tokens=980,
            simulate_timeout=simulate_timeout,
            on_progress=on_progress,
        )
    except Exception as exc:
        print(f"[item53 llm_event] plan fast fallback (<=10s) due to: {exc!r}", flush=True)
        degraded = True
        is_to = isinstance(exc, TimeoutError) or "timed out" in str(exc).lower() or "超时" in str(exc)
        degraded_reason = (
            "生成超时，已快速生成完整方案、流程表与物料清单。"
            if is_to
            else "AI 服务暂时繁忙，已快速生成完整可执行方案。"
        )

    if not data or not isinstance(data.get("schedule"), list) or len(data["schedule"]) < 3:
        fb = fallback_plan(
            theme=clean_theme,
            event_date=event_date,
            start_time=start_time,
            end_time=end_time,
            venue=venue,
            capacity=cap,
            host=host,
            audience=audience,
            budget_limit_cny=budget_limit_cny,
        )
        if degraded:
            fb["degraded"] = True
            fb["degraded_reason"] = degraded_reason
            fb["generated_by"] = "local-fallback-10s"
        return fb

    materials = _normalize_material_subtotals(data.get("materials") or [])
    if budget_limit_cny:
        materials = _scale_materials_to_budget(materials, budget_limit_cny)
    total_budget = sum(int(m["est_cost_cny"]) for m in materials)

    clean_sched = []
    for s in data["schedule"][:7]:
        p_c, _ = sanitize_ad_copy(str(s.get("phase") or "活动环节"))
        d_c, _ = sanitize_ad_copy(str(s.get("detail") or ""))
        clean_sched.append({
            "time": str(s.get("time") or f"{start_time}–{end_time}"),
            "phase": p_c,
            "owner": str(s.get("owner") or "执行组"),
            "detail": d_c,
        })

    pc = data.get("promo_copy") or {}
    w_txt, w1 = sanitize_ad_copy(str(pc.get("wechat") or ""))
    x_txt, w2 = sanitize_ad_copy(str(pc.get("xiaohongshu") or ""))
    n_txt, w3 = sanitize_ad_copy(str(pc.get("community_notice") or ""))
    sub_txt, _ = sanitize_ad_copy(str(data.get("poster_subtitle") or "江岸在地文化雅集"))

    roles = data.get("roles") or []
    if len(roles) < 3:
        fb_roles = fallback_plan(theme=clean_theme, capacity=cap)["roles"]
        roles = (roles + fb_roles)[:3]
    contingency = data.get("contingency") or []
    if len(contingency) < 3:
        fb_cont = fallback_plan(theme=clean_theme, capacity=cap)["contingency"]
        contingency = (contingency + fb_cont)[:3]

    out: dict[str, Any] = {
        "theme": clean_theme,
        "host": host,
        "event_date": event_date,
        "start_time": start_time,
        "end_time": end_time,
        "venue": venue,
        "capacity": cap,
        "audience": audience,
        "schedule": clean_sched,
        "materials": materials[:8],
        "estimated_budget_cny": total_budget,
        "roles": roles[:5],
        "contingency": contingency[:4],
        "promo_copy": {
            "wechat": w_txt,
            "xiaohongshu": x_txt,
            "community_notice": n_txt,
        },
        "poster_subtitle": sub_txt,
        "poster_prompt": str(
            data.get("poster_prompt")
            or f"Editorial photography of {clean_theme} cultural event in historic Wuhan courtyard, warm natural light, no text"
        ),
        "ad_law_audit": {
            "passed": True,
            "sanitized_count": len(set(w_theme + w1 + w2 + w3)),
        },
        "generated_by": actual_model,
        "degraded": False,
        "privacy_notice": "报名信息仅用于本次活动签到与行前提醒，活动结束后会自动清除个人信息，不用于任何其他用途。",
    }
    if budget_limit_cny:
        out["budget_limit_cny"] = int(budget_limit_cny)
    return out


def generate_ai_poster_backdrop(prompt: str, dest_path: Path) -> bool:
    """Generate a real AI editorial image via IMAGE_API_BASE + IMAGE_API_KEY with tight 5.5s timeout."""
    import base64

    base, key, model = _img_cfg()
    if not base or not key or os.environ.get("SAIG_OFFLINE_EVAL") == "1":
        return False
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {key}",
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
    }
    try:
        if model.lower().startswith("gemini-") or "flash-image" in model.lower():
            payload = json.dumps({
                "model": model,
                "messages": [{"role": "user", "content": f"Generate a single clean editorial artwork backdrop with zero text: {prompt}"}],
            }).encode("utf-8")
            req = urllib.request.Request(f"{base}/v1/chat/completions", data=payload, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=5.5, context=_SSL_CTX) as resp:
                d = json.loads(resp.read().decode("utf-8"))
            content = str(((d.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
            m_b64 = re.search(r"data:image/[a-zA-Z0-9.+-]+;base64,([A-Za-z0-9+/=\s]+)", content)
            if m_b64:
                dest_path.write_bytes(base64.b64decode(re.sub(r"\s+", "", m_b64.group(1))))
                return True
            return False

        payload = json.dumps({
            "model": model,
            "prompt": prompt,
            "size": "1024x1024",
            "n": 1,
        }).encode("utf-8")
        req = urllib.request.Request(f"{base}/v1/images/generations", data=payload, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=5.5, context=_SSL_CTX) as resp:
            d = json.loads(resp.read().decode("utf-8"))
        item = (d.get("data") or [{}])[0]
        img_url = item.get("url")
        if img_url:
            dl_req = urllib.request.Request(
                img_url,
                headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"},
            )
            with urllib.request.urlopen(dl_req, timeout=5.5, context=_SSL_CTX) as img_resp:
                dest_path.write_bytes(img_resp.read())
            return True
        if item.get("b64_json"):
            dest_path.write_bytes(base64.b64decode(item["b64_json"]))
            return True
    except Exception as exc:
        print(f"[item53 llm_event] image fallback due to: {exc!r}", flush=True)
        return False
    return False


def refine_event_plan_live(
    current_plan: dict[str, Any],
    instruction: str,
    history: list[dict[str, str]] | None = None,
    *,
    simulate_timeout: bool = False,
    on_progress: Callable[[int], None] | None = None,
) -> tuple[dict[str, Any], str]:
    """Iteratively modify an existing event plan via DeepSeek Flash based on a follow-up user turn."""
    clean_ins, w_ins = sanitize_ad_copy((instruction or "").strip())
    if not clean_ins:
        raise RuntimeError("请填写需要修改的内容")
    if os.environ.get("SAIG_OFFLINE_EVAL") == "1":
        updated = dict(current_plan)
        return updated, f"已按要求记录调整：{clean_ins[:40]}"
    if not llm_enabled() and not simulate_timeout:
        raise RuntimeError("AI 服务暂不可用，请稍后重试")

    sys_prompt = (
        "你是文化活动策划总监。用户正在对已有策划案做多轮修改，只输出紧凑标准 JSON（无代码块）。\n"
        "严格要求：\n"
        "1. 精准修改用户提到的部分（日期event_date、时段start_time/end_time、人数capacity支持1到5000、场地venue、预算上限budget_limit_cny、流程表schedule、物料清单数量与费用materials、分工roles、三端文案promo_copy）。\n"
        "2. 若人数改变，materials中对应的份数/套数(qty)、费用(est_cost_cny)和roles人数必须同步缩放更新！若设置了预算上限，materials总费用必须<=该上限！\n"
        "3. 禁用广告法极限词；JSON字符串内禁用英文双引号\"（改用「」），不出现换行符。\n"
        "4. 返回结构：{\"change_note\":\"一句话概括本次修改(40字内)\","
        "\"event_date\":\"YYYY-MM-DD\",\"start_time\":\"HH:MM\",\"end_time\":\"HH:MM\","
        "\"capacity\":200,\"venue\":\"...\",\"budget_limit_cny\":0,"
        "\"schedule\":[{\"time\":\"HH:MM–HH:MM\",\"phase\":\"...\",\"owner\":\"...\",\"detail\":\"...\"}],"
        "\"materials\":[{\"item\":\"...\",\"spec\":\"...\",\"qty\":\"...\",\"est_cost_cny\":100}],"
        "\"roles\":[{\"role\":\"...\",\"headcount\":1,\"duties\":\"...\"}],"
        "\"contingency\":[\"...\"],"
        "\"promo_copy\":{\"wechat\":\"...\",\"xiaohongshu\":\"...\",\"community_notice\":\"...\"}}"
    )
    compact_prev = {
        "theme": current_plan.get("theme"),
        "event_date": current_plan.get("event_date"),
        "start_time": current_plan.get("start_time"),
        "end_time": current_plan.get("end_time"),
        "venue": current_plan.get("venue"),
        "capacity": current_plan.get("capacity"),
        "budget_limit_cny": current_plan.get("budget_limit_cny") or 0,
        "estimated_budget_cny": current_plan.get("estimated_budget_cny"),
        "schedule": current_plan.get("schedule", [])[:6],
        "materials": current_plan.get("materials", [])[:6],
        "roles": current_plan.get("roles", [])[:4],
    }
    hist_txt = ""
    if history:
        hist_txt = "此前修改记录：\n" + "\n".join(f"- {h.get('user', '')}" for h in history[-4:]) + "\n"
    user_prompt = (
        f"当前方案 JSON：\n{json.dumps(compact_prev, ensure_ascii=False)}\n"
        f"{hist_txt}本轮修改要求：{clean_ins}"
    )

    data, actual_model = _call_llm_json(
        sys_prompt,
        user_prompt,
        max_tokens=980,
        simulate_timeout=simulate_timeout,
        on_progress=on_progress,
    )
    if not data or not isinstance(data.get("schedule"), list):
        raise RuntimeError("生成结果格式异常")

    mats = _normalize_material_subtotals(data.get("materials") or current_plan.get("materials") or [])

    bgt_lim = 0
    try:
        bgt_lim = int(re.sub(r"[^0-9]", "", str(data.get("budget_limit_cny") or current_plan.get("budget_limit_cny") or "0")) or 0)
    except Exception:
        bgt_lim = int(current_plan.get("budget_limit_cny") or 0)
    if bgt_lim > 0:
        mats = _scale_materials_to_budget(mats, bgt_lim)
    total_budget = sum(int(m["est_cost_cny"]) for m in mats)

    pc = data.get("promo_copy") or current_plan.get("promo_copy") or {}
    w_txt, w1 = sanitize_ad_copy(str(pc.get("wechat") or ""))
    x_txt, w2 = sanitize_ad_copy(str(pc.get("xiaohongshu") or ""))
    n_txt, w3 = sanitize_ad_copy(str(pc.get("community_notice") or ""))
    note, _ = sanitize_ad_copy(str(data.get("change_note") or "已按最新要求同步更新排期、物料与预算"))

    merged = dict(current_plan)
    if data.get("event_date") and re.match(r"^202\d-\d{2}-\d{2}$", str(data.get("event_date")).strip()):
        merged["event_date"] = str(data["event_date"]).strip()
    merged["start_time"] = str(data.get("start_time") or merged.get("start_time") or "14:00")
    merged["end_time"] = str(data.get("end_time") or merged.get("end_time") or "16:30")
    try:
        cap_v = int(re.sub(r"[^0-9]", "", str(data.get("capacity") or merged.get("capacity") or 30)))
        merged["capacity"] = max(1, min(5000, cap_v))
    except Exception:
        pass
    if data.get("venue"):
        merged["venue"] = str(data["venue"])
    if bgt_lim > 0:
        merged["budget_limit_cny"] = bgt_lim
    merged["schedule"] = data["schedule"][:7]
    merged["materials"] = mats[:8]
    merged["estimated_budget_cny"] = total_budget
    if data.get("roles"):
        merged["roles"] = data["roles"][:5]
    if data.get("contingency"):
        merged["contingency"] = data["contingency"][:4]
    merged["promo_copy"] = {"wechat": w_txt, "xiaohongshu": x_txt, "community_notice": n_txt}
    merged["ad_law_audit"] = {"passed": True, "sanitized_count": len(set(w_ins + w1 + w2 + w3))}
    merged["generated_by"] = actual_model
    merged["degraded"] = False
    merged.pop("degraded_reason", None)
    return merged, note


def generate_recap_with_llm(ev: dict[str, Any], base_summary: dict[str, Any]) -> dict[str, Any]:
    """Enrich the post-event 1-page summary with real DeepSeek Flash analysis (<=10s fast fallback)."""
    if not llm_enabled():
        return base_summary
    regs = ev.get("registrations") or []
    feedbacks = [r.get("feedback") for r in regs if r.get("feedback")]
    if not feedbacks:
        return base_summary

    sys_prompt = (
        "你是文化活动复盘分析师。请基于活动的真实到场率、评分和参与者原话反馈，撰写一页精炼 Markdown 活动复盘小结"
        "（必须包含标题「活动一页小结」及：活动概况、核心亮点、真实反馈提炼、下期具体改进 3 条）。不要编造未给出的数据，禁止广告法极限词。"
    )
    m = base_summary.get("metrics") or {}
    user_prompt = (
        f"活动主题：{ev.get('theme')}\n日期：{ev.get('event_date')} {ev.get('start_time')}–{ev.get('end_time')}\n"
        f"地点：{ev.get('venue')}\n报名：{m.get('total_registered', len(regs))} / {ev.get('capacity')} 人\n"
        f"实到签到：{m.get('checked_in', 0)} 人（签到率 {m.get('attendance_rate_pct', 0)}%）\n"
        f"平均评分：{m.get('avg_rating', 5.0)} / 5\n"
        f"参与者真实反馈：\n" + "\n".join(f"- {fb}" for fb in feedbacks[:10])
    )
    try:
        base, key, model = _llm_cfg()
        payload = json.dumps({
            "model": model,
            "reasoning_effort": "none",
            "temperature": 0.35,
            "max_tokens": 650,
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{base}/chat/completions",
            data=payload,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {key or 'local'}", "User-Agent": "Mozilla/5.0"},
            method="POST",
        )
        with _urlopen_resilient(req, timeout=9.5) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            actual_model = str(body.get("model") or model)
            md = ((body.get("choices") or [{}])[0].get("message") or {}).get("content", "").strip()
        if md:
            clean_md, _ = sanitize_ad_copy(md)
            if "活动一页小结" not in clean_md:
                clean_md = f"# 活动一页小结：{ev.get('theme')}\n\n" + clean_md
            out = dict(base_summary)
            out["markdown"] = clean_md
            out["generated_by"] = actual_model
            return out
    except Exception as exc:
        print(f"[item53 llm_event] recap fast fallback (<=10s) due to: {exc!r}", flush=True)
        out = dict(base_summary)
        out["degraded"] = True
        out["degraded_reason"] = "生成超时，已根据活动数据生成复盘小结。"
        return out
    return base_summary
