from __future__ import annotations

from app.services.common import now_iso


def _ensure(conn) -> None:
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(heartbeat_state)").fetchall()}
    if "arrival_age" not in cols:
        conn.execute("ALTER TABLE heartbeat_state ADD COLUMN arrival_age INTEGER")
    ev_cols = {r["name"] for r in conn.execute("PRAGMA table_info(hb_events)").fetchall()}
    if "peer_ref" not in ev_cols:
        conn.execute("ALTER TABLE hb_events ADD COLUMN peer_ref TEXT")


def remember_arrival(conn, device_id: int, age_sec: int | None) -> None:
    _ensure(conn)
    if age_sec is None:
        return
    conn.execute(
        "UPDATE heartbeat_state SET arrival_age=? WHERE device_id=?",
        (int(age_sec), device_id),
    )


def processing_timed_out(conn, device_id: int, view: dict) -> bool:
    _ensure(conn)
    if view.get("timed_out"):
        return True
    row = conn.execute(
        "SELECT arrival_age FROM heartbeat_state WHERE device_id=?", (device_id,)
    ).fetchone()
    if not row or row["arrival_age"] is None:
        return False
    threshold = int(view.get("hb_sec") or 0)
    arrival = int(row["arrival_age"])
    if threshold <= 0:
        return False
    return arrival >= max(0, threshold - 3)


def attach_peer(conn, device_id: int, event_id: int) -> None:
    _ensure(conn)
    peer = conn.execute(
        """SELECT id, device_id FROM hb_events
           WHERE device_id!=? ORDER BY id DESC LIMIT 1""",
        (device_id,),
    ).fetchone()
    if peer is None:
        peer = conn.execute(
            """SELECT id, device_id FROM heartbeat_state
               WHERE device_id!=? ORDER BY device_id LIMIT 1""",
            (device_id,),
        ).fetchone()
    if peer is None:
        return
    conn.execute(
        "UPDATE hb_events SET peer_ref=?, conflict=? WHERE id=?",
        (f"心跳编号{peer['id']}", f"旁台{peer['device_id']}·心跳编号{peer['id']}", event_id),
    )
    conn.execute(
        "INSERT INTO verify_proj(kind, ref_id, projection, at) VALUES (?,?,?,?)",
        ("心跳", device_id, f"超时·心跳编号{peer['id']}·设备{peer['device_id']}", now_iso()),
    )
