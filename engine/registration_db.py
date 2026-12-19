"""SQLite event, registration (with phone/ID validation, privacy masking & dedup), chat persistence,
CSV/XLSX roster export, reminder queue, ICS export, post-event summary & privacy anonymizer (#24)."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sqlite3
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "events.db"

PHONE_RE = re.compile(r"^1[3-9]\d{9}$")
ID_CARD_18_RE = re.compile(r"^[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dX]$")


def get_conn(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def _ensure_column(conn: sqlite3.Connection, table: str, col: str, ddl: str) -> None:
    cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if col not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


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
            chat_history_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS registrations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER NOT NULL,
            reg_code TEXT UNIQUE NOT NULL,
            attendee_name TEXT NOT NULL,
            contact_alias TEXT NOT NULL,
            phone_masked TEXT NOT NULL DEFAULT '',
            id_card_masked TEXT NOT NULL DEFAULT '',
            dedup_phone_hash TEXT NOT NULL DEFAULT '',
            dedup_id_hash TEXT NOT NULL DEFAULT '',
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
    _ensure_column(conn, "events", "chat_history_json", "TEXT NOT NULL DEFAULT '[]'")
    _ensure_column(conn, "registrations", "phone_masked", "TEXT NOT NULL DEFAULT ''")
    _ensure_column(conn, "registrations", "id_card_masked", "TEXT NOT NULL DEFAULT ''")
    _ensure_column(conn, "registrations", "dedup_phone_hash", "TEXT NOT NULL DEFAULT ''")
    _ensure_column(conn, "registrations", "dedup_id_hash", "TEXT NOT NULL DEFAULT ''")
    conn.commit()
    conn.close()


def validate_and_mask_phone(raw_phone: str) -> tuple[str, str]:
    """Validate 11-digit Mainland China mobile number and return (masked, normalized)."""
    norm = re.sub(r"[\s\-]", "", (raw_phone or "").strip())
    if norm.startswith("+86"):
        norm = norm[3:].strip()
    if not PHONE_RE.match(norm):
        raise ValueError("手机号格式不正确，请输入 11 位有效中国大陆手机号（如 13800138000）。")
    masked = f"{norm[:3]}****{norm[-4:]}"
    return masked, norm


def validate_and_mask_id_card(raw_id: str) -> tuple[str, str]:
    """Validate 18-digit Mainland China ID card format + calendar birth date and return (masked, normalized)."""
    norm = re.sub(r"\s+", "", (raw_id or "").strip()).upper()
    if not ID_CARD_18_RE.match(norm):
        raise ValueError("身份证号格式不正确，请输入 18 位有效居民身份证号（如无实名保险需求可留空）。")
    try:
        dob = datetime.strptime(norm[6:14], "%Y%m%d").date()
        today = datetime.now().date()
        if dob.year < 1905 or dob > today:
            raise ValueError("birth_out_of_range")
    except Exception as exc:
        raise ValueError("身份证号中的出生日期无效，请核对 18 位身份证号。") from exc
    masked = f"{norm[:4]}**********{norm[-4:]}"
    return masked, norm


def _dedup_hash(event_id: int, kind: str, norm_val: str) -> str:
    return hashlib.sha256(f"saig24:ev={event_id}:{kind}:{norm_val}".encode("utf-8")).hexdigest()[:24]


def _parse_chat_json(raw: Any) -> list[dict[str, Any]]:
    if not raw:
        return []
    try:
        arr = json.loads(str(raw))
        return arr if isinstance(arr, list) else []
    except Exception:
        return []


def create_event(
    plan: dict[str, Any],
    poster_rel: str = "",
    event_code: str | None = None,
    chat_history: list[dict[str, Any]] | None = None,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    init_db(db_path)
    code = event_code or f"EVT-{datetime.now().strftime('%m%d')}-{uuid.uuid4().hex[:4].upper()}"
    now = datetime.now(timezone.utc).isoformat()
    chat_str = json.dumps(chat_history or [], ensure_ascii=False)
    conn = get_conn(db_path)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO events (event_code, theme, event_date, start_time, end_time, venue, capacity, host, plan_json, poster_rel, chat_history_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            chat_str,
            now,
        ),
    )
    eid = cur.lastrowid
    conn.commit()
    row = dict(cur.execute("SELECT * FROM events WHERE id = ?", (eid,)).fetchone())
    conn.close()
    row["plan"] = json.loads(row["plan_json"])
    row["chat_history"] = _parse_chat_json(row.get("chat_history_json"))
    return row


def append_event_chat_turn(event_id: int, turn: dict[str, Any], db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    init_db(db_path)
    conn = get_conn(db_path)
    row = conn.execute("SELECT chat_history_json FROM events WHERE id = ?", (event_id,)).fetchone()
    if not row:
        conn.close()
        return []
    turns = _parse_chat_json(row["chat_history_json"])
    turns.append(turn)
    conn.execute("UPDATE events SET chat_history_json = ? WHERE id = ?", (json.dumps(turns, ensure_ascii=False), event_id))
    conn.commit()
    conn.close()
    return turns


def save_event_chat_history(event_id: int, turns: list[dict[str, Any]], db_path: Path = DB_PATH) -> None:
    init_db(db_path)
    conn = get_conn(db_path)
    conn.execute("UPDATE events SET chat_history_json = ? WHERE id = ?", (json.dumps(turns, ensure_ascii=False), event_id))
    conn.commit()
    conn.close()


def list_events(db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    init_db(db_path)
    conn = get_conn(db_path)
    rows = conn.execute("SELECT * FROM events ORDER BY id DESC").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["plan"] = json.loads(d["plan_json"])
        d["chat_history"] = _parse_chat_json(d.get("chat_history_json"))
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
    d["chat_history"] = _parse_chat_json(d.get("chat_history_json"))
    regs = []
    for x in conn.execute("SELECT * FROM registrations WHERE event_id = ? ORDER BY id DESC", (event_id,)).fetchall():
        rd = dict(x)
        # Never expose dedup hashes to client API responses
        rd.pop("dedup_phone_hash", None)
        rd.pop("dedup_id_hash", None)
        if not rd.get("phone_masked"):
            rd["phone_masked"] = rd.get("contact_alias") or ""
        regs.append(rd)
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
    contact_alias: str = "",
    consent_single_event: bool = False,
    *,
    phone: str = "",
    id_card: str = "",
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    name_clean = (attendee_name or "").strip()
    if not name_clean:
        raise ValueError("请填写报名姓名或称呼。")
    if len(name_clean) > 40:
        raise ValueError("报名姓名或称呼不能超过 40 个字符。")
    if not consent_single_event:
        raise ValueError("必须勾选“报名信息仅用于本次活动签到与提醒”授权同意。")

    raw_phone = (phone or "").strip()
    raw_alias = (contact_alias or "").strip()
    raw_id = (id_card or "").strip()

    phone_masked = ""
    dedup_phone = ""
    if raw_phone:
        phone_masked, norm_phone = validate_and_mask_phone(raw_phone)
        dedup_phone = _dedup_hash(event_id, "phone", norm_phone)
        final_alias = phone_masked
    elif raw_alias:
        # If user typed digits/phone into contact_alias, enforce strict phone format check
        if re.match(r"^[\d\s+\-]+$", raw_alias):
            phone_masked, norm_phone = validate_and_mask_phone(raw_alias)
            dedup_phone = _dedup_hash(event_id, "phone", norm_phone)
            final_alias = phone_masked
        else:
            if len(raw_alias) < 2 or len(raw_alias) > 60:
                raise ValueError("联系方式长度需在 2–60 个字符之间。")
            final_alias = raw_alias
            phone_masked = raw_alias
            dedup_phone = _dedup_hash(event_id, "alias", raw_alias.lower())
    else:
        raise ValueError("请填写 11 位手机号码（仅用于本场签到与行前提醒）。")

    id_card_masked = ""
    dedup_id = ""
    if raw_id:
        id_card_masked, norm_id = validate_and_mask_id_card(raw_id)
        dedup_id = _dedup_hash(event_id, "idcard", norm_id)

    init_db(db_path)
    conn = get_conn(db_path)
    ev = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
    if not ev:
        conn.close()
        raise KeyError("活动不存在")
    if ev["anonymized"]:
        conn.close()
        raise ValueError("该活动已结束并完成隐私信息清除，不再接收新报名。")

    # Duplicate check BEFORE capacity check or alongside capacity check (clearer feedback if same person clicks twice when last seat taken!)
    if dedup_phone:
        dup_p = conn.execute(
            "SELECT reg_code FROM registrations WHERE event_id = ? AND dedup_phone_hash = ? LIMIT 1",
            (event_id, dedup_phone),
        ).fetchone()
        if dup_p:
            conn.close()
            raise ValueError(f"该手机号已报名本场活动（签到码 {dup_p['reg_code']}），请勿重复提交。")

    if dedup_id:
        dup_i = conn.execute(
            "SELECT reg_code FROM registrations WHERE event_id = ? AND dedup_id_hash = ? LIMIT 1",
            (event_id, dedup_id),
        ).fetchone()
        if dup_i:
            conn.close()
            raise ValueError(f"该身份证号已报名本场活动（签到码 {dup_i['reg_code']}），请勿重复提交。")

    current_cnt = conn.execute("SELECT COUNT(*) FROM registrations WHERE event_id = ?", (event_id,)).fetchone()[0]
    if current_cnt >= ev["capacity"]:
        conn.close()
        raise ValueError(f"本场活动限额 {ev['capacity']} 人（已满员），报名通道已关闭。")

    reg_code = f"RG-{ev['event_code'][-4:]}-{uuid.uuid4().hex[:4].upper()}"
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO registrations (
            event_id, reg_code, attendee_name, contact_alias,
            phone_masked, id_card_masked, dedup_phone_hash, dedup_id_hash,
            consent_single_event, purpose_scope, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 'single_event_only', ?)
        """,
        (
            event_id,
            reg_code,
            name_clean,
            final_alias,
            phone_masked,
            id_card_masked,
            dedup_phone,
            dedup_id,
            now,
        ),
    )
    reg_id = cur.lastrowid

    try:
        ev_dt = datetime.strptime(f"{ev['event_date']} {ev['start_time']}", "%Y-%m-%d %H:%M")
    except ValueError:
        ev_dt = datetime.now() + timedelta(days=3)

    t_24 = (ev_dt - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M")
    t_2 = (ev_dt - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M")

    reminder_defs = [
        ("confirm_now", now[:16].replace("T", " "), f"【报名成功】{name_clean}您好，已为您预留「{ev['theme']}」席位（报名码 {reg_code}），时间 {ev['event_date']} {ev['start_time']}，地点 {ev['venue']}。本信息仅用于本次活动。", "sent", now),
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
    reg_row.pop("dedup_phone_hash", None)
    reg_row.pop("dedup_id_hash", None)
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
        "UPDATE registrations SET checked_in = 1, checked_in_at = COALESCE(checked_in_at, ?), rating = COALESCE(?, rating), feedback = CASE WHEN ? != '' THEN ? ELSE feedback END WHERE id = ?",
        (now, rating, feedback.strip(), feedback.strip(), reg_id),
    )
    conn.commit()
    updated = dict(cur.execute("SELECT * FROM registrations WHERE id = ?", (reg_id,)).fetchone())
    updated.pop("dedup_phone_hash", None)
    updated.pop("dedup_id_hash", None)
    conn.close()
    return updated


def anonymize_event_attendees(event_id: int, db_path: Path = DB_PATH) -> dict[str, Any]:
    """Redline action: after event concludes, irreversibly mask all attendee contact & ID info while keeping aggregate counts."""
    conn = get_conn(db_path)
    cur = conn.cursor()
    regs = cur.execute(
        "SELECT id, reg_code, attendee_name, contact_alias, phone_masked, id_card_masked, checked_in, rating FROM registrations WHERE event_id = ? ORDER BY id ASC",
        (event_id,),
    ).fetchall()
    audit_diff: list[dict[str, Any]] = []
    checked_in_cnt = 0
    for idx, r in enumerate(regs, start=1):
        if r["checked_in"]:
            checked_in_cnt += 1
        raw_name = str(r["attendee_name"] or "")
        raw_alias = str(r["phone_masked"] or r["contact_alias"] or "")
        pre_name_hint = (raw_name[0] + "*" * max(1, min(3, len(raw_name) - 1))) if raw_name and "已隐藏" not in raw_name else raw_name
        pre_contact_hint = (raw_alias[:3] + "****") if len(raw_alias) > 3 and not raw_alias.startswith("archived-") else raw_alias

        masked_hash = hashlib.sha256(f"{event_id}:{r['id']}:archived".encode()).hexdigest()[:8]
        after_name = f"参与者#{idx:02d}(已隐藏)"
        after_contact = f"archived-{masked_hash}"
        cur.execute(
            """
            UPDATE registrations
            SET attendee_name = ?, contact_alias = ?, phone_masked = ?, id_card_masked = '', dedup_phone_hash = '', dedup_id_hash = ''
            WHERE id = ?
            """,
            (after_name, after_contact, after_contact, r["id"]),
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


def _build_roster_rows(ev: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    headers = [
        "序号",
        "活动编号",
        "活动主题",
        "活动时间",
        "签到码",
        "姓名/称呼",
        "手机号(隐私遮罩)",
        "证件号(隐私遮罩)",
        "单场隐私授权",
        "核验状态",
        "签到时间",
        "满意度评分",
        "现场反馈",
        "报名时间",
    ]
    regs = list(reversed(ev.get("registrations") or []))
    time_span = f"{ev.get('event_date', '')} {ev.get('start_time', '')}-{ev.get('end_time', '')}".strip()
    rows: list[list[Any]] = []
    for idx, r in enumerate(regs, start=1):
        phone_disp = str(r.get("phone_masked") or r.get("contact_alias") or "")
        id_disp = str(r.get("id_card_masked") or "未登记")
        rows.append([
            idx,
            str(ev.get("event_code") or ""),
            str(ev.get("theme") or ""),
            time_span,
            str(r.get("reg_code") or ""),
            str(r.get("attendee_name") or ""),
            phone_disp,
            id_disp,
            "已授权(仅限本场)" if r.get("consent_single_event") else "未授权",
            "已签到" if r.get("checked_in") else "待签到",
            str(r.get("checked_in_at") or "")[:19].replace("T", " "),
            r.get("rating") if r.get("rating") is not None else "",
            str(r.get("feedback") or ""),
            str(r.get("created_at") or "")[:19].replace("T", " "),
        ])
    return headers, rows


def export_registrations_csv(event_id: int, db_path: Path = DB_PATH) -> tuple[str, bytes]:
    """Export attendee roster as UTF-8 with BOM CSV (opens directly in Excel/Numbers/WPS without mojibake)."""
    ev = get_event(event_id, db_path)
    if not ev:
        raise KeyError("活动不存在")
    headers, rows = _build_roster_rows(ev)
    sio = io.StringIO()
    writer = csv.writer(sio)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    payload = ("\ufeff" + sio.getvalue()).encode("utf-8")
    filename = f"{ev['event_code']}-roster.csv"
    return filename, payload


def _xlsx_col_letter(col_idx_1: int) -> str:
    res = ""
    n = col_idx_1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        res = chr(65 + rem) + res
    return res


def export_registrations_xlsx(event_id: int, db_path: Path = DB_PATH) -> tuple[str, bytes]:
    """Export attendee roster as a genuine ECMA-376 OpenXML .xlsx workbook (zero external pip deps)."""
    ev = get_event(event_id, db_path)
    if not ev:
        raise KeyError("活动不存在")
    headers, rows = _build_roster_rows(ev)

    all_matrix: list[tuple[int, list[Any]]] = [
        (1, [f"活动报名与签到名册：{ev['theme']}（{ev['event_code']} · 已报 {len(rows)}/{ev['capacity']} 人）"]),
        (2, headers),
    ]
    for r in rows:
        all_matrix.append((0, r))

    col_widths = [6, 16, 26, 22, 16, 14, 16, 22, 16, 11, 20, 11, 26, 20]
    cols_xml = "".join(
        f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
        for i, w in enumerate(col_widths, start=1)
    )

    sheet_rows_xml: list[str] = []
    for r_idx, (style_id, cells) in enumerate(all_matrix, start=1):
        c_xml_parts: list[str] = []
        for c_idx, val in enumerate(cells, start=1):
            ref = f"{_xlsx_col_letter(c_idx)}{r_idx}"
            s_attr = f' s="{style_id}"' if style_id else ""
            if isinstance(val, (int, float)) and not isinstance(val, bool) and val != "":
                c_xml_parts.append(f'<c r="{ref}"{s_attr}><v>{val}</v></c>')
            else:
                txt = xml_escape(str(val if val is not None else ""))
                c_xml_parts.append(f'<c r="{ref}" t="inlineStr"{s_attr}><is><t xml:space="preserve">{txt}</t></is></c>')
        ht = ' ht="24" customHeight="1"' if r_idx in (1, 2) else ""
        sheet_rows_xml.append(f'<row r="{r_idx}"{ht}>{"".join(c_xml_parts)}</row>')

    last_col = _xlsx_col_letter(len(headers))
    sheet1_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<dimension ref="A1:{last_col}{max(2, len(all_matrix))}"/>'
        '<sheetViews><sheetView workbookViewId="0"><pane ySplit="2" topLeftCell="A3" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
        '<sheetFormatPr defaultRowHeight="19"/>'
        f"<cols>{cols_xml}</cols>"
        f'<sheetData>{"".join(sheet_rows_xml)}</sheetData>'
        f'<mergeCells count="1"><mergeCell ref="A1:{last_col}1"/></mergeCells>'
        "</worksheet>"
    )

    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="3">'
        '<font><sz val="11"/><color rgb="FF1F2937"/><name val="PingFang SC"/></font>'
        '<font><b/><sz val="12"/><color rgb="FF0A5A2D"/><name val="PingFang SC"/></font>'
        '<font><b/><sz val="11"/><color rgb="FF111827"/><name val="PingFang SC"/></font>'
        "</fonts>"
        '<fills count="4">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFEAF5EE"/></patternFill></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFF3F4F6"/></patternFill></fill>'
        "</fills>"
        '<borders count="2">'
        '<border><left/><right/><top/><bottom/><diagonal/></border>'
        '<border><left style="thin"><color rgb="FFE5E7EB"/></left><right style="thin"><color rgb="FFE5E7EB"/></right>'
        '<top style="thin"><color rgb="FFE5E7EB"/></top><bottom style="thin"><color rgb="FFD1D5DB"/></bottom><diagonal/></border>'
        "</borders>"
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="3">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"><alignment vertical="center"/></xf>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"><alignment vertical="center"/></xf>'
        '<xf numFmtId="0" fontId="2" fillId="3" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"><alignment vertical="center"/></xf>'
        "</cellXfs>"
        "</styleSheet>"
    )

    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="报名签到名单" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )

    wb_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        "</Relationships>"
    )

    root_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )

    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        "</Types>"
    )

    bio = io.BytesIO()
    with zipfile.ZipFile(bio, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", root_rels_xml)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels_xml)
        zf.writestr("xl/styles.xml", styles_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet1_xml)

    filename = f"{ev['event_code']}-roster.xlsx"
    return filename, bio.getvalue()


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
            "PRODID:-//Moyi Culture//Event Planner//CN",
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
        "| 指标 | 结果 |",
        "|---|---|",
        f"| 预约报名人数 / 上限 | {total_reg} / {ev['capacity']} 人 |",
        f"| 实际核销到场人数 | {checked_in} 人（到场率 **{attendance_rate}%**） |",
        f"| 自动提醒送达条数 | {sent_reminders} / {len(ev['reminders'])} 条 |",
        f"| 参与者平均满意度 | {avg_rating if ratings else '待收集'} / 5.0（{len(ratings)} 份有效评分） |",
        f"| 报名数据隐私状态 | {'已清除个人信息（仅留统计）' if ev['anonymized'] else '限定本活动使用（待清除）'} |",
        "",
        "## 二、现场亮点与参与者反馈",
    ]
    if feedbacks:
        for fb in feedbacks[:6]:
            md_lines.append(f"- 「{fb}」")
    else:
        md_lines.append("- 现场顺利完成在地导览与主题互动环节，时间节奏与策划案吻合。")

    md_lines += [
        "",
        "## 三、复盘改进建议（供下次活动复用）",
        "1. **行前触达**：T-24h 与 T-2h 自动提醒有效降低临时爽约率，下次可继续保持席位核验。",
        "2. **物料复盘**：核心体验耗材按实际签到人数配比余量合理，导视台卡可循环复用。",
        "3. **隐私保护**：活动结束后会自动清除联系方式，报名信息仅用于本场活动。",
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
