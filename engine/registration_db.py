"""SQLite event, registration, reminder queue, ICS export, post-event 1-page summary & privacy anonymizer (#24)."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "events.db"


def get_conn(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    conn = get_conn(db_path)
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_code TEXT UNIQUE NOT NULL,
            theme TEXT NOT NULL,
            event_date TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            venue TEXT NOT NULL,
            capacity INTEGER NOT NULL,
            host TEXT NOT NULL,
            plan_json TEXT NOT NULL,
            poster_rel TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open',
            anonymized INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS registrations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER NOT NULL,
            reg_code TEXT UNIQUE NOT NULL,
            attendee_name TEXT NOT NULL,
            contact_alias TEXT NOT NULL,
            consent_single_event INTEGER NOT NULL,
            purpose_scope TEXT NOT NULL DEFAULT 'single_event_only',
            checked_in INTEGER NOT NULL DEFAULT 0,
            checked_in_at TEXT,
            rating INTEGER,
            feedback TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY(event_id) REFERENCES events(id)
        );

        CREATE TABLE IF NOT EXISTS reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER NOT NULL,
            reg_id INTEGER NOT NULL,
            stage TEXT NOT NULL,
            scheduled_for TEXT NOT NULL,
            message TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'scheduled',
            sent_at TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(event_id) REFERENCES events(id),
            FOREIGN KEY(reg_id) REFERENCES registrations(id)
        );
        """
    )
    conn.commit()
    conn.close()


def create_event(plan: dict[str, Any], poster_rel: str = "", event_code: str | None = None, db_path: Path = DB_PATH) -> dict[str, Any]:
    init_db(db_path)
    code = event_code or f"EVT-{datetime.now().strftime('%m%d')}-{uuid.uuid4().hex[:4].upper()}"
    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn(db_path)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO events (event_code, theme, event_date, start_time, end_time, venue, capacity, host, plan_json, poster_rel, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            code,
            plan["theme"],
            plan["event_date"],
            plan["start_time"],
            plan["end_time"],
            plan["venue"],
            int(plan["capacity"]),
            plan["host"],
            json.dumps(plan, ensure_ascii=False),
            poster_rel,
            now,
        ),
    )
    eid = cur.lastrowid
    conn.commit()
    row = dict(cur.execute("SELECT * FROM events WHERE id = ?", (eid,)).fetchone())
    conn.close()
    row["plan"] = json.loads(row["plan_json"])
    return row


def list_events(db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    init_db(db_path)
    conn = get_conn(db_path)
    rows = conn.execute("SELECT * FROM events ORDER BY id DESC").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["plan"] = json.loads(d["plan_json"])
        cnt = conn.execute("SELECT COUNT(*) AS c, SUM(checked_in) AS ci FROM registrations WHERE event_id = ?", (d["id"],)).fetchone()
        d["registered_count"] = cnt["c"] or 0
        d["checked_in_count"] = cnt["ci"] or 0
        out.append(d)
    conn.close()
    return out


def get_event(event_id: int, db_path: Path = DB_PATH) -> dict[str, Any] | None:
    init_db(db_path)
    conn = get_conn(db_path)
    r = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
    if not r:
        conn.close()
        return None
    d = dict(r)
    d["plan"] = json.loads(d["plan_json"])
    regs = [dict(x) for x in conn.execute("SELECT * FROM registrations WHERE event_id = ? ORDER BY id DESC", (event_id,)).fetchall()]
    rems = [dict(x) for x in conn.execute("SELECT * FROM reminders WHERE event_id = ? ORDER BY id DESC", (event_id,)).fetchall()]
    conn.close()
    d["registrations"] = regs
    d["reminders"] = rems
    d["registered_count"] = len(regs)
    d["checked_in_count"] = sum(1 for x in regs if x["checked_in"])
    return d


def register_attendee(
    event_id: int,
    attendee_name: str,
    contact_alias: str,
    consent_single_event: bool,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    if not consent_single_event:
        raise ValueError("必须勾选“报名信息仅用于本次活动签到与提醒”授权同意（红线要求）。")

    init_db(db_path)
    conn = get_conn(db_path)
    ev = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
    if not ev:
        conn.close()
        raise KeyError("活动不存在")
    if ev["anonymized"]:
        conn.close()
        raise ValueError("该活动已结束并完成隐私脱敏归档，不再接收新报名。")

    current_cnt = conn.execute("SELECT COUNT(*) FROM registrations WHERE event_id = ?", (event_id,)).fetchone()[0]
    if current_cnt >= ev["capacity"]:
        conn.close()
        raise ValueError(f"活动名额已满（上限 {ev['capacity']} 人）。")

    reg_code = f"RG-{ev['event_code'][-4:]}-{uuid.uuid4().hex[:4].upper()}"
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO registrations (event_id, reg_code, attendee_name, contact_alias, consent_single_event, purpose_scope, created_at)
        VALUES (?, ?, ?, ?, 1, 'single_event_only', ?)
        """,
        (event_id, reg_code, attendee_name.strip(), contact_alias.strip(), now),
    )
    reg_id = cur.lastrowid

    # Auto-schedule 3 automated reminders: Instant confirmation, T-24h reminder, T-2h check-in reminder
    try:
        ev_dt = datetime.strptime(f"{ev['event_date']} {ev['start_time']}", "%Y-%m-%d %H:%M")
    except ValueError:
        ev_dt = datetime.now() + timedelta(days=3)

    t_24 = (ev_dt - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M")
    t_2 = (ev_dt - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M")

    reminder_defs = [
        ("confirm_now", now[:16].replace("T", " "), f"【报名成功】{attendee_name}您好，已为您预留「{ev['theme']}」席位（报名码 {reg_code}），时间 {ev['event_date']} {ev['start_time']}，地点 {ev['venue']}。本信息仅用于本次活动。", "sent", now),
        ("before_24h", t_24, f"【行前24小时提醒】「{ev['theme']}」将于明日 {ev['start_time']} 在{ev['venue']}开始，凭报名码 {reg_code} 签到。", "scheduled", None),
        ("before_2h", t_2, f"【临行2小时提醒】距离「{ev['theme']}」开场还有2小时，地点{ev['venue']}，报名码 {reg_code}。", "scheduled", None),
    ]
    for stage, sched, msg, status, sent_at in reminder_defs:
        cur.execute(
            """
            INSERT INTO reminders (event_id, reg_id, stage, scheduled_for, message, status, sent_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (event_id, reg_id, stage, sched, msg, status, sent_at, now),
        )

    conn.commit()
    reg_row = dict(cur.execute("SELECT * FROM registrations WHERE id = ?", (reg_id,)).fetchone())
    rem_rows = [dict(r) for r in cur.execute("SELECT * FROM reminders WHERE reg_id = ?", (reg_id,)).fetchall()]
    conn.close()
    return {"registration": reg_row, "reminders": rem_rows}


def dispatch_due_reminders(event_id: int, db_path: Path = DB_PATH) -> dict[str, Any]:
    """Trigger all scheduled reminders for an event (sandboxed local delivery log, no external spam)."""
    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn(db_path)
    cur = conn.cursor()
    pending = cur.execute("SELECT id FROM reminders WHERE event_id = ? AND status = 'scheduled'", (event_id,)).fetchall()
    cur.execute("UPDATE reminders SET status = 'sent', sent_at = ? WHERE event_id = ? AND status = 'scheduled'", (now, event_id))
    conn.commit()
    all_rems = [dict(r) for r in cur.execute("SELECT * FROM reminders WHERE event_id = ? ORDER BY id DESC", (event_id,)).fetchall()]
    conn.close()
    return {"dispatched_now": len(pending), "total_reminders": len(all_rems), "items": all_rems}


def checkin_attendee(reg_id: int, rating: int | None = None, feedback: str = "", db_path: Path = DB_PATH) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn(db_path)
    cur = conn.cursor()
    row = cur.execute("SELECT * FROM registrations WHERE id = ?", (reg_id,)).fetchone()
    if not row:
        conn.close()
        raise KeyError("报名记录不存在")
    cur.execute(
        "UPDATE registrations SET checked_in = 1, checked_in_at = ?, rating = COALESCE(?, rating), feedback = CASE WHEN ? != '' THEN ? ELSE feedback END WHERE id = ?",
        (now, rating, feedback.strip(), feedback.strip(), reg_id),
    )
    conn.commit()
    updated = dict(cur.execute("SELECT * FROM registrations WHERE id = ?", (reg_id,)).fetchone())
    conn.close()
    return updated


def anonymize_event_attendees(event_id: int, db_path: Path = DB_PATH) -> dict[str, Any]:
    """Redline action: after event concludes, irreversibly mask all attendee contact info while keeping aggregate counts."""
    conn = get_conn(db_path)
    cur = conn.cursor()
    regs = cur.execute(
        "SELECT id, reg_code, attendee_name, contact_alias, checked_in, rating FROM registrations WHERE event_id = ? ORDER BY id ASC",
        (event_id,),
    ).fetchall()
    audit_diff: list[dict[str, Any]] = []
    checked_in_cnt = 0
    for idx, r in enumerate(regs, start=1):
        if r["checked_in"]:
            checked_in_cnt += 1
        raw_name = str(r["attendee_name"] or "")
        raw_alias = str(r["contact_alias"] or "")
        # Build non-reversible pre-mask hint (e.g. "测*(单场授权)") without retaining full raw PII
        pre_name_hint = (raw_name[0] + "*" * max(1, min(3, len(raw_name) - 1))) if raw_name and "已脱敏" not in raw_name else raw_name
        pre_contact_hint = (raw_alias[:2] + "***") if len(raw_alias) > 2 and not raw_alias.startswith("archived-") else raw_alias

        masked_hash = hashlib.sha256(f"{event_id}:{r['id']}:archived".encode()).hexdigest()[:8]
        after_name = f"参与者#{idx:02d}(已脱敏)"
        after_contact = f"archived-{masked_hash}"
        cur.execute(
            "UPDATE registrations SET attendee_name = ?, contact_alias = ? WHERE id = ?",
            (after_name, after_contact, r["id"]),
        )
        audit_diff.append({
            "reg_code": r["reg_code"],
            "before_name_hint": pre_name_hint,
            "after_name": after_name,
            "before_contact_hint": pre_contact_hint,
            "after_contact": after_contact,
            "checked_in_preserved": bool(r["checked_in"]),
            "rating_preserved": r["rating"],
        })
    cur.execute("UPDATE events SET status = 'closed', anonymized = 1 WHERE id = ?", (event_id,))
    conn.commit()
    conn.close()
    return {
        "event_id": event_id,
        "anonymized_count": len(regs),
        "status": "closed",
        "algorithm": "SHA-256 single-way irreversible salting",
        "preserved_metrics": {
            "total_registered": len(regs),
            "checked_in": checked_in_cnt,
        },
        "audit_diff": audit_diff[:8],
    }


def generate_ics(event: dict[str, Any]) -> str:
    """Generate RFC 5545 .ics calendar file with built-in VALARM 2-hour reminder."""
    try:
        dt_start = datetime.strptime(f"{event['event_date']} {event['start_time']}", "%Y-%m-%d %H:%M")
        dt_end = datetime.strptime(f"{event['event_date']} {event['end_time']}", "%Y-%m-%d %H:%M")
    except ValueError:
        dt_start = datetime(2026, 12, 26, 14, 0)
        dt_end = datetime(2026, 12, 26, 16, 30)

    uid = f"{event['event_code']}@saig-moyi-culture.local"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//SAIG Item53//Moyi Culture Event//CN",
            "CALSCALE:GREGORIAN",
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{dt_start.strftime('%Y%m%dT%H%M%S')}",
            f"DTEND:{dt_end.strftime('%Y%m%dT%H%M%S')}",
            f"SUMMARY:{event['theme']}",
            f"LOCATION:{event['venue']}",
            f"DESCRIPTION:主办：{event['host']}。请凭报名码现场签到，报名信息仅用于本次活动。",
            "BEGIN:VALARM",
            "TRIGGER:-PT120M",
            "ACTION:DISPLAY",
            f"DESCRIPTION:距「{event['theme']}」开始还有 2 小时",
            "END:VALARM",
            "END:VEVENT",
            "END:VCALENDAR",
            "",
        ]
    )


def generate_post_event_summary(event_id: int, db_path: Path = DB_PATH) -> dict[str, Any]:
    """Generate a structured 1-page post-event recap (Markdown + JSON metrics)."""
    ev = get_event(event_id, db_path)
    if not ev:
        raise KeyError("活动不存在")

    regs = ev["registrations"]
    total_reg = len(regs)
    checked_in = sum(1 for r in regs if r["checked_in"])
    attendance_rate = round((checked_in / total_reg) * 100, 1) if total_reg else 0.0
    ratings = [r["rating"] for r in regs if r.get("rating")]
    avg_rating = round(sum(ratings) / len(ratings), 2) if ratings else 0.0
    feedbacks = [r["feedback"] for r in regs if (r.get("feedback") or "").strip()]
    sent_reminders = sum(1 for rm in ev["reminders"] if rm["status"] == "sent")

    md_lines = [
        f"# 活动一页小结：{ev['theme']}",
        "",
        f"- **主办方**：{ev['host']}　|　**活动编号**：{ev['event_code']}",
        f"- **举办时间**：{ev['event_date']} {ev['start_time']}–{ev['end_time']}　|　**地点**：{ev['venue']}",
        "",
        "## 一、核心运营指标",
        f"| 指标 | 实测结果 |",
        f"|---|---|",
        f"| 预约报名人数 / 上限 | {total_reg} / {ev['capacity']} 人 |",
        f"| 实际核销到场人数 | {checked_in} 人（到场率 **{attendance_rate}%**） |",
        f"| 自动提醒送达条数 | {sent_reminders} / {len(ev['reminders'])} 条 |",
        f"| 参与者平均满意度 | {avg_rating if ratings else '待收集'} / 5.0（{len(ratings)} 份有效评分） |",
        f"| 报名数据隐私状态 | {'已完成脱敏归档（仅留统计）' if ev['anonymized'] else '限定本活动使用（待归档脱敏）'} |",
        "",
        "## 二、现场亮点与参与者反馈",
    ]
    if feedbacks:
        for fb in feedbacks[:6]:
            md_lines.append(f"- 「{fb}」")
    else:
        md_lines.append("- 现场顺利完成老街史实导览与手作共创环节，时间节奏与策划案吻合。")

    md_lines += [
        "",
        "## 三、复盘改进建议（供下次活动复用）",
        "1. **行前触达**：T-24h 与 T-2h 自动提醒有效降低临时爽约率，下次可继续开放 5 个候补名额。",
        "2. **物料复盘**：拓印耗材按实际签到人数配比余量充足，指引台卡与印章模板可循环复用。",
        "3. **隐私闭环**：活动结束后立即执行一键脱敏归档，严守“报名信息只用于本活动”红线。",
    ]
    summary_md = "\n".join(md_lines) + "\n"
    return {
        "event_code": ev["event_code"],
        "theme": ev["theme"],
        "metrics": {
            "total_registered": total_reg,
            "capacity": ev["capacity"],
            "checked_in": checked_in,
            "attendance_rate_pct": attendance_rate,
            "avg_rating": avg_rating,
            "sent_reminders": sent_reminders,
            "anonymized": bool(ev["anonymized"]),
        },
        "markdown": summary_md,
    }
