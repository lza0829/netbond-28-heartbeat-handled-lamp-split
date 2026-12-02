from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.db import db
from app.services.common import row_dict
from app.services import heartbeat as hb

router = APIRouter(tags=["配网规"])


class RulesIn(BaseModel):
    window_sec: int | None = None
    contend: str | None = None
    rollback_default: str | None = None
    rotate_policy: str | None = None
    hb_sec: int | None = None
    hb_timeout_arm: str | None = None


@router.get("/配网规")
def get_rules():
    with db() as conn:
        return row_dict(conn.execute("SELECT * FROM join_rules WHERE id=1").fetchone())


@router.post("/配网规")
def set_rules(body: RulesIn):
    if body.hb_timeout_arm is not None and body.hb_timeout_arm not in hb.ARMS:
        raise HTTPException(400, f"心跳超时臂只能是：{'/'.join(hb.ARMS)}")
    if body.hb_sec is not None and body.hb_sec < 1:
        raise HTTPException(400, "心跳秒须≥1")
    with db() as conn:
        cur = conn.execute("SELECT * FROM join_rules WHERE id=1").fetchone()
        window_sec = body.window_sec if body.window_sec is not None else cur["window_sec"]
        contend = body.contend or cur["contend"]
        rollback_default = body.rollback_default or cur["rollback_default"]
        rotate_policy = body.rotate_policy or cur["rotate_policy"]
        hb_sec = body.hb_sec if body.hb_sec is not None else cur["hb_sec"]
        hb_timeout_arm = body.hb_timeout_arm or cur["hb_timeout_arm"]
        conn.execute(
            "UPDATE join_rules SET window_sec=?, contend=?, rollback_default=?, rotate_policy=?, hb_sec=?, hb_timeout_arm=? WHERE id=1",
            (window_sec, contend, rollback_default, rotate_policy, hb_sec, hb_timeout_arm),
        )
        return row_dict(conn.execute("SELECT * FROM join_rules WHERE id=1").fetchone())
