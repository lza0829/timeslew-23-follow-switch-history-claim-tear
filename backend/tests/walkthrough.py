"""人工逐句复核脚本：改跟随 ↔ 写戳交错、回刷后对读旧行跳变、半截回退。

不用 pytest，直接 python 跑；每步打印数字，读侧旧行是否跳一眼可核。
用法：cd backend && ../.venv/bin/python tests/walkthrough.py
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("TIMESLEW_DB", str(Path(tempfile.mkdtemp(prefix="timeslew-walk-")) / "w.db"))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


def line(t):
    print("\n== " + t + " ==")


def stamps(c):
    return c.get("/api/写戳").json()


with TestClient(app) as c:
    setting = c.patch("/api/钟规", json={"stamp_follow": "跟新钟", "stamp_history": "只向后"}).json()
    print("钟规:", setting["stamp_follow"], setting["stamp_history"])

    line("1. 开单，先写两笔（跟新钟）")
    tid = c.post("/api/校时单", json={"device_id": 1, "source_id": 2, "mode": "缓变"}).json()["id"]
    a = c.post("/api/写戳", json={"device_id": 1}).json()
    b = c.post("/api/写戳", json={"device_id": 1}).json()
    print("戳A", a["id"], a["stamp_ms"], a["follow"], "| 戳B", b["id"], b["stamp_ms"], b["follow"])

    line("2. 只向后口径：改跟随后再写一笔")
    c.patch("/api/钟规", json={"stamp_follow": "跟旧钟"})
    d = c.post("/api/写戳", json={"device_id": 1}).json()
    rows = {s["id"]: s for s in stamps(c)}
    print("历史A", rows[a["id"]]["stamp_ms"], "(应冻结)", "| 历史B", rows[b["id"]]["stamp_ms"], "(应冻结)")
    print("新戳D", d["stamp_ms"], d["follow"], "(应吃新跟随=旧钟)")

    line("3. 回刷口径：再写两笔，然后翻回跟新钟")
    c.patch("/api/钟规", json={"stamp_history": "回刷"})
    e = c.post("/api/写戳", json={"device_id": 1}).json()
    f = c.post("/api/写戳", json={"device_id": 1}).json()
    before = {s["id"]: s["stamp_ms"] for s in stamps(c)}
    out = c.patch("/api/钟规", json={"stamp_follow": "跟新钟"}).json()
    print("回刷笔数:", out["改跟随"]["回刷笔数"], "命中:", out["改跟随"]["命中戳"])
    rows = {s["id"]: s for s in stamps(c)}
    for sid in (e["id"], f["id"]):
        print(f"戳{sid}: {before[sid]} -> {rows[sid]['stamp_ms']} 原值{rows[sid]['original_stamp_ms']} 回刷{rows[sid]['rewrite_count']}")

    line("4. 对读旧行是否跳新值")
    align = c.get("/api/对读").json()
    for s in sorted(align["写戳"], key=lambda x: x["id"]):
        print("对读戳", s["id"], s["stamp_ms"], s["follow"], "原值", s["original_stamp_ms"],
              "按钟规应得", s["按钟规应得"], "对不上" if s["对不上"] else "齐")
    print("不自洽:", align["不自洽"], "| 已重算齐:", align["已重算齐"], "| 标记:", align["跟随标记"]["状态"])
    audit = c.get("/api/跟随审计").json()
    print("审计切换行:", [(x["切换"], x["旧跟随"], x["新跟随"], x["历史样例"][0]["stamp_ms"]) for x in audit["切换记录"]])
    print("审计 FS-23:", audit["FS-23"])

    line("5. 半截失败：改跟随中途抛错，钟规与戳都应回到改规前")
    snap = {s["id"]: s["stamp_ms"] for s in stamps(c)}
    import app.routers.rules as rules_mod

    real = rules_mod.apply_follow_change

    def boom(conn, follow):
        conn.execute("UPDATE write_stamps SET stamp_ms=-1 WHERE id=?", (e["id"],))
        raise RuntimeError("模拟半截")

    rules_mod.apply_follow_change = boom
    try:
        c.patch("/api/钟规", json={"stamp_follow": "跟旧钟"})
    except Exception as ex:  # TestClient 会抛
        print("预期失败:", type(ex).__name__)
    rules_mod.apply_follow_change = real
    after = {s["id"]: s["stamp_ms"] for s in stamps(c)}
    print("脏戳回滚:", after[e["id"]] == snap[e["id"]], "| 钟规:", c.get("/api/钟规").json()["stamp_follow"])

    line("5.5 偷改历史：完成标记应撤下并点名 FS-23")
    import sqlite3
    from app.config import DB_PATH

    con = sqlite3.connect(str(DB_PATH))
    con.execute("UPDATE write_stamps SET stamp_ms=424242 WHERE id=?", (e["id"],))
    con.commit()
    con.close()
    mark = c.get("/api/钟规").json()["跟随标记"]
    print("标记:", mark["状态"], "| 原因:", mark["原因"])
    print("FS-23:", c.get("/api/跟随审计").json()["FS-23"])

    line("6. 空闲无在途改跟随：已收口单历史不动")
    c.post(f"/api/校时单/{tid}/收口")
    frozen = {s["id"]: s["stamp_ms"] for s in stamps(c)}
    c.patch("/api/钟规", json={"stamp_follow": "跟旧钟"})
    now = {s["id"]: s["stamp_ms"] for s in stamps(c)}
    print("收口单历史冻结:", frozen == now)
