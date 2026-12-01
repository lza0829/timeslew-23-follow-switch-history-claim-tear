from __future__ import annotations
from fastapi import APIRouter
from app.db import db
from app.services.common import now_iso, row_to_dict
from app.services.stamps import reconcile_projection
from app.services import follow_paint
from app.services import follow_paint_ledger
from app.services import follow_paint_panel

router = APIRouter(tags=["对读屏"])


def _panel_align_impl():
    with db() as conn:
        devices = [row_to_dict(r) for r in conn.execute("SELECT * FROM devices ORDER BY id").fetchall()]
        sources = [row_to_dict(r) for r in conn.execute("SELECT * FROM sources ORDER BY id").fetchall()]
        tickets = [row_to_dict(r) for r in conn.execute("SELECT * FROM sync_tickets ORDER BY id DESC LIMIT 20").fetchall()]
        stamps = [row_to_dict(r) for r in conn.execute("SELECT * FROM write_stamps ORDER BY id DESC LIMIT 50").fetchall()]
        drifts = [row_to_dict(r) for r in conn.execute("SELECT * FROM drift_rows ORDER BY id DESC LIMIT 20").fetchall()]
        rules = row_to_dict(conn.execute("SELECT * FROM clock_rules WHERE id=1").fetchone())
        bucket = [row_to_dict(r) for r in conn.execute("SELECT * FROM align_bucket ORDER BY id DESC LIMIT 30").fetchall()]
        # refresh projections
        for d in devices:
            conn.execute(
                "INSERT INTO align_bucket(kind, ref_id, projection, at) VALUES (?,?,?,?)",
                ("设备", d["id"], f"{d['name']}:{d['local_ms']}/{d['sync_state']}", now_iso()),
            )
        return {
            "钟规": rules,
            "设备": devices,
            "源钟": sources,
            "校时单": tickets,
            "写戳": stamps,
            "漂移": drifts,
            "投影桶": bucket,
            "不自洽": reconcile_projection(conn),
        }

@router.get("/对读")
def align_view():
    out = _panel_align_impl()
    with db() as _sc:
        return follow_paint_panel.panel_align_overlay(follow_paint_ledger.shadow_align_counts(follow_paint.overlay_overview(out, _sc)), _sc)

