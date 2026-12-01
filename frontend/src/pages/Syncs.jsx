import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Syncs() {
  const [rows, setRows] = useState([]);
  const [devices, setDevices] = useState([]);
  const [sources, setSources] = useState([]);
  const [rules, setRules] = useState({});
  const [detail, setDetail] = useState(null);
  const [deviceId, setDeviceId] = useState(1);
  const [sourceId, setSourceId] = useState(1);
  const [mode, setMode] = useState("缓变");
  const [err, setErr] = useState("");
  const load = () =>
    Promise.all([api("/校时单"), api("/设备"), api("/源钟"), api("/钟规")])
      .then(([a, b, c, d]) => {
        setRows(a); setDevices(b); setSources(c); setRules(d);
        if (b[0]) setDeviceId(b[0].id);
        if (c[0]) setSourceId(c[0].id);
      })
      .catch((e) => setErr(String(e.message || e)));
  const loadDetail = (id) => api(`/校时单/${id}`).then(setDetail).catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);
  return (
    <div>
      <h1>校时单</h1>
      <div className="row" style={{ marginTop: 0 }}>
        <span className="badge">写戳跟随 {rules.stamp_follow || "-"}</span>
        <span className="badge">历史口径 {rules.stamp_history || "-"}</span>
      </div>
      <div className="card" style={{ marginTop: "0.8rem" }}>
        <div className="row">
          <select value={deviceId} onChange={(e) => setDeviceId(Number(e.target.value))}>{devices.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>
          <select value={sourceId} onChange={(e) => setSourceId(Number(e.target.value))}>{sources.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
          <select value={mode} onChange={(e) => setMode(e.target.value)}><option>缓变</option><option>步进</option></select>
          <button className="primary" onClick={() => api("/校时单", { method: "POST", body: JSON.stringify({ device_id: deviceId, source_id: sourceId, mode }) }).then(load).catch((e) => setErr(String(e.message || e)))}>开校时单</button>
        </div>
      </div>
      <table style={{ marginTop: "1rem" }}>
        <thead><tr><th>ID</th><th>设备</th><th>模式</th><th>状态</th><th>目标ms</th><th>动作</th></tr></thead>
        <tbody>
          {rows.map((t) => (
            <tr key={t.id}>
              <td>{t.id}</td><td>{t.device_id}</td><td>{t.mode}</td><td>{t.status}</td><td>{t.target_ms}</td>
              <td className="row">
                <button onClick={() => loadDetail(t.id)}>详情</button>
                <button disabled={t.status !== "在途"} onClick={() => api(`/校时单/${t.id}/收口`, { method: "POST" }).then(load).catch((e) => setErr(String(e.message || e)))}>收口</button>
                <button className="warn" disabled={t.status !== "在途"} onClick={() => api(`/校时单/${t.id}/失败回滚`, { method: "POST" }).then(loadDetail(t.id)).catch((e) => setErr(String(e.message || e)))}>回滚</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {detail && (
        <div className="card" style={{ marginTop: "0.8rem" }}>
          <h2>单 #{detail.id} 详情</h2>
          <div className="mono">状态 {detail.status}；目标 {detail.target_ms} ms；设备 local {detail.设备local_ms} ms</div>
          <div className="mono">跟随 {detail.跟随}；历史口径 {detail.历史口径}；戳数 {detail.戳数}</div>
          <div className="row">
            <span className={detail.已重算齐 ? "badge ok" : "badge warn"}>
              {detail.已重算齐 ? "已重算齐" : "未重算齐"}
            </span>
            {(detail.跟随标记 || {}).状态 && (
              <span className={detail.跟随标记.已切换 ? "badge ok" : "badge warn"}>
                跟随切换 {detail.跟随标记.状态}
              </span>
            )}
          </div>
          {detail["FS-23"] && (
            <div className="err">
              {detail["FS-23"].代码} 戳#{detail["FS-23"].戳} 落库 {detail["FS-23"].落库} / 应得 {detail["FS-23"].应得} / 原值 {detail["FS-23"].原值 ?? "-"}
            </div>
          )}
          <table>
            <thead><tr><th>戳</th><th>值ms</th><th>原值</th><th>旧钟</th><th>新钟</th><th>跟随</th><th>回刷</th><th>核对</th></tr></thead>
            <tbody>
              {(detail.戳 || []).map((s) => (
                <tr key={s.id}>
                  <td>{s.id}</td><td className="mono"><b>{s.stamp_ms}</b></td>
                  <td className="mono">{s.original_stamp_ms}</td><td className="mono">{s.old_clock_ms}</td>
                  <td className="mono">{s.new_clock_ms}</td><td>{s.follow}</td>
                  <td>{s.rewrite_count ? `×${s.rewrite_count}` : "-"}</td>
                  <td>{s.对不上 ? <span className="badge warn">未对齐</span> : <span className="badge ok">齐</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {err && <div className="err">{err}</div>}
    </div>
  );
}
