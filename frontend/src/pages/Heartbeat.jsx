import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Heartbeat() {
  const [devices, setDevices] = useState([]);
  const [deviceId, setDeviceId] = useState("");
  const [rules, setRules] = useState(null);
  const [view, setView] = useState(null);
  const [rows, setRows] = useState([]);
  const [wms, setWms] = useState([]);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");

  const load = () =>
    Promise.all([api("/待入网册"), api("/配网规"), api("/核读廊/心跳行"), api("/心跳/水位")])
      .then(([d, r, h, w]) => {
        setDevices(d);
        setRules(r);
        setRows(h);
        setWms(w);
        if (!deviceId && d[0]) setDeviceId(String(d[0].id));
      })
      .catch((e) => setErr(String(e.message || e)));

  const loadView = (id) =>
    id ? api(`/心跳/状态/${id}`).then(setView).catch(() => setView(null)) : setView(null);

  useEffect(() => {
    load();
  }, []);
  useEffect(() => {
    loadView(deviceId);
  }, [deviceId, rows]);

  const run = (p, body) =>
    api(p, { method: "POST", body: JSON.stringify(body) })
      .then((r) => {
        setMsg(r.outcome ? `结果：${r.outcome}` : "好");
        setErr("");
        return load();
      })
      .catch((e) => {
        setErr(String(e.message || e));
        setMsg("");
      });

  const did = Number(deviceId);
  const setRule = (patch) =>
    api("/配网规", { method: "POST", body: JSON.stringify(patch) }).then(load).catch((e) => setErr(String(e.message || e)));

  return (
    <div className="panel">
      <h2>心跳超时</h2>
      <p className="hero-line">
        已入网亮灯后心跳超时：自动熄臂超时即熄灯改离线；待确认臂保持亮态只标超时未确认。两臂对“超时后灯亮灭 / 是否仍当正常在线”相反可核。
      </p>

      {rules && (
        <div className="row">
          <label>
            心跳秒{" "}
            <input
              type="number"
              value={rules.hb_sec}
              onChange={(e) => setRules({ ...rules, hb_sec: Number(e.target.value) })}
              style={{ width: "5rem" }}
            />
          </label>
          <label>
            超时臂{" "}
            <select value={rules.hb_timeout_arm} onChange={(e) => setRules({ ...rules, hb_timeout_arm: e.target.value })}>
              <option>自动熄</option>
              <option>待确认</option>
            </select>
          </label>
          <button onClick={() => setRule({ hb_sec: rules.hb_sec, hb_timeout_arm: rules.hb_timeout_arm })}>保存口径</button>
          <button className="ghost" onClick={() => setRule({ hb_sec: 1 })}>调短心跳制造超时</button>
        </div>
      )}

      <div className="row">
        <select value={deviceId} onChange={(e) => setDeviceId(e.target.value)}>
          {devices.map((d) => (
            <option key={d.id} value={d.id}>
              {d.id} · {d.name} · {d.join_state}
            </option>
          ))}
        </select>
        <button onClick={() => run("/心跳/打点", { device_id: did })}>打点心跳</button>
        <button className="ghost" onClick={() => run("/心跳/打点", { device_id: did, ago_sec: 5 })}>回拨5s造超时</button>
        <button className="warn" onClick={() => run("/心跳/超时判定", { device_id: did })}>超时判定</button>
        <button className="ghost" onClick={() => run("/心跳/人工确认", { device_id: did })}>人工确认</button>
        <button className="ghost" onClick={() => run("/心跳/回退水位", { device_id: did })}>回退水位</button>
      </div>
      <div className="row">
        <span className="mono">并发/故障注入：</span>
        <button className="ghost" onClick={() => run("/心跳/超时判定", { device_id: did, inject_interleave: "人工拨熄" })}>判定中插人工拨熄</button>
        <button className="ghost" onClick={() => run("/心跳/超时判定", { device_id: did, inject_fail: true })}>判定半截失败</button>
      </div>

      {msg && <div className="ok">{msg}</div>}
      {err && <div className="err">{err}</div>}

      {view && (
        <div className="stats">
          <div className="stat"><span>心跳判读</span><b>{view.verdict}</b></div>
          <div className="stat"><span>灯</span><b>{view.lamp ?? "-"}</b></div>
          <div className="stat"><span>入网态</span><b>{view.join_state}</b></div>
          <div className="stat"><span>心跳年龄</span><b>{view.age_sec ?? "-"}s</b></div>
          <div className="stat"><span>已超时</span><b>{view.timed_out ? "是" : "否"}</b></div>
          <div className="stat"><span>仍当正常在线</span><b>{view.still_normal_online ? "是" : "否"}</b></div>
          <div className="stat"><span>凭证</span><b>{view.cred_status ?? "无"}</b></div>
          <div className="stat"><span>在臂口径</span><b>{view.arm_in_force}</b></div>
        </div>
      )}

      <h3>核读廊·心跳行</h3>
      <table>
        <thead>
          <tr><th>编号</th><th>设备</th><th>臂</th><th>结果</th><th>冲突</th><th>灯</th><th>入网态</th><th>灯仍亮</th><th>仍入网</th><th>仍当正常在线</th><th>判读</th><th>时间</th></tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td className="mono">{r.id}</td>
              <td className="mono">{r.device_id}</td>
              <td>{r.arm}</td>
              <td><span className={"pill" + (r.outcome.includes("回滚") ? " bad" : "")}>{r.outcome}</span></td>
              <td>{r.conflict || "-"}</td>
              <td className="mono">{r.lamp_before}→{r.lamp_after}</td>
              <td className="mono">{r.join_before}→{r.join_after}</td>
              <td>{r.灯仍亮 ? "亮" : "熄"}</td>
              <td>{r.仍入网 ? "入网" : "离线"}</td>
              <td><span className={"pill" + (r.仍当正常在线 ? " bad" : "")}>{r.仍当正常在线 ? "是" : "否"}</span></td>
              <td>{r.verdict_after}</td>
              <td className="mono">{r.at}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3>超时判定前水位</h3>
      <table>
        <thead><tr><th>编号</th><th>设备</th><th>灯</th><th>入网态</th><th>凭证</th><th>留存于</th></tr></thead>
        <tbody>
          {wms.map((w) => (
            <tr key={w.id}>
              <td className="mono">{w.id}</td>
              <td className="mono">{w.device_id}</td>
              <td>{w.snapshot.lamp ?? "-"}</td>
              <td>{w.snapshot.join_state ?? "-"}</td>
              <td>{w.snapshot.cred_status ?? "-"}</td>
              <td className="mono">{w.at}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
