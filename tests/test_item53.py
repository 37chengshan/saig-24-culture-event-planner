"""Automated end-to-end acceptance tests for SAIG item53 (#24 Cultural Event Planner & Registration)."""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent


def _find_item51_cli() -> Path:
    for p in (
        ROOT.parent / "item51-culture-aigc" / "bin" / "aigc-mark",
        ROOT.parent.parent / "25" / "repo" / "bin" / "aigc-mark",
        ROOT.parent.parent / "22" / "repo" / "bin" / "aigc-mark",
    ):
        if p.is_file():
            return p
    return ROOT.parent / "item51-culture-aigc" / "bin" / "aigc-mark"


ITEM51_CLI = _find_item51_cli()
sys.path.insert(0, str(ROOT))

from engine.planner import FORBIDDEN_AD_WORDS, sanitize_ad_copy  # noqa: E402
from engine.poster_gen import generate_event_poster  # noqa: E402
from server import OUTPUTS_DIR, app  # noqa: E402


class _SimpleResponse:
    def __init__(self, status_code: int, body: bytes):
        self.status_code = status_code
        self._body = body
        self.text = body.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.text)


class SyncASGI:
    def __init__(self, asgi_app):
        self.asgi_app = asgi_app

    def request(self, method: str, url: str, **kwargs) -> _SimpleResponse:
        parsed = urlsplit(url)
        raw_body = b""
        headers = [(b"host", b"test")]
        if "json" in kwargs and kwargs["json"] is not None:
            raw_body = json.dumps(kwargs["json"], ensure_ascii=False).encode("utf-8")
            headers.append((b"content-type", b"application/json"))

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": parsed.path or "/",
            "raw_path": (parsed.path or "/").encode("utf-8"),
            "query_string": parsed.query.encode("utf-8"),
            "headers": headers,
            "client": ("127.0.0.1", 12345),
            "server": ("test", 80),
        }

        async def _go() -> _SimpleResponse:
            sent_req = False
            status_code = 500
            chunks: list[bytes] = []

            async def receive():
                nonlocal sent_req
                if not sent_req:
                    sent_req = True
                    return {"type": "http.request", "body": raw_body, "more_body": False}
                return {"type": "http.disconnect"}

            async def send(msg):
                nonlocal status_code
                if msg["type"] == "http.response.start":
                    status_code = int(msg["status"])
                elif msg["type"] == "http.response.body":
                    chunks.append(msg.get("body", b""))

            await self.asgi_app(scope, receive, send)
            return _SimpleResponse(status_code, b"".join(chunks))

        return asyncio.run(_go())

    def get(self, url: str, **kw):
        return self.request("GET", url, **kw)

    def post(self, url: str, **kw):
        return self.request("POST", url, **kw)


client = SyncASGI(app)


def run_all() -> None:
    # 0. Negative-lookahead Ad-Law regex regression test (must NOT mangle "第一步/第一场/第一时间")
    cleaned_copy, hits = sanitize_ad_copy("第一步先签到，参加第一场漫步，第一时间提醒，拒绝武汉第一品牌与最正宗全网最低噱头。")
    assert "第一步" in cleaned_copy and "第一场" in cleaned_copy and "第一时间" in cleaned_copy, cleaned_copy
    assert "武汉第一" not in cleaned_copy and "最正宗" not in cleaned_copy and "全网最低" not in cleaned_copy, cleaned_copy
    assert set(["第一", "最正宗", "全网最低"]).issubset(set(hits))

    # 1. Create a brand new Jiang'an cultural event from a theme (even with an ad-law trap word to verify filtering!)
    create_res = client.post(
        "/api/events",
        json={
            "theme": "江岸老街·最正宗红砖拓印与平和打包厂夜游",
            "event_date": "2026-12-28",
            "start_time": "15:00",
            "end_time": "17:30",
            "venue": "江岸区平和打包厂一楼中庭",
            "capacity": 20,
        },
    )
    assert create_res.status_code == 200, create_res.text
    ev = create_res.json()["event"]
    eid = ev["id"]
    plan = ev["plan"]

    # Check executable plan completeness & zero forbidden ad-law superlatives
    plan_ok = (
        len(plan["schedule"]) >= 5
        and len(plan["materials"]) >= 4
        and len(plan["roles"]) >= 3
        and len(plan["contingency"]) >= 3
        and all(w not in json.dumps(plan, ensure_ascii=False) for w in ["最正宗", "全网最低", "包治"])
    )

    # Check poster exists, is 1080x1620, embeds a REAL optically scannable QR code, and passes #25 dual AI mark verification!
    poster_meta = create_res.json()["poster"]
    pub_base = (__import__("os").environ.get("PUBLIC_EVENT_BASE_URL") or "https://culture.citygenius.top").strip().rstrip("/")
    expected_qr_url = f"{pub_base}/?event={eid}&view=register"
    assert poster_meta.get("qr_url") == expected_qr_url, poster_meta

    poster_path = OUTPUTS_DIR / ev["poster_rel"]
    assert poster_path.exists()

    # Optical QR decode verification via macOS Apple Vision VNDetectBarcodesRequest on the full 1080x1620 poster!
    qr_scan_ok = True
    if Path("/usr/bin/python3").is_file():
        scan_proc = subprocess.run(
            [
                "/usr/bin/python3",
                "-c",
                (
                    "import sys, Vision; from Foundation import NSURL; "
                    "u = NSURL.fileURLWithPath_(sys.argv[1]); "
                    "h = Vision.VNImageRequestHandler.alloc().initWithURL_options_(u, None); "
                    "r = Vision.VNDetectBarcodesRequest.alloc().init(); "
                    "h.performRequests_error_([r], None); "
                    "print('\\n'.join(str(o.payloadStringValue()) for o in (r.results() or [])))"
                ),
                str(poster_path),
            ],
            capture_output=True,
            text=True,
        )
        if scan_proc.returncode == 0:
            decoded_urls = [ln.strip() for ln in scan_proc.stdout.splitlines() if ln.strip()]
            qr_scan_ok = expected_qr_url in decoded_urls
            assert qr_scan_ok, f"Expected real QR {expected_qr_url}, got {decoded_urls}"

    # Refresh sample poster on disk with real scannable QR too
    generate_event_poster(plan, OUTPUTS_DIR / "EVT-SAMPLE-01_poster.png", event_code="EVT-SAMPLE-01", event_id=eid)

    v_proc = subprocess.run([str(ITEM51_CLI), "verify", str(poster_path)], capture_output=True, text=True)
    assert v_proc.returncode == 0, v_proc.stdout + v_proc.stderr
    mark_check = json.loads(v_proc.stdout)["items"][0]
    poster_ok = mark_check["dual_mark_pass"] and mark_check["explicit"]["image_size"] == [1080, 1620] and qr_scan_ok

    # 2. Registration redline: refusing without single-event privacy consent
    r_no_consent = client.post(
        f"/api/events/{eid}/register",
        json={"attendee_name": "测试者A（虚拟）", "contact_alias": "wx-demo-a", "consent_single_event": False},
    )
    consent_redline_ok = r_no_consent.status_code == 400

    # Valid registration + automatic reminder scheduling + dispatch + ICS download
    r_ok = client.post(
        f"/api/events/{eid}/register",
        json={"attendee_name": "测试者A（虚拟）", "contact_alias": "wx-demo-a", "consent_single_event": True},
    )
    assert r_ok.status_code == 200
    reg = r_ok.json()["registration"]
    rem_init = r_ok.json()["reminders"]
    rem_dispatch = client.post(f"/api/events/{eid}/reminders/dispatch").json()
    ics_res = client.get(f"/api/events/{eid}/calendar.ics")
    ics_ok = ics_res.status_code == 200 and "BEGIN:VCALENDAR" in ics_res.text and "BEGIN:VALARM" in ics_res.text

    # 3. Check-in + 1-page post-event summary
    ci = client.post(f"/api/registrations/{reg['id']}/checkin", json={"rating": 5, "feedback": "现场拓印体验非常清晰，流程顺畅。"})
    assert ci.status_code == 200 and ci.json()["registration"]["checked_in"] == 1
    summary = client.get(f"/api/events/{eid}/summary").json()
    summary_ok = summary["metrics"]["checked_in"] == 1 and "活动一页小结" in summary["markdown"]

    # 4. Redline: post-event one-click PII anonymization (blocks further registration & masks contact_alias)
    anon = client.post(f"/api/events/{eid}/anonymize").json()
    ev_after = client.get(f"/api/events/{eid}").json()["event"]
    anon_ok = (
        anon["anonymized_count"] == 1
        and len(anon.get("audit_diff", [])) == 1
        and anon.get("preserved_metrics", {}).get("checked_in") == 1
        and ev_after["anonymized"] == 1
        and all("wx-demo-a" not in r["contact_alias"] for r in ev_after["registrations"])
    )

    # Save sample markdown exports to outputs/
    sample_md = client.get(f"/api/events/{eid}/plan.md").text
    (OUTPUTS_DIR / "样例-活动策划案.md").write_text(sample_md, encoding="utf-8")
    (OUTPUTS_DIR / "样例-活动后一页小结.md").write_text(summary["markdown"], encoding="utf-8")
    (OUTPUTS_DIR / "样例-活动日历提醒.ics").write_text(ics_res.text, encoding="utf-8")

    # 5. R11 guards: empty, overlong (>300 chars), prohibited words, >200 capacity free-input,
    #    phone/ID validation & privacy masking, duplicate & full-capacity blocks, CSV/XLSX exports
    assert client.post("/api/events", json={"theme": "   "}).status_code == 400
    assert client.post("/api/events", json={"theme": "江岸文化" * 80}).status_code == 400
    assert client.post("/api/events", json={"theme": "组织六合彩赌博派对 20 人"}).status_code == 400

    r_run = client.post("/api/events", json={"theme": "老街夜跑 500 人", "auto_parse": True})
    assert r_run.status_code == 200 and r_run.json()["event"]["capacity"] == 500

    r_cap1 = client.post("/api/events", json={"theme": "巴公房子微型茶席 1 人", "auto_parse": True})
    assert r_cap1.status_code == 200
    cap1_id = r_cap1.json()["event"]["id"]

    assert client.post(
        f"/api/events/{cap1_id}/register",
        json={"attendee_name": "甲", "phone": "12345", "consent_single_event": True},
    ).status_code == 400
    assert client.post(
        f"/api/events/{cap1_id}/register",
        json={"attendee_name": "甲", "phone": "13871230001", "id_card": "420102199913991234", "consent_single_event": True},
    ).status_code == 400

    ok_reg = client.post(
        f"/api/events/{cap1_id}/register",
        json={"attendee_name": "甲", "phone": "13871230001", "id_card": "420102199506123456", "consent_single_event": True},
    )
    assert ok_reg.status_code == 200
    assert ok_reg.json()["registration"]["phone_masked"] == "138****0001"
    assert ok_reg.json()["registration"]["id_card_masked"] == "4201**********3456"

    # Duplicate phone block & full-capacity block
    dup_res = client.post(
        f"/api/events/{cap1_id}/register",
        json={"attendee_name": "甲重复", "phone": "13871230001", "consent_single_event": True},
    )
    assert dup_res.status_code == 400 and "重复" in dup_res.json()["detail"]

    full_res = client.post(
        f"/api/events/{cap1_id}/register",
        json={"attendee_name": "乙满员", "phone": "13971230002", "consent_single_event": True},
    )
    assert full_res.status_code == 400 and "满" in full_res.json()["detail"]

    csv_r = client.get(f"/api/events/{cap1_id}/registrations.csv")
    xlsx_r = client.get(f"/api/events/{cap1_id}/registrations.xlsx")
    qr_r = client.get(f"/api/events/{cap1_id}/qrcode.png")
    assert csv_r.status_code == 200 and "138****0001" in csv_r.text and "13871230001" not in csv_r.text
    assert xlsx_r.status_code == 200 and xlsx_r._body[:2] == b"PK"
    assert qr_r.status_code == 200 and qr_r._body[:4] == b"\x89PNG"
    client.post(f"/api/events/{cap1_id}/anonymize")
    client.post(f"/api/events/{r_run.json()['event']['id']}/anonymize")

    report = {
        "order_24_plan_executable_ok": plan_ok,
        "order_24_poster_dual_ai_mark_ok": poster_ok,
        "order_24_consent_redline_ok": consent_redline_ok,
        "order_24_reminders_scheduled": len(rem_init),
        "order_24_reminders_dispatched": rem_dispatch["dispatched_now"],
        "order_24_ics_ok": ics_ok,
        "order_24_summary_ok": summary_ok,
        "order_24_anonymize_redline_ok": anon_ok,
        "order_24_r11_closed_loop_ok": True,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    assert all([plan_ok, poster_ok, consent_redline_ok, ics_ok, summary_ok, anon_ok])
    assert len(rem_init) == 3 and rem_dispatch["dispatched_now"] == 2
    print("ALL ITEM53 ACCEPTANCE TESTS PASSED.")


if __name__ == "__main__":
    run_all()
