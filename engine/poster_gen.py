"""1080x1620 cultural event poster generator (#24) using real AI imagery (or Wikimedia real photo fallback)
and dual explicit + implicit AI marks (GB 45438-2025)."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps, PngImagePlugin

from .llm_event import generate_ai_poster_backdrop
from .qr_pure import render_qr_pil

BASE_DIR = Path(__file__).resolve().parent.parent
PHOTOS_DIR = BASE_DIR / "web" / "assets" / "photos"


def _resolve_item51_cli() -> Path:
    for cand in (
        BASE_DIR.parent / "item51-culture-aigc" / "bin" / "aigc-mark",
        BASE_DIR.parent.parent / "25" / "repo" / "bin" / "aigc-mark",
        BASE_DIR.parent.parent / "22" / "repo" / "bin" / "aigc-mark",
    ):
        if cand.is_file():
            return cand
    return BASE_DIR.parent / "item51-culture-aigc" / "bin" / "aigc-mark"


ITEM51_CLI = _resolve_item51_cli()

FALLBACK_PHOTOS = [
    ("bagong_side.jpg", "Towerman · CC BY-SA 3.0"),
    ("pinghe_packing.jpg", "Windmemories · CC BY-SA 4.0"),
    ("song_qingling.jpg", "Windmemories · CC BY-SA 4.0"),
]


def load_cjk_pil_font(size: int):
    for p_str in (
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    ):
        p = Path(p_str)
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size=size, index=0)
            except Exception:
                continue
    return ImageFont.load_default()


def _wrap_cjk(text: str, font, draw: ImageDraw.ImageDraw, max_w: int) -> list[str]:
    lines: list[str] = []
    cur = ""
    for ch in text:
        cand = cur + ch
        bw = draw.textbbox((0, 0), cand, font=font)[2]
        if bw <= max_w or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines


def _draw_real_qr_box(
    canvas: Image.Image,
    x: int,
    y: int,
    size: int,
    reg_url: str,
    ink: tuple[int, int, int],
) -> None:
    """Render an authentic, optically scannable ISO/IEC 18004 QR code pointing to `reg_url`."""
    qr_img = render_qr_pil(reg_url, box_px=size, ink=ink, bg=(255, 255, 255), quiet_modules=3)
    canvas.paste(qr_img, (x, y))


def _apply_builtin_dual_mark(
    raw_img_path: Path,
    out_path: Path,
    *,
    label: str,
    producer: str,
    model_name: str,
    work_title: str,
    source_desc: str,
) -> dict[str, Any]:
    """Self-contained explicit + GB 45438-2025 PNG iTXt/tEXt implicit marker when sibling item51 CLI is absent."""
    img = Image.open(raw_img_path).convert("RGBA")
    w, h = img.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    f_wm = load_cjk_pil_font(24)
    tb = od.textbbox((0, 0), label, font=f_wm)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    pad_x, pad_y = 18, 10
    bx1, by1 = w - 28, h - 24
    bx0, by0 = bx1 - tw - pad_x * 2, by1 - th - pad_y * 2
    od.rounded_rectangle([bx0, by0, bx1, by1], radius=8, fill=(20, 28, 27, 210), outline=(255, 255, 255, 160), width=1)
    od.text((bx0 + pad_x, by0 + pad_y - 2), label, font=f_wm, fill=(255, 255, 255, 245))
    marked = Image.alpha_composite(img, overlay).convert("RGB")

    now_iso = datetime.now(timezone.utc).isoformat()
    digest = hashlib.sha256(f"{work_title}|{now_iso}".encode("utf-8")).hexdigest()[:16]
    aigc_payload = {
        "Label": "1",
        "ContentProducer": producer,
        "ProduceID": f"SAIG24-{digest}",
        "ReservedCode1": "GB45438-2025",
        "ContentPropagator": producer,
        "PropagateID": f"PROP-{digest}",
        "ReservedCode2": model_name,
        "ExplicitLabel": label,
        "Source": source_desc,
        "Timestamp": now_iso,
    }
    pnginfo = PngImagePlugin.PngInfo()
    pnginfo.add_itxt("AIGC", json.dumps(aigc_payload, ensure_ascii=False))
    pnginfo.add_text("AIGC_Label", label)
    pnginfo.add_text("Software", model_name)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    marked.save(out_path, format="PNG", pnginfo=pnginfo)

    manifest_path = out_path.parent / "ai-labels.json"
    entries: list[dict[str, Any]] = []
    if manifest_path.exists():
        try:
            old = json.loads(manifest_path.read_text(encoding="utf-8"))
            entries = old if isinstance(old, list) else old.get("items", [])
        except Exception:
            entries = []
    entries = [e for e in entries if e.get("file") != out_path.name]
    entries.append({
        "file": out_path.name,
        "explicit": True,
        "implicit": True,
        "label": label,
        "model": model_name,
        "source": source_desc,
        "aigc": aigc_payload,
    })
    manifest_path.write_text(json.dumps({"items": entries}, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"implicit_written": aigc_payload}


def generate_event_poster(
    plan: dict[str, Any],
    out_path: Path,
    event_code: str = "EVT-001",
    event_id: int | str | None = None,
    base_url: str | None = None,
) -> dict[str, Any]:
    """Generate a 1080x1620 editorial poster using real AI-generated artwork (or real Wikimedia photo fallback),
    embed a real scannable registration QR code, and apply explicit + implicit AI marks."""
    w, h = 1080, 1620
    hero_h = 980
    white = (255, 255, 255)
    brand = (31, 95, 91)       # T04 Ink & Mineral Teal
    accent = (217, 91, 56)     # Vermilion accent
    ink = (22, 32, 31)
    muted = (96, 110, 108)
    line_col = (232, 236, 235)

    # 1. Obtain real AI visual backdrop via IMAGE_API_BASE + IMAGE_API_KEY (or fallback to real Wikimedia photo)
    used_ai_visual = False
    visual_credit = ""
    backdrop_img: Image.Image | None = None
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp_bg_f:
        tmp_bg_path = Path(tmp_bg_f.name)
    try:
        prompt = str(
            plan.get("poster_prompt")
            or f"Editorial architectural photography of {plan.get('theme', 'Wuhan Jiang-an cultural salon')} in historic red-brick courtyard, warm golden afternoon sunlight, high craft aesthetic, no text"
        )
        if generate_ai_poster_backdrop(prompt, tmp_bg_path) and tmp_bg_path.stat().st_size > 2000:
            backdrop_img = Image.open(tmp_bg_path).convert("RGB")
            used_ai_visual = True
            visual_credit = "主视觉：AI 实时生成（Seedream Flash）"
    except Exception:
        backdrop_img = None
    finally:
        tmp_bg_path.unlink(missing_ok=True)

    if backdrop_img is None:
        idx = abs(hash(event_code + str(plan.get("theme", "")))) % len(FALLBACK_PHOTOS)
        fname, credit = FALLBACK_PHOTOS[idx]
        photo_p = PHOTOS_DIR / fname
        if photo_p.exists():
            backdrop_img = Image.open(photo_p).convert("RGB")
            visual_credit = f"实拍摄影：{credit}"
        else:
            backdrop_img = Image.new("RGB", (w, hero_h), (42, 66, 64))
            visual_credit = "自有编辑版式背景"

    # 2. Compose 1080x1620 editorial poster (full-bleed top hero visual + pure white lower editorial card)
    canvas = Image.new("RGB", (w, h), white)
    hero_fitted = ImageOps.fit(backdrop_img, (w, hero_h), method=Image.Resampling.LANCZOS)
    canvas.paste(hero_fitted, (0, 0))

    # Smooth bottom gradient scrim on hero image for crisp white typography
    scrim = Image.new("RGBA", (w, hero_h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scrim)
    for y in range(hero_h):
        if y < 140:
            # light top scrim for host eyebrow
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

    # Top eyebrow bar
    f_eyebrow = load_cjk_pil_font(26)
    eyebrow = f"{plan.get('host', '江岸区墨以文化')}  ·  在地文化活动"
    draw.text((64, 48), eyebrow, font=f_eyebrow, fill=(255, 255, 255))

    # Editorial title & subtitle over lower hero scrim
    f_title = load_cjk_pil_font(60)
    f_sub = load_cjk_pil_font(28)
    title_lines = _wrap_cjk(str(plan.get("theme", "江岸文化沙龙")), f_title, draw, w - 128)[:2]
    subtitle = str(plan.get("poster_subtitle") or "在地文化体验 · 预约席位开放")

    title_block_h = len(title_lines) * 76 + 56
    ty = hero_h - title_block_h - 44
    for ln in title_lines:
        draw.text((64, ty), ln, font=f_title, fill=(255, 255, 255))
        ty += 76
    draw.text((64, ty + 6), subtitle, font=f_sub, fill=(235, 245, 243))

    # Lower pure-white editorial info card
    info_y = hero_h + 44
    f_k = load_cjk_pil_font(24)
    f_v = load_cjk_pil_font(26)
    f_sec = load_cjk_pil_font(24)

    # First schedule highlight pulled dynamically from THIS event's actual schedule
    sched = plan.get("schedule") or []
    hl_parts = [str(s.get("phase") or s.get("item") or "").strip() for s in sched[:3] if (s.get("phase") or s.get("item"))]
    hl_text = " → ".join(hl_parts) if hl_parts else "主题导览与互动体验"

    meta_rows = [
        ("时间", f"{plan.get('event_date', '')}  {plan.get('start_time', '')}–{plan.get('end_time', '')}"),
        ("地点", str(plan.get("venue", ""))),
        ("规模", f"限 {plan.get('capacity', 30)} 人（免费预约 · 报满即止）"),
        ("流程", hl_text),
    ]
    for k_lbl, val in meta_rows:
        draw.text((64, info_y), k_lbl, font=f_k, fill=brand)
        wrapped = _wrap_cjk(val, f_v, draw, w - 210)[:2]
        for wi, wl in enumerate(wrapped):
            draw.text((146, info_y - 2 + wi * 38), wl, font=f_v, fill=ink)
        info_y += max(50, len(wrapped) * 38 + 14)

    # Bottom Registration & Privacy Bar (with REAL scannable registration QR code)
    host_origin = (base_url or os.environ.get("PUBLIC_EVENT_BASE_URL") or "http://127.0.0.1:3053").strip().rstrip("/")
    ev_target = event_id if event_id is not None else event_code
    reg_url = f"{host_origin}/?event={ev_target}&view=register"

    foot_y = h - 252
    draw.line([(64, foot_y), (w - 64, foot_y)], fill=line_col, width=2)
    _draw_real_qr_box(canvas, 64, foot_y + 22, 164, reg_url=reg_url, ink=ink)

    f_cta = load_cjk_pil_font(28)
    f_small = load_cjk_pil_font(21)
    draw.text((248, foot_y + 28), "扫码直达预约席位", font=f_cta, fill=brand)
    draw.text((248, foot_y + 72), f"活动编号：{event_code}  ·  {visual_credit}", font=f_small, fill=ink)
    draw.text((248, foot_y + 108), "隐私红线：报名信息仅用于本次活动签到与行前提醒", font=f_small, fill=muted)
    draw.text((248, foot_y + 142), "活动结束后一键脱敏归档，不作跨活动营销", font=f_small, fill=muted)
    # Subtle accent bar at top of lower section
    draw.rectangle([64, hero_h, 148, hero_h + 5], fill=accent)

    # 3. Apply explicit + GB 45438-2025 implicit AI marks
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        raw_tmp = Path(tmp.name)
    canvas.save(raw_tmp, format="PNG")

    label_txt = "AI生成主视觉与海报 · 墨以文化" if used_ai_visual else "AI辅助生成海报 · 墨以文化"
    model_used = "Seedream-5-Flash+SAIG-Poster/2.0" if used_ai_visual else "SAIG-Item53-PosterGen/2.0"
    src_desc = "Seedream AI 实时生成主题视觉 + 墨以文化编辑排版" if used_ai_visual else f"Wikimedia Commons 实拍（{visual_credit}）+ AI 辅助排版"

    try:
        if ITEM51_CLI.exists():
            proc = subprocess.run(
                [
                    str(ITEM51_CLI),
                    "mark",
                    str(raw_tmp),
                    str(out_path),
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
                    f"{event_code}_{str(plan.get('theme', ''))[:20]}",
                    "--source",
                    src_desc,
                    "--register",
                    "--manifest",
                    str(out_path.parent / "ai-labels.json"),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            mark_info = json.loads(proc.stdout)
        else:
            mark_info = _apply_builtin_dual_mark(
                raw_tmp,
                out_path,
                label=label_txt,
                producer="江岸区墨以文化·SAIG活动策划助手",
                model_name=model_used,
                work_title=f"{event_code}_{str(plan.get('theme', ''))[:20]}",
                source_desc=src_desc,
            )
    finally:
        raw_tmp.unlink(missing_ok=True)

    return {
        "poster_path": str(out_path),
        "width": w,
        "height": h,
        "qr_url": reg_url,
        "ai_visual": used_ai_visual,
        "visual_credit": visual_credit,
        "aigc": mark_info.get("implicit_written", {}),
    }
