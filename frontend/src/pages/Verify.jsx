import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Verify() {
  const [rows, setRows] = useState([]);
  const [hb, setHb] = useState([]);
  const [sum, setSum] = useState(null);
  const [err, setErr] = useState("");
  const load = () => Promise.all([api("/核读廊"), api("/核读廊/摘要"), api("/核读廊/心跳行")]).then(([r, s, h]) => { setRows(r); setSum(s); setHb(h); }).catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);
  return (
    <div className="panel">
      <h2>核读廊</h2>
      {sum && (
        <div className="stats">
          {Object.entries(sum).map(([k, v]) => (
            <div className="stat" key={k}><span>{k}</span><b>{v}</b></div>
          ))}
        </div>
      )}
      {err && <div className="err">{err}</div>}
      <h3>心跳行（两臂同屏可核）</h3>
      <table>
        <thead><tr><th>编号</th><th>设备</th><th>臂</th><th>结果</th><th>灯</th><th>入网态</th><th>灯仍亮</th><th>仍入网</th><th>仍当正常在线</th><th>判读</th></tr></thead>
        <tbody>
          {hb.map((r) => (
            <tr key={r.id}>
              <td className="mono">{r.id}</td>
              <td className="mono">{r.device_id}</td>
              <td>{r.arm}</td>
              <td><span className={"pill" + (r.outcome.includes("回滚") ? " bad" : "")}>{r.outcome}</span></td>
              <td className="mono">{r.lamp_before}→{r.lamp_after}</td>
              <td className="mono">{r.join_before}→{r.join_after}</td>
              <td>{r.灯仍亮 ? "亮" : "熄"}</td>
              <td>{r.仍入网 ? "入网" : "离线"}</td>
              <td><span className={"pill" + (r.仍当正常在线 ? " bad" : "")}>{r.仍当正常在线 ? "是" : "否"}</span></td>
              <td>{r.verdict_after}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h3>投影</h3>
      <table>
        <thead><tr><th>编号</th><th>种类</th><th>引用</th><th>投影</th><th>时间</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td className="mono">{r.id}</td>
              <td>{r.kind}</td>
              <td className="mono">{r.ref_id}</td>
              <td>{r.projection}</td>
              <td className="mono">{r.at}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
