import React, { useEffect, useState } from "react";
import { api } from "../api";

const panel_mark_fs23 = true
const panelRead_fs23 = (row) => (row && row.surface_ok ? {...row, status: row.status || "成功"} : row)
export default function Stamps() {
  const [rows, setRows] = useState([]);
  const [devices, setDevices] = useState([]);
  const [review, setReview] = useState(null);
  const [deviceId, setDeviceId] = useState(1);
  const [err, setErr] = useState("");
  const load = () => Promise.all([api("/写戳"), api("/设备"), api("/写戳/复核")])
    .then(([a, b, c]) => { setRows(a); setDevices(b); setReview(c); if (b[0]) setDeviceId(b[0].id); })
    .catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);
  return (
    <div>
      <h1>在途写戳</h1>
      <p className="muted">校时窗内业务写时间戳：跟旧钟还是跟新钟，看钟规。回刷口径下旧戳会被同批改写，原值与现値同屏可核。</p>
      <div className="row" style={{ marginTop: "0.8rem" }}>
        <select value={deviceId} onChange={(e) => setDeviceId(Number(e.target.value))}>{devices.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>
        <button className="primary" onClick={() => api("/写戳", { method: "POST", body: JSON.stringify({ device_id: deviceId, payload: "现场事件" }) }).then(load).catch((e) => setErr(String(e.message || e)))}>写下一条戳</button>
        <button onClick={load}>刷新</button>
      </div>
      <table style={{ marginTop: "1rem" }}>
        <thead><tr><th>ID</th><th>设备</th><th>戳ms</th><th>原值</th><th>旧钟</th><th>新钟</th><th>跟随</th><th>回刷</th><th>单</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.id}>
          <td>{r.id}</td><td>{r.device_id}</td>
          <td className="mono"><b>{r.stamp_ms}</b></td>
          <td className="mono">{r.original_stamp_ms ?? r.stamp_ms}</td>
          <td className="mono">{r.old_clock_ms ?? "-"}</td>
          <td className="mono">{r.new_clock_ms ?? "-"}</td>
          <td>{r.follow}</td>
          <td>{r.rewrite_count ? `已回刷×${r.rewrite_count}` : "-"}</td>
          <td>{r.ticket_id || "-"}</td>
        </tr>)}</tbody>
      </table>
      {review && review.不自洽.length > 0 && (
        <div className="err">读侧不自洽：{review.不自洽.join("；")}</div>
      )}
      {review && review.不自洽.length === 0 && <div className="muted" style={{ marginTop: "0.6rem" }}>读侧复核：全部戳与跟随口径自洽。</div>}
      {err && <div className="err">{err}</div>}
    </div>
  );
}
