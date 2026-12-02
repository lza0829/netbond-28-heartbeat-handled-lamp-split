from __future__ import annotations
from fastapi import APIRouter
from app.db import db
from app.services.common import row_dict

router = APIRouter(tags=["核读廊"])


@router.get("/核读廊")
def list_proj():
    with db() as conn:
        return [row_dict(r) for r in conn.execute("SELECT * FROM verify_proj ORDER BY id DESC LIMIT 80").fetchall()]


@router.get("/核读廊/心跳行")
def heartbeat_rows():
    """心跳超时行：两臂口径、灯亮灭、入网态、是否仍当正常在线，同屏可核。"""
    with db() as conn:
        rows = conn.execute("SELECT * FROM hb_events ORDER BY id DESC").fetchall()
        out = []
        for r in rows:
            d = row_dict(r)
            d["灯仍亮"] = bool(d["lamp_still_on"])
            d["仍入网"] = bool(d["join_still_joined"])
            d["仍当正常在线"] = bool(d["still_normal_online"])
            out.append(d)
        return out


@router.get("/核读廊/摘要")
def summary():
    with db() as conn:
        devices = conn.execute("SELECT COUNT(*) AS c FROM devices WHERE join_state!='已撤'").fetchone()["c"]
        open_s = conn.execute(
            "SELECT COUNT(*) AS c FROM join_sessions WHERE status IN ('开闸中','握手中')"
        ).fetchone()["c"]
        valid_c = conn.execute("SELECT COUNT(*) AS c FROM credentials WHERE status='有效'").fetchone()["c"]
        lit = conn.execute("SELECT COUNT(*) AS c FROM online_lamps WHERE lamp='亮'").fetchone()["c"]
        offline = conn.execute("SELECT COUNT(*) AS c FROM devices WHERE join_state='离线'").fetchone()["c"]
        unconfirmed = conn.execute(
            "SELECT COUNT(*) AS c FROM heartbeat_state WHERE verdict='超时未确认'"
        ).fetchone()["c"]
        return {
            "在册设备": devices,
            "开闸中会话": open_s,
            "有效凭证": valid_c,
            "在线灯亮": lit,
            "离线设备": offline,
            "超时未确认": unconfirmed,
        }
