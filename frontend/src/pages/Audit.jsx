import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Audit() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const load = () => api("/跟随审计").then(setData).catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);
  if (!data) return <div><h1>跟随审计</h1>{err && <div className="err">{err}</div>}</div>;

  const mark = data.跟随标记 || {};
  const fs = data["FS-23"];
  const unaligned = data.未对齐 || [];
  const switches = data.切换记录 || [];

  return (
    <div>
      <h1>跟随审计</h1>
      <p className="lead">切换行、历史样例、未对齐项与 FS-23 同屏：切换事件和抽到的历史行必须是同一笔戳。</p>
      <div className="row" style={{ marginTop: 0 }}>
        <button className="primary" onClick={load}>刷新</button>
        <span className={mark.已切换 ? "badge ok" : mark.状态 === "未对齐" ? "badge warn" : "badge"}>
          跟随切换 {mark.状态 || "-"}
        </span>
        <span className={data.已重算齐 ? "badge ok" : "badge warn"}>
          {data.已重算齐 ? "已重算齐" : "未重算齐"}
        </span>
      </div>

      {mark.已切换 === false && mark.原因 && mark.原因.length > 0 && (
        <div className="err" style={{ marginTop: "0.6rem" }}>
          {mark.原因.join("；")}
        </div>
      )}

      {fs && (
        <div className="card" style={{ marginTop: "0.7rem", borderColor: "var(--warn)" }}>
          <h2>{fs.代码}：历史戳与策略对不上</h2>
          <div className="mono">戳#{fs.戳} · 单{fs.单 ?? "-"} · 设备{fs.设备} · 落库 {fs.落库} · 按钟规应得 {fs.应得} · 原值 {fs.原值 ?? "-"}</div>
          <div className="mono">戳跟随 {fs.跟随} / 钟规跟随 {fs.钟规跟随}；问题 {fs.问题.join("、")}</div>
        </div>
      )}

      {switches.length === 0 ? (
        <div className="empty">尚无改跟随事件</div>
      ) : (
        switches.map((sw) => (
          <div className="card" key={sw.切换} style={{ marginTop: "0.7rem" }}>
            <h2>切换 #{sw.切换} {sw.旧跟随} → {sw.新跟随}（{sw.口径}）{sw.当前 ? " · 当前" : ""}</h2>
            <div className="mono">时间 {sw.时间}；在途单 {JSON.stringify(sw.在途单)}；改写戳 {JSON.stringify(sw.改写戳)}</div>
            <div className="mono">钟规跟随 {sw.钟规跟随}；历史口径 {sw.历史口径}</div>
            {sw.当前 && (
              <div className="row" style={{ marginTop: "0.3rem" }}>
                <span className={sw.对齐 ? "badge ok" : "badge warn"}>
                  快照对照 {sw.对齐 ? "对得上" : "对不上"}
                </span>
                {sw.说明 && <span className="badge warn">{sw.说明}</span>}
              </div>
            )}
            <div className="row">
              <span className="metric-label">历史样例</span>
            </div>
            <table>
              <thead><tr><th>戳</th><th>现値</th><th>原值</th><th>跟随</th><th>按钟规应得</th><th>核对</th></tr></thead>
              <tbody>
                {(sw.历史样例 || []).map((s) => (
                  <tr key={s.id}>
                    <td>{s.id}</td>
                    <td className="mono">{s.stamp_ms}</td>
                    <td className="mono">{s.original_stamp_ms ?? "-"}</td>
                    <td>{s.follow}</td>
                    <td className="mono">{s["按钟规应得"]}</td>
                    <td>{s.对不上 ? <span className="badge warn">对不上</span> : <span className="badge ok">对得上</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {sw.当前 && sw.未对齐 && sw.未对齐.length > 0 && (
              <div className="err">
                未对齐项：{sw.未对齐.map((m) => (m.类 ? `戳#${m.戳}(${Array.isArray(m.类) ? m.类.join("/") : m.类})` : `戳#${m.戳} ${m.类型 || m.类}`)).join("；")}
              </div>
            )}
          </div>
        ))
      )}

      {unaligned.length > 0 && (
        <div className="card" style={{ marginTop: "0.7rem" }}>
          <h2>未对齐项</h2>
          <table>
            <thead><tr><th>戳</th><th>设备</th><th>单</th><th>落库</th><th>应得</th><th>原值</th><th>问题</th></tr></thead>
            <tbody>
              {unaligned.map((u) => (
                <tr key={u.戳}>
                  <td>{u.戳}</td><td>{u.设备}</td><td>{u.单 ?? "-"}</td>
                  <td className="mono">{u.落库}</td><td className="mono">{u.应得}</td>
                  <td className="mono">{u.原值 ?? "-"}</td>
                  <td>{Array.isArray(u.类) ? u.类.join("、") : u.类}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="card" style={{ marginTop: "0.7rem" }}>
        <h2>已改写行</h2>
        {(data.已改写行 || []).length === 0 ? <div className="empty">没有被回刷改写的历史行</div> : (
          <table>
            <thead><tr><th>戳</th><th>设备</th><th>单</th><th>现値</th><th>原值</th><th>跟随</th><th>回刷</th></tr></thead>
            <tbody>
              {(data.已改写行 || []).map((r) => (
                <tr key={r.id}>
                  <td>{r.id}</td><td>{r.device_id}</td><td>{r.ticket_id ?? "-"}</td>
                  <td className="mono">{r.stamp_ms}</td><td className="mono">{r.original_stamp_ms ?? "-"}</td>
                  <td>{r.follow}</td><td>{r.rewrite_count ? `×${r.rewrite_count}` : "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {err && <div className="err">{err}</div>}
    </div>
  );
}
