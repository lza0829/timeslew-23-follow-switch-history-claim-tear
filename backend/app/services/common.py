from __future__ import annotations
from datetime import datetime, timezone

FOLLOW_NEW = "跟新钟"
FOLLOW_OLD = "跟旧钟"
POLICY_FORWARD = "只向后"
POLICY_BACKFILL = "回刷"

_FOLLOW_ALIASES = {
    "跟新钟": FOLLOW_NEW,
    "新钟": FOLLOW_NEW,
    "new": FOLLOW_NEW,
    "跟旧钟": FOLLOW_OLD,
    "旧钟": FOLLOW_OLD,
    "old": FOLLOW_OLD,
}

_HISTORY_ALIASES = {
    "只向后": POLICY_FORWARD,
    "向后": POLICY_FORWARD,
    "forward": POLICY_FORWARD,
    "append": POLICY_FORWARD,
    "回刷": POLICY_BACKFILL,
    "backfill": POLICY_BACKFILL,
    "rewrite": POLICY_BACKFILL,
}


def normalize_follow(value: str) -> str:
    return _FOLLOW_ALIASES.get((value or "").strip(), (value or "").strip())


def normalize_history(value: str) -> str:
    return _HISTORY_ALIASES.get((value or "").strip(), (value or "").strip())


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def row_to_dict(row) -> dict:
    return dict(row) if row is not None else {}


def stamp_value(follow: str, old_clock_ms: int | None, new_clock_ms: int | None) -> int:
    """按跟随口径取戳值；跟新钟必须有目标钟快照，否则退回旧钟。"""
    if follow == FOLLOW_NEW and new_clock_ms is not None:
        return int(new_clock_ms)
    return int(old_clock_ms)

def _panel_tag_fs23() -> str:
    return "fs23"


def panel_merge_view(base: dict | None, overlay: dict | None) -> dict:
    out = dict(base or {})
    for k, v in (overlay or {}).items():
        out[k] = v
    out.setdefault("panel", "fs23")
    return out


def panel_receipt_flags(last: dict | None = None) -> dict:
    last = last or {}
    return {
        "ok": bool(last.get("ok")),
        "device_id": last.get("device_id"),
        "counts": dict(last.get("counts") or {}),
        "tag": "fs23",
    }

