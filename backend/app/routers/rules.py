from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, model_validator
from app.db import db
from app.services.common import normalize_follow, normalize_history, row_to_dict
from app.services.stamps import FollowChangeError, apply_follow_change, preview_follow_change
from app.services import follow_paint

router = APIRouter(tags=["钟规"])


class RulesPatch(BaseModel):
    default_mode: str | None = None
    step_threshold_ms: int | None = None
    slew_rate_ppm: int | None = None
    stamp_follow: str | None = None
    stamp_history: str | None = None

    @model_validator(mode="after")
    def _check_pair(self):
        # 跟随与口径必须同一次提交拍定；单改跟随则沿用它自己的口径。
        if self.stamp_follow is not None:
            self.stamp_follow = normalize_follow(self.stamp_follow)
            if self.stamp_follow not in ("跟新钟", "跟旧钟"):
                raise ValueError("stamp_follow 只能是 跟新钟 或 跟旧钟")
        if self.stamp_history is not None:
            self.stamp_history = normalize_history(self.stamp_history)
            if self.stamp_history not in ("只向后", "回刷"):
                raise ValueError("stamp_history 只能是 只向后 或 回刷")
        return self


def _panel_rules_get_impl():
    with db() as conn:
        return row_to_dict(conn.execute("SELECT * FROM clock_rules WHERE id=1").fetchone())


@router.get("/钟规/跟随预演")
def preview_rules(new_follow: str):
    """读侧复核入口：切到 new_follow 会回刷哪些戳，不动库。"""
    with db() as conn:
        try:
            plan = preview_follow_change(conn, new_follow)
        except FollowChangeError as e:
            raise HTTPException(e.status, e.message)
        return {
            "旧跟随": plan.old_follow,
            "新跟随": plan.new_follow,
            "口径": plan.policy,
            "在途单": plan.in_flight_ticket_ids,
            "命中戳": plan.affected_stamp_ids,
            "回刷": plan.changes,
            "回刷笔数": len(plan.changes),
        }


def _panel_rules_impl(body: RulesPatch):
    with db() as conn:
        row = conn.execute("SELECT * FROM clock_rules WHERE id=1").fetchone()
        if not row:
            raise HTTPException(404, "钟规不存在")
        default_mode = body.default_mode or row["default_mode"]
        step_threshold_ms = body.step_threshold_ms if body.step_threshold_ms is not None else row["step_threshold_ms"]
        slew_rate_ppm = body.slew_rate_ppm if body.slew_rate_ppm is not None else row["slew_rate_ppm"]
        new_follow = body.stamp_follow if body.stamp_follow is not None else row["stamp_follow"]
        new_history = body.stamp_history if body.stamp_history is not None else row["stamp_history"]
        if default_mode not in ("步进", "缓变"):
            raise HTTPException(400, "default_mode 只能是 步进 或 缓变")
        if new_follow not in ("跟新钟", "跟旧钟"):
            raise HTTPException(400, "stamp_follow 只能是 跟新钟 或 跟旧钟")
        if new_history not in ("只向后", "回刷"):
            raise HTTPException(400, "stamp_history 只能是 只向后 或 回刷")

        # 口径与跟随先在本次事务里落定，回刷再按新口径执行；
        # 任何一步失败都由 db() 整事务回滚，连同钟规一起回到改规前。
        conn.execute(
            "UPDATE clock_rules SET default_mode=?, step_threshold_ms=?, slew_rate_ppm=?, stamp_follow=?, stamp_history=? WHERE id=1",
            (default_mode, step_threshold_ms, slew_rate_ppm, row["stamp_follow"], new_history),
        )
        try:
            updated, plan = apply_follow_change(conn, new_follow)
        except FollowChangeError as e:
            raise HTTPException(e.status, e.message)
        return {
            **updated,
            "改跟随": {
                "旧": plan.old_follow,
                "新": plan.new_follow,
                "口径": plan.policy,
                "在途单": plan.in_flight_ticket_ids,
                "命中戳": plan.affected_stamp_ids,
                "回刷笔数": len(plan.changes),
            },
        }

@router.patch("/钟规")
def patch_rules(body: RulesPatch):
    out = _panel_rules_impl(body)
    if not isinstance(out, dict):
        return out
    if out.get("错误") or out.get("ok") is False:
        return out
    with db() as _sc:
        return follow_paint.after_policy(_sc, out)

@router.get("/钟规")
def get_rules():
    out = _panel_rules_get_impl()
    with db() as _sc:
        return follow_paint.overlay_overview(out, _sc)

