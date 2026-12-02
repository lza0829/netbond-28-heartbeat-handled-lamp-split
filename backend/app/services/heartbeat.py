from __future__ import annotations
import json
from datetime import datetime, timezone
from app.services.common import now_iso

# —— 心跳超时口径 · 灯具侧 ——
# 分叉两臂：'自动熄' | '待确认'。选臂即定口径；同一超时事件只能落一种口径。
ARM_AUTO = "自动熄"
ARM_PENDING = "待确认"
ARMS = (ARM_AUTO, ARM_PENDING)

# verdict（读侧判读）取值，正常在线之外一律不算“仍当正常在线”。
V_NORMAL = "正常在线"
V_WAIT = "超时待判"
V_WAIT_ADJ = "超时待判·判定中"
V_UNCONFIRMED = "超时未确认"
V_OFFLINE = "超时已离线"
V_CONFIRMED = "超时已确认"
V_FAILED = "超时判定失败·待重判"
V_RECOVERED = "心跳已恢复"
TIMEOUT_VERDICTS = (V_UNCONFIRMED, V_OFFLINE, V_CONFIRMED)


def parse_iso(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def age_seconds(last_seen: str | None, now: datetime | None = None) -> int | None:
    if not last_seen:
        return None
    now = now or datetime.now(timezone.utc)
    return int((now - parse_iso(last_seen)).total_seconds())


def get_rules(conn) -> dict:
    return dict(conn.execute("SELECT * FROM join_rules WHERE id=1").fetchone())


def get_state(conn, device_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM heartbeat_state WHERE device_id=?", (device_id,)).fetchone()
    return dict(row) if row else None


def get_lamp(conn, device_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM online_lamps WHERE device_id=?", (device_id,)).fetchone()
    return dict(row) if row else None


def snapshot(conn, device_id: int) -> dict:
    """超时判定前水位：灯态/入网态/凭证态/心跳态，原样留存以便回滚与复核。"""
    dev = conn.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    lamp = get_lamp(conn, device_id)
    cred = conn.execute(
        "SELECT id, status, token_ver, ssid FROM credentials WHERE device_id=? ORDER BY id DESC LIMIT 1",
        (device_id,),
    ).fetchone()
    st = get_state(conn, device_id)
    return {
        "device_id": device_id,
        "join_state": dev["join_state"] if dev else None,
        "lamp": lamp["lamp"] if lamp else None,
        "lamp_seq": lamp["lamp_seq"] if lamp else None,
        "lamp_updated_at": lamp["updated_at"] if lamp else None,
        "cred_status": cred["status"] if cred else None,
        "cred_id": cred["id"] if cred else None,
        "cred_ver": cred["token_ver"] if cred else None,
        "hb_status": st["hb_status"] if st else None,
        "hb_verdict": st["verdict"] if st else None,
        "last_seen_at": st["last_seen_at"] if st else None,
        "at": now_iso(),
    }


def compute_view(conn, device_id: int) -> dict:
    """读侧唯一入口：心跳超时后灯与入网态听谁的，全部在此复算，不靠展示皮。"""
    rules = get_rules(conn)
    hb_sec = int(rules["hb_sec"])
    arm = rules["hb_timeout_arm"]
    dev = conn.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    lamp = get_lamp(conn, device_id)
    st = get_state(conn, device_id)
    cred = conn.execute(
        "SELECT id, status, token_ver FROM credentials WHERE device_id=? ORDER BY id DESC LIMIT 1",
        (device_id,),
    ).fetchone()

    lamp_s = lamp["lamp"] if lamp else None
    join_s = dev["join_state"] if dev else None
    last_seen = st["last_seen_at"] if st else None
    age = age_seconds(last_seen)
    timed_out = bool(last_seen) and age is not None and age >= hb_sec
    hb_status = st["hb_status"] if st else "正常"
    stored_verdict = st["verdict"] if st else None

    if hb_status == "判定中":
        verdict = V_WAIT_ADJ
    elif timed_out:
        if stored_verdict in TIMEOUT_VERDICTS:
            verdict = stored_verdict
        else:
            verdict = V_WAIT
    else:
        if stored_verdict in TIMEOUT_VERDICTS:
            verdict = V_RECOVERED
        elif lamp_s == "亮" and join_s == "已入网":
            verdict = V_NORMAL
        else:
            verdict = f"心跳正常·灯{lamp_s or '无'}·态{join_s or '无'}"

    still_normal_online = verdict == V_NORMAL
    return {
        "device_id": device_id,
        "device_name": dev["name"] if dev else None,
        "hb_sec": hb_sec,
        "lamp": lamp_s,
        "join_state": join_s,
        "last_seen_at": last_seen,
        "age_sec": age,
        "timed_out": timed_out,
        "hb_status": hb_status,
        "verdict": verdict,
        "still_normal_online": still_normal_online,
        "online_claim": verdict,  # 超时后“灯与入网态听谁”的答案
        "arm_in_force": arm,
        "timeout_arm": (st or {}).get("timeout_arm"),
        "timeout_at": (st or {}).get("timeout_at"),
        "confirmed_at": (st or {}).get("confirmed_at"),
        "cred_status": cred["status"] if cred else None,
        "cred_id": cred["id"] if cred else None,
        "lamp_seq": lamp["lamp_seq"] if lamp else None,
    }


def latest_event(conn, device_id: int) -> dict | None:
    row = conn.execute(
        "SELECT * FROM hb_events WHERE device_id=? ORDER BY id DESC LIMIT 1", (device_id,)
    ).fetchone()
    return dict(row) if row else None


def latest_watermark(conn, device_id: int) -> dict | None:
    row = conn.execute(
        "SELECT * FROM hb_watermarks WHERE device_id=? ORDER BY id DESC LIMIT 1", (device_id,)
    ).fetchone()
    return dict(row) if row else None


def restore_to_watermark(conn, snap: dict) -> None:
    """把灯态与入网态退回超时判定前水位（不改凭证；凭证有效态保持可旁读）。"""
    did = snap["device_id"]
    cur = get_lamp(conn, did)
    if snap.get("lamp") is None:
        if cur is not None:
            conn.execute("DELETE FROM online_lamps WHERE device_id=?", (did,))
    else:
        seq = (cur["lamp_seq"] if cur else 0) + 1
        if cur is not None:
            conn.execute(
                "UPDATE online_lamps SET lamp=?, updated_at=?, lamp_seq=? WHERE device_id=?",
                (snap["lamp"], now_iso(), seq, did),
            )
        else:
            conn.execute(
                "INSERT INTO online_lamps(device_id, lamp, updated_at, lamp_seq) VALUES (?,?,?,?)",
                (did, snap["lamp"], now_iso(), seq),
            )
    if snap.get("join_state") is not None:
        conn.execute("UPDATE devices SET join_state=? WHERE id=?", (snap["join_state"], did))


def log_proj(conn, kind: str, ref_id: int, projection: str) -> None:
    conn.execute(
        "INSERT INTO verify_proj(kind, ref_id, projection, at) VALUES (?,?,?,?)",
        (kind, ref_id, projection, now_iso()),
    )


def record_event(conn, **kw) -> int:
    cols = (
        "device_id", "arm", "outcome", "conflict", "lamp_before", "lamp_after",
        "join_before", "join_after", "lamp_still_on", "join_still_joined",
        "still_normal_online", "hb_status_after", "verdict_after", "watermark_id", "at",
    )
    vals = [kw.get(c) if c != "at" else kw.get("at", now_iso()) for c in cols]
    cur = conn.execute(
        f"INSERT INTO hb_events({','.join(cols)}) VALUES ({','.join(['?'] * len(cols))})", vals
    )
    return cur.lastrowid


def event_projection(ev: dict) -> str:
    """核读廊心跳行一句话：两臂口径同屏可分，且显式标“非正常在线”。"""
    if ev["outcome"] in ("回滚·并发冲突", "回滚·应用失败"):
        return (
            f"心跳回退·{ev['outcome']}·水位灯{ev['lamp_after']}·态{ev['join_after']}"
            f"·凭证不动·非正常在线"
        )
    if ev["arm"] == ARM_AUTO:
        tail = "灯熄·态离线·非正常在线"
    else:
        tail = "灯亮·态保持·超时未确认·非正常在线"
    return f"心跳超时·{ev['arm']}·灯{ev['lamp_before']}→{ev['lamp_after']}·态{ev['join_before']}→{ev['join_after']}·{tail}"
