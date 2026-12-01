import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Rules() {
  const [rules, setRules] = useState(null);
  const [err, setErr] = useState("");
  const [flash, setFlash] = useState("");
  const [preview, setPreview] = useState(null);
  const load = () => api("/钟规").then(setRules).catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);
  if (!rules) return <div><h1>钟规</h1>{err && <div className="err">{err}</div>}</div>;

  const otherFollow = rules.stamp_follow === "跟新钟" ? "跟旧钟" : "跟新钟";
  const otherPolicy = rules.stamp_history === "只向后" ? "回刷" : "只向后";

  const doPreview = () =>
    api(`/钟规/跟随预演?new_follow=${encodeURIComponent(otherFollow)}`)
      .then((p) => { setPreview(p); setFlash(""); setErr(""); })
      .catch((e) => setErr(String(e.message || e)));

  const switchFollow = () =>
    api("/钟规", { method: "PATCH", body: JSON.stringify({ stamp_follow: otherFollow }) })
      .then((r) => {
        setPreview(null);
        setFlash(
          `跟随 ${r.改跟随.旧} → ${r.改跟随.新}（${r.改跟随.口径}），回刷 ${r.改跟随.回刷笔数} 笔，命中 ${r.改跟随.命中戳.length} 笔`
        );
        setErr("");
        return load();
      })
      .catch((e) => setErr(String(e.message || e)));

  const switchPolicy = () =>
    api("/钟规", { method: "PATCH", body: JSON.stringify({ stamp_history: otherPolicy }) })
      .then((r) => { setFlash(`口径 → ${r.stamp_history}`); setErr(""); return load(); })
      .catch((e) => setErr(String(e.message || e)));

  const mark = rules.跟随标记 || {};
  const fs = rules["FS-23"];
  const unaligned = rules.未对齐 || [];

  return (
    <div>
      <h1>钟规</h1>
      <div className="card" style={{ marginTop: "0.8rem" }}>
        <div className="mono">默认模式 {rules.default_mode}</div>
        <div className="mono">步进阈值 {rules.step_threshold_ms} ms</div>
        <div className="mono">拧速 {rules.slew_rate_ppm} ppm</div>
        <div className="mono">写戳跟随 <b>{rules.stamp_follow}</b></div>
        <div className="mono">历史口径 <b>{rules.stamp_history}</b></div>
        <div className="row" style={{ marginTop: "0.5rem" }}>
          <span className={mark.已切换 ? "badge ok" : mark.状态 === "未对齐" ? "badge warn" : "badge"}>
            跟随切换 {mark.状态 || "-"}
          </span>
          {mark.切换单 != null && <span className="badge">切换 #{mark.切换单}</span>}
        </div>
        <p className="muted">
          只向后：改跟随只约束之后新戳，已落库 stamp_ms 冻结。回刷：改跟随把本单窗内已落库戳按新跟随同事务回刷；失败整单回到改规前。
        </p>
        {mark.已切换 === false && mark.原因 && mark.原因.length > 0 && (
          <div className="err">
            切换未完成：{mark.原因.join("；")}
            {fs && <div className="mono">{fs.代码} 戳#{fs.戳} 落库 {fs.落库} / 应得 {fs.应得} / 原值 {fs.原值}</div>}
          </div>
        )}
        {fs && (
          <div className="card" style={{ marginTop: "0.6rem", borderColor: "var(--warn)" }}>
            <h2>{fs.代码}：历史戳与策略对不上</h2>
            <div className="mono">
              戳#{fs.戳} · 单{fs.单 ?? "-"} · 设备{fs.设备} · 落库 {fs.落库} · 按钟规应得 {fs.应得} · 原值 {fs.原值 ?? "-"}
            </div>
            <div className="mono">戳跟随 {fs.跟随} / 钟规跟随 {fs.钟规跟随}；问题：{fs.问题.join("、")}</div>
          </div>
        )}
        {unaligned.length > 1 && (
          <div className="mono" style={{ marginTop: "0.4rem" }}>另有 {unaligned.length - 1} 笔未对齐，详见跟随审计。</div>
        )}
        <div className="row">
          <button onClick={doPreview}>预演切到 {otherFollow}</button>
          <button className="primary" onClick={switchFollow}>切换写戳跟随 → {otherFollow}</button>
          <button onClick={switchPolicy}>切换历史口径 → {otherPolicy}</button>
          <button onClick={() => api("/钟规", { method: "PATCH", body: JSON.stringify({ default_mode: rules.default_mode === "缓变" ? "步进" : "缓变" }) }).then(load).catch((e) => setErr(String(e.message || e)))}>切换默认模式</button>
        </div>
      </div>
      {flash && <div className="card" style={{ marginTop: "0.6rem" }}><div className="mono">{flash}</div></div>}
      {preview && (
        <div className="card" style={{ marginTop: "0.6rem" }}>
          <h2>跟随预演</h2>
          <div className="mono">口径 {preview.口径}；旧 {preview.旧跟随} → 新 {preview.新跟随}</div>
          <div className="mono">在途单 {JSON.stringify(preview.在途单)}；命中戳 {JSON.stringify(preview.命中戳)}</div>
          <div className="mono">预计回刷 {preview.回刷笔数} 笔</div>
          <table>
            <thead><tr><th>戳</th><th>单</th><th>设备</th><th>前</th><th>后</th></tr></thead>
            <tbody>
              {preview.回刷.map((c) => (
                <tr key={c.id}><td>{c.id}</td><td>{c.ticket_id}</td><td>{c.device_id}</td><td className="mono">{c.before}</td><td className="mono">{c.after}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {err && <div className="err">{err}</div>}
    </div>
  );
}
