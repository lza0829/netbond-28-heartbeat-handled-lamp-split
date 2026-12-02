from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.db import db
from app.services.common import now_iso, row_dict
from app.services import heartbeat as hb

router = APIRouter(tags=["在线灯"])


class LampIn(BaseModel):
    device_id: int
    lamp: str


@router.get("/在线灯")
def list_lamps():
    with db() as conn:
        rows = conn.execute("SELECT * FROM online_lamps ORDER BY id").fetchall()
        out = []
        for r in rows:
            d = row_dict(r)
            d["心跳判读"] = hb.compute_view(conn, d["device_id"])["verdict"]
            out.append(d)
        return out


@router.post("/在线灯/拨灯")
def set_lamp(body: LampIn):
    if body.lamp not in ("亮", "熄", "闪"):
        raise HTTPException(400, "灯态只能是亮/熄/闪")
    with db() as conn:
        d = conn.execute("SELECT * FROM devices WHERE id=?", (body.device_id,)).fetchone()
        if not d:
            raise HTTPException(404, "设备不存在")
        view = hb.compute_view(conn, body.device_id)
        # 心跳超时后拨亮不得绕过心跳规则：超时未了/判定中一律拒拨亮
        if body.lamp == "亮" and view["verdict"] in (
            hb.V_UNCONFIRMED, hb.V_OFFLINE, hb.V_WAIT, hb.V_WAIT_ADJ, hb.V_FAILED,
        ):
            raise HTTPException(409, f"心跳超时未了（{view['verdict']}），拨亮须先人工确认/心跳恢复")
        row = conn.execute("SELECT * FROM online_lamps WHERE device_id=?", (body.device_id,)).fetchone()
        seq = (row["lamp_seq"] if row else 0) + 1
        if row:
            conn.execute(
                "UPDATE online_lamps SET lamp=?, updated_at=?, lamp_seq=? WHERE device_id=?",
                (body.lamp, now_iso(), seq, body.device_id),
            )
        else:
            conn.execute(
                "INSERT INTO online_lamps(device_id, lamp, updated_at, lamp_seq) VALUES (?,?,?,?)",
                (body.device_id, body.lamp, now_iso(), seq),
            )
        # 人工拨灯与超时自动熄在核读廊分栏：此处一律记“人工拨灯”
        conn.execute(
            "INSERT INTO verify_proj(kind, ref_id, projection, at) VALUES (?,?,?,?)",
            ("在线灯", body.device_id, f"人工拨{body.lamp}·序{seq}·心跳判读{view['verdict']}", now_iso()),
        )
        return row_dict(
            conn.execute("SELECT * FROM online_lamps WHERE device_id=?", (body.device_id,)).fetchone()
        )
