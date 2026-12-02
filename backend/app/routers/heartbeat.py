from __future__ import annotations
import json
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.db import db
from app.services.common import now_iso, row_dict
from app.services import heartbeat as hb

router = APIRouter(tags=["心跳超时"])


class BeatIn(BaseModel):
    device_id: int
    ago_sec: int | None = None  # 测试用：把心跳回拨 N 秒，立刻制造超时


class AdjudgeIn(BaseModel):
    device_id: int
    inject_interleave: str | None = None  # 测试用：判定中途插入 "人工拨熄"/"人工拨亮"
    inject_fail: bool = False             # 测试用：判定应用半截强制失败


class ConfirmIn(BaseModel):
    device_id: int


def _must_device(conn, device_id: int):
    d = conn.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    if not d:
        raise HTTPException(404, "设备不存在")
    return d


@router.get("/心跳/状态/{device_id}")
def status(device_id: int):
    with db() as conn:
        _must_device(conn, device_id)
        view = hb.compute_view(conn, device_id)
        ev = hb.latest_event(conn, device_id)
        wm = hb.latest_watermark(conn, device_id)
        return {
            **view,
            "latest_event": ev,
            "latest_watermark": (json.loads(wm["snapshot"]) if wm else None),
            "latest_watermark_at": (wm["at"] if wm else None),
        }


@router.get("/心跳/事件")
def events():
    with db() as conn:
        return [row_dict(r) for r in conn.execute("SELECT * FROM hb_events ORDER BY id DESC").fetchall()]


@router.get("/心跳/水位")
def watermarks():
    with db() as conn:
        rows = conn.execute("SELECT * FROM hb_watermarks ORDER BY id DESC").fetchall()
        return [{**row_dict(r), "snapshot": json.loads(r["snapshot"])} for r in rows]


@router.post("/心跳/打点")
def beat(body: BeatIn):
    with db() as conn:
        _must_device(conn, body.device_id)
        st = hb.get_state(conn, body.device_id)
        if st and st["hb_status"] == "判定中":
            raise HTTPException(409, "超时判定中，拒打点")
        if body.ago_sec:
            from datetime import datetime, timedelta, timezone
            at = (datetime.now(timezone.utc) - timedelta(seconds=body.ago_sec)).strftime("%Y-%m-%dT%H:%M:%SZ")
        else:
            at = now_iso()
        if st:
            conn.execute(
                "UPDATE heartbeat_state SET last_seen_at=?, hb_status='正常', updated_at=? WHERE device_id=?",
                (at, now_iso(), body.device_id),
            )
        else:
            conn.execute(
                "INSERT INTO heartbeat_state(device_id, last_seen_at, hb_status, verdict, updated_at) VALUES (?,?,?,?,?)",
                (body.device_id, at, "正常", hb.V_NORMAL, now_iso()),
            )
        view = hb.compute_view(conn, body.device_id)
        from app.services.beat_row import remember_arrival
        remember_arrival(conn, body.device_id, view.get("age_sec"))
        return view


@router.post("/心跳/超时判定")
def adjudge(body: AdjudgeIn):
    """两阶段：先留水位，再按选定臂应用；中途冲突/失败一律退回水位。"""
    with db() as conn:
        _must_device(conn, body.device_id)
        rules = hb.get_rules(conn)
        arm = rules["hb_timeout_arm"]
        view = hb.compute_view(conn, body.device_id)
        if view["hb_status"] == "判定中":
            raise HTTPException(409, "已有判定在进行")
        from app.services.beat_row import processing_timed_out
        if not processing_timed_out(conn, body.device_id, view):
            raise HTTPException(409, f"未超时：心跳{view['age_sec']}s < 阈{view['hb_sec']}s")

        # 阶段一：留水位 + 置判定中
        snap = hb.snapshot(conn, body.device_id)
        cur = conn.execute(
            "INSERT INTO hb_watermarks(device_id, snapshot, at) VALUES (?,?,?)",
            (body.device_id, json.dumps(snap, ensure_ascii=False), now_iso()),
        )
        wm_id = cur.lastrowid
        conn.execute(
            "UPDATE heartbeat_state SET hb_status='判定中', timeout_arm=?, timeout_at=?, updated_at=? WHERE device_id=?",
            (arm, now_iso(), now_iso(), body.device_id),
        )

        # 注入并发：判定中途来了一次人工拨灯
        if body.inject_interleave:
            lamp_now = hb.get_lamp(conn, body.device_id)
            cur_seq = (lamp_now["lamp_seq"] if lamp_now else 0) + 1
            manual = "熄" if body.inject_interleave == "人工拨熄" else "亮"
            conn.execute(
                "UPDATE online_lamps SET lamp=?, updated_at=?, lamp_seq=? WHERE device_id=?",
                (manual, now_iso(), cur_seq, body.device_id),
            )

        # 冲突探测：水位后灯被外力拨过 → 回水位
        lamp_after = hb.get_lamp(conn, body.device_id)
        seq_now = lamp_after["lamp_seq"] if lamp_after else None
        if seq_now != snap["lamp_seq"]:
            hb.restore_to_watermark(conn, snap)
            conn.execute(
                "UPDATE heartbeat_state SET hb_status='正常', updated_at=? WHERE device_id=?",
                (now_iso(), body.device_id),
            )
            ev_id = hb.record_event(
                conn, device_id=body.device_id, arm=arm, outcome="回滚·并发冲突",
                conflict=body.inject_interleave or "外力拨灯",
                lamp_before=snap["lamp"], lamp_after=snap["lamp"],
                join_before=snap["join_state"], join_after=snap["join_state"],
                lamp_still_on=1 if snap["lamp"] == "亮" else 0,
                join_still_joined=1 if snap["join_state"] == "已入网" else 0,
                still_normal_online=0, hb_status_after="正常", verdict_after=hb.V_WAIT,
                watermark_id=wm_id,
            )
            ev = hb.latest_event(conn, body.device_id)
            hb.log_proj(conn, "心跳", ev_id, hb.event_projection(ev))
            return {"outcome": "回滚·并发冲突", "event": ev, "view": hb.compute_view(conn, body.device_id)}

        # 阶段二：按臂应用；注入失败则回水位
        try:
            if arm == hb.ARM_AUTO:
                conn.execute(
                    "UPDATE online_lamps SET lamp='熄', updated_at=?, lamp_seq=lamp_seq+1 WHERE device_id=?",
                    (now_iso(), body.device_id),
                )
                if body.inject_fail:
                    raise RuntimeError("注入应用失败")
                conn.execute("UPDATE devices SET join_state='离线' WHERE id=?", (body.device_id,))
                verdict = hb.V_OFFLINE
                lamp_to, join_to = "熄", "离线"
            else:  # 待确认：灯与入网态保持，只标超时未确认
                if body.inject_fail:
                    raise RuntimeError("注入应用失败")
                verdict = hb.V_UNCONFIRMED
                lamp_to, join_to = snap["lamp"], snap["join_state"]
            conn.execute(
                "UPDATE heartbeat_state SET hb_status='正常', verdict=?, updated_at=? WHERE device_id=?",
                (verdict, now_iso(), body.device_id),
            )
        except Exception:
            hb.restore_to_watermark(conn, snap)
            conn.execute(
                "UPDATE heartbeat_state SET hb_status='正常', updated_at=? WHERE device_id=?",
                (now_iso(), body.device_id),
            )
            ev_id = hb.record_event(
                conn, device_id=body.device_id, arm=arm, outcome="回滚·应用失败",
                conflict="注入应用失败" if body.inject_fail else "应用异常",
                lamp_before=snap["lamp"], lamp_after=snap["lamp"],
                join_before=snap["join_state"], join_after=snap["join_state"],
                lamp_still_on=1 if snap["lamp"] == "亮" else 0,
                join_still_joined=1 if snap["join_state"] == "已入网" else 0,
                still_normal_online=0, hb_status_after="正常", verdict_after=hb.V_WAIT,
                watermark_id=wm_id,
            )
            ev = hb.latest_event(conn, body.device_id)
            hb.log_proj(conn, "心跳", ev_id, hb.event_projection(ev))
            return {"outcome": "回滚·应用失败", "event": ev, "view": hb.compute_view(conn, body.device_id)}

        ev_id = hb.record_event(
            conn, device_id=body.device_id, arm=arm, outcome="已判定",
            conflict=None,
            lamp_before=snap["lamp"], lamp_after=lamp_to,
            join_before=snap["join_state"], join_after=join_to,
            lamp_still_on=1 if lamp_to == "亮" else 0,
            join_still_joined=1 if join_to == "已入网" else 0,
            still_normal_online=0, hb_status_after="正常", verdict_after=verdict,
            watermark_id=wm_id,
        )
        ev = hb.latest_event(conn, body.device_id)
        from app.services.beat_row import attach_peer
        attach_peer(conn, body.device_id, ev_id)
        ev = hb.latest_event(conn, body.device_id)
        hb.log_proj(conn, "心跳", ev_id, hb.event_projection(ev))
        return {"outcome": "已判定", "event": ev, "view": hb.compute_view(conn, body.device_id)}


@router.post("/心跳/人工确认")
def confirm(body: ConfirmIn):
    with db() as conn:
        _must_device(conn, body.device_id)
        view = hb.compute_view(conn, body.device_id)
        if view["verdict"] not in (hb.V_UNCONFIRMED, hb.V_OFFLINE, hb.V_WAIT, hb.V_WAIT_ADJ):
            raise HTTPException(409, f"无待确认超时（当前判读：{view['verdict']}）")
        before = view["verdict"]
        conn.execute(
            "UPDATE heartbeat_state SET verdict=?, confirmed_at=?, hb_status='正常', updated_at=? WHERE device_id=?",
            (hb.V_CONFIRMED, now_iso(), now_iso(), body.device_id),
        )
        ev_id = hb.record_event(
            conn, device_id=body.device_id, arm=view["arm_in_force"], outcome="人工确认",
            conflict=None, lamp_before=view["lamp"], lamp_after=view["lamp"],
            join_before=view["join_state"], join_after=view["join_state"],
            lamp_still_on=1 if view["lamp"] == "亮" else 0,
            join_still_joined=1 if view["join_state"] == "已入网" else 0,
            still_normal_online=0, hb_status_after="正常", verdict_after=hb.V_CONFIRMED,
            watermark_id=None,
        )
        hb.log_proj(conn, "心跳", ev_id, f"心跳人工确认·{before}→超时已确认·灯{view['lamp']}·态{view['join_state']}")
        return {"outcome": "人工确认", "view": hb.compute_view(conn, body.device_id)}


@router.post("/心跳/回退水位")
def rollback_watermark(body: ConfirmIn):
    """把卡在判定中/判定失败的设备退回最近一次超时判定前水位。"""
    with db() as conn:
        _must_device(conn, body.device_id)
        wm = hb.latest_watermark(conn, body.device_id)
        if not wm:
            raise HTTPException(404, "无水位可退")
        snap = json.loads(wm["snapshot"])
        hb.restore_to_watermark(conn, snap)
        conn.execute(
            "UPDATE heartbeat_state SET hb_status='正常', updated_at=? WHERE device_id=?",
            (now_iso(), body.device_id),
        )
        ev_id = hb.record_event(
            conn, device_id=body.device_id, arm=hb.get_rules(conn)["hb_timeout_arm"],
            outcome="回滚·人工退水位", conflict=None,
            lamp_before=None, lamp_after=snap["lamp"],
            join_before=None, join_after=snap["join_state"],
            lamp_still_on=1 if snap["lamp"] == "亮" else 0,
            join_still_joined=1 if snap["join_state"] == "已入网" else 0,
            still_normal_online=0, hb_status_after="正常", verdict_after=hb.V_WAIT,
            watermark_id=wm["id"],
        )
        ev = hb.latest_event(conn, body.device_id)
        hb.log_proj(conn, "心跳", ev_id, hb.event_projection(ev))
        return {"outcome": "回滚·人工退水位", "event": ev, "view": hb.compute_view(conn, body.device_id)}
