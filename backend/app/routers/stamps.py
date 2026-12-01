from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.db import db
from app.services.stamps import FollowChangeError, attach_ticket_stamp, reconcile_projection
from app.services import follow_audit

router = APIRouter(tags=["在途写戳"])


class StampWrite(BaseModel):
    device_id: int
    payload: str = "业务事件"


@router.get("/写戳/复核")
def review_stamps():
    """读侧复核：逐笔给出旧/新钟快照、是否被回刷，并把与钟规对不上的那笔点名。"""
    with db() as conn:
        rules = follow_audit.current_rules(conn)
        open_ids = follow_audit.open_ticket_ids(conn)
        rows = follow_audit.annotate_rows(conn, rules, open_ids)
        for r in rows:
            r["历史已变"] = int(r["stamp_ms"]) != int(r.get("original_stamp_ms") or r["stamp_ms"])
        unaligned = [r for r in rows if r["对不上"]]
        return {
            "戳": rows,
            "不自洽": reconcile_projection(conn),
            "未对齐": follow_audit.short_unaligned(unaligned),
            "FS-23": follow_audit.fs_item(conn, rules, unaligned),
            "跟随标记": follow_audit.marker(conn, rules, unaligned),
        }


def _panel_stamp_impl(body: StampWrite):
    with db() as conn:
        try:
            return attach_ticket_stamp(conn, body.device_id, body.payload)
        except FollowChangeError as e:
            raise HTTPException(e.status, e.message)


@router.post("/写戳")
def write_stamp(body: StampWrite):
    """写一笔新戳；回执带上这笔吃到的口径，以及当前是否还有未对齐项。"""
    out = _panel_stamp_impl(body)
    with db() as conn:
        rules = follow_audit.current_rules(conn)
        unaligned = follow_audit.collect_unaligned(conn, rules)
        out["钟规跟随"] = rules.get("stamp_follow")
        out["跟随标记"] = follow_audit.marker(conn, rules, unaligned)
        out["FS-23"] = follow_audit.fs_item(conn, rules, unaligned)
        out["未对齐"] = follow_audit.short_unaligned(unaligned)
    return out


@router.get("/写戳")
def list_stamps():
    """历史写戳列表：逐笔带上旧/新钟快照、原值与当前钟规口径。

    返回仍是戳行数组（读侧按行渲染）；未对齐与 FS-23 直接落在那一行上，
    不在这一笔上的行不会冒充「齐」。
    """
    with db() as conn:
        rules = follow_audit.current_rules(conn)
        rows = follow_audit.annotate_rows(conn, rules)
        unaligned = [r for r in rows if r["对不上"]]
        fs = follow_audit.fs_item(conn, rules, unaligned)
        fs_id = fs["戳"] if fs else None
        for r in rows:
            r["FS-23"] = r["id"] == fs_id
        return rows

