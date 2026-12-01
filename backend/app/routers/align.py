from __future__ import annotations
from fastapi import APIRouter
from app.db import db
from app.services.common import now_iso, row_to_dict
from app.services.stamps import reconcile_projection
from app.services import follow_audit

router = APIRouter(tags=["对读屏"])


def _panel_align_impl():
    with db() as conn:
        devices = [row_to_dict(r) for r in conn.execute("SELECT * FROM devices ORDER BY id").fetchall()]
        sources = [row_to_dict(r) for r in conn.execute("SELECT * FROM sources ORDER BY id").fetchall()]
        tickets = [row_to_dict(r) for r in conn.execute("SELECT * FROM sync_tickets ORDER BY id DESC LIMIT 20").fetchall()]
        drifts = [row_to_dict(r) for r in conn.execute("SELECT * FROM drift_rows ORDER BY id DESC LIMIT 20").fetchall()]
        rules = row_to_dict(conn.execute("SELECT * FROM clock_rules WHERE id=1").fetchone())
        bucket = [row_to_dict(r) for r in conn.execute("SELECT * FROM align_bucket ORDER BY id DESC LIMIT 30").fetchall()]
        # refresh projections
        for d in devices:
            conn.execute(
                "INSERT INTO align_bucket(kind, ref_id, projection, at) VALUES (?,?,?,?)",
                ("设备", d["id"], f"{d['name']}:{d['local_ms']}/{d['sync_state']}", now_iso()),
            )
        stamps = follow_audit.annotate_rows(conn, rules)
        unaligned = [r for r in stamps if r["对不上"]]
        fs = follow_audit.fs_item(conn, rules, unaligned)
        mark = follow_audit.marker(conn, rules, unaligned)
        return {
            "钟规": rules,
            "设备": devices,
            "源钟": sources,
            "校时单": tickets,
            # 对读历史戳格：每行都带自身口径、钟规口径与「对不上」判定。
            "写戳": stamps,
            "漂移": drifts,
            "投影桶": bucket,
            "不自洽": reconcile_projection(conn),
            "未对齐": follow_audit.short_unaligned(unaligned),
            "FS-23": fs,
            "跟随标记": mark,
            # 未对齐项还在时，对读格不得自称已重算齐。
            "已重算齐": bool(mark["已切换"] and not unaligned),
        }

@router.get("/对读")
def align_view():
    return _panel_align_impl()

