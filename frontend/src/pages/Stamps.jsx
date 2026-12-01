import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Stamps() {
  const [rows, setRows] = useState([]);
  const [devices, setDevices] = useState([]);
  const [review, setReview] = useState(null);
  const [deviceId, setDeviceId] = useState(1);
  const [flash, setFlash] = useState("");
  const [err, setErr] = useState("");
  const load = () => Promise.all([api("/写戳"), api("/设备"), api("/写戳/复核")])
    .then(([a, b, c]) => { setRows(a); setDevices(b); setReview(c); if (b[0]) setDeviceId(b[0].id); })
    .catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);

  const write = () =>
    api("/写戳", { method: "POST", body: JSON.stringify({ device_id: deviceId, payload: "现场事件" }) })
      .then((r) => {
        setFlash(`新戳#{r.id} 吃 {r.follow}（钟规 {r.钟规跟随}），值 ${r.stamp_ms}`);
        setErr("");
        return load();
      })
      .catch((e) => setErr(String(e.message || e)));

  const mark = (review && review.跟随标记) || {};
  const fs = review && review["FS-23"];
  const unaligned = (review && review.未对齐) || [];

  return (
    <div>
      <h1>在途写戳</h1>
      <p className="muted">校时窗内业务写时间戳：跟旧钟还是跟新钟，看钟规。回刷口径下旧戳会被同批改写，原值与现値同屏可核。</p>
      <div className="row" style={{ marginTop: "0.6rem" }}>
        <span className={mark.已切换 ? "badge ok" : mark.状态 === "未对齐" ? "badge warn" : "badge"}>
          跟随切换 {mark.状态 || "-"}
        </span>
      </div>
      <div className="row" style={{ marginTop: "0.8rem" }}>
        <select value={deviceId} onChange={(e) => setDeviceId(Number(e.target.value))}>{devices.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>
        <button className="primary" onClick={write}>写下一条戳</button>
        <button onClick={load}>刷新</button>
      </div>
      {flash && <div className="card" style={{ marginTop: "0.6rem" }}><div className="mono">{flash}</div></div>}
      {fs && (
        <div className="card" style={{ marginTop: "0.6rem", borderColor: "var(--warn)" }}>
          <h2>{fs.代码}：历史戳与策略对不上</h2>
          <div className="mono">戳#{fs.戳} 落库 {fs.落库} / 按钟规应得 {fs.应得} / 原值 {fs.原值 ?? "-"}；问题 {fs.问题.join("、")}</div>
          {unaligned.length > 1 && <div className="mono">另有 {unaligned.length - 1} 笔未对齐</div>}
        </div>
      )}
      <table style={{ marginTop: "1rem" }}>
        <thead><tr><th>ID</th><th>设备</th><th>戳ms</th><th>原值</th><th>旧钟</th><th>新钟</th><th>跟随</th><th>按钟规应得</th><th>回刷</th><th>单</th><th>核对</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.id}>
          <td>{r.id}</td><td>{r.device_id}</td>
          <td className="mono"><b>{r.stamp_ms}</b></td>
          <td className="mono">{r.original_stamp_ms ?? r.stamp_ms}</td>
          <td className="mono">{r.old_clock_ms ?? "-"}</td>
          <td className="mono">{r.new_clock_ms ?? "-"}</td>
          <td>{r.follow}</td>
          <td className="mono">{r["按钟规应得"]}</td>
          <td>{r.rewrite_count ? `已回刷×${r.rewrite_count}` : "-"}</td>
          <td>{r.ticket_id || "-"}</td>
          <td>{r["FS-23"] ? <span className="badge warn">FS-23</span> : r.对不上 ? <span className="badge warn">未对齐</span> : <span className="badge ok">齐</span>}</td>
        </tr>)}</tbody>
      </table>
      {review && review.不自洽.length > 0 && (
        <div className="err">读侧不自洽：{review.不自洽.join("；")}</div>
      )}
      {review && review.不自洽.length === 0 && unaligned.length === 0 && <div className="muted" style={{ marginTop: "0.6rem" }}>读侧复核：全部戳与跟随口径自洽。</div>}
      {err && <div className="err">{err}</div>}
    </div>
  );
}
