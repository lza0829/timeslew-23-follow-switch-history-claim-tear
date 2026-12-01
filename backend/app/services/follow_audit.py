"""改跟随 × 历史戳的跟随审计与对齐判定。

判定是「算出来的」，不是「落库后信的」：
- 每笔戳必须与它自己记录的 follow 自洽（stamp_ms == stamp_value(follow, 旧钟, 新钟)）。
- 回刷口径下，当前在途单窗内的戳还必须与「当前钟规跟随」同口径；
  任何一笔没跟上，都算未对齐。
- 最近一次改跟随落库时留一份「切换时快照」；之后有人绕过接口偷改历史，
  快照对不上，完成标记就不能再挂。

FS-23 = 历史戳与钟规/口径对不上的那一笔（按戳号取最早的一笔）。
"""
from __future__ import annotations

import json

from app.services.common import (
    POLICY_BACKFILL,
    normalize_follow,
    normalize_history,
    stamp_value,
)

FS_CODE = "FS-23"
MARK_DONE = "已完成"
MARK_OPEN = "未对齐"
MARK_NONE = "无切换"


def _load(raw, default=None):
    if not raw:
        return default
    try:
        if isinstance(raw, (list, dict)):
            return raw
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def _dump(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def current_rules(conn) -> dict:
    row = conn.execute("SELECT * FROM clock_rules WHERE id=1").fetchone()
    return dict(row) if row is not None else {}


def open_ticket_ids(conn) -> set[int]:
    rows = conn.execute("SELECT id FROM sync_tickets WHERE status='在途'").fetchall()
    return {int(r["id"]) for r in rows}


def stamp_rows(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM write_stamps ORDER BY id").fetchall()]


def row_issues(row: dict, rules: dict, open_ids: set[int]) -> list[str]:
    """一笔戳与「自身口径 + 当前钟规」之间的出入，返回问题名（空表示对齐）。"""
    issues: list[str] = []
    own = int(stamp_value(row["follow"], row["old_clock_ms"], row["new_clock_ms"]))
    if int(row["stamp_ms"]) != own:
        issues.append("自洽")

    follow_now = normalize_follow(rules.get("stamp_follow", ""))
    policy = normalize_history(rules.get("stamp_history", ""))
    if policy == POLICY_BACKFILL and row.get("ticket_id") in open_ids:
        if normalize_follow(row["follow"]) != follow_now:
            issues.append("口径滞后")
        expect_now = int(stamp_value(follow_now, row["old_clock_ms"], row["new_clock_ms"]))
        if int(row["stamp_ms"]) != expect_now:
            issues.append("未按钟规跟随")
    return issues


def annotate_rows(conn, rules: dict | None = None, open_ids: set[int] | None = None) -> list[dict]:
    rules = rules if rules is not None else current_rules(conn)
    open_ids = open_ids if open_ids is not None else open_ticket_ids(conn)
    follow_now = normalize_follow(rules.get("stamp_follow", ""))
    rows = []
    for row in stamp_rows(conn):
        issues = row_issues(row, rules, open_ids)
        row["按口径应得"] = int(stamp_value(row["follow"], row["old_clock_ms"], row["new_clock_ms"]))
        row["按钟规应得"] = int(stamp_value(follow_now, row["old_clock_ms"], row["new_clock_ms"]))
        row["原值"] = row.get("original_stamp_ms")
        row["现値"] = row["stamp_ms"]
        row["对不上"] = bool(issues)
        row["问题"] = issues
        rows.append(row)
    return rows


def collect_unaligned(conn, rules: dict | None = None, open_ids: set[int] | None = None) -> list[dict]:
    rows = annotate_rows(conn, rules, open_ids)
    return [r for r in rows if r["对不上"]]


def fs_item(conn, rules: dict | None = None, unaligned: list[dict] | None = None) -> dict | None:
    """FS-23：历史戳与钟规/口径对不上的最早那一笔。"""
    rules = rules if rules is not None else current_rules(conn)
    unaligned = unaligned if unaligned is not None else collect_unaligned(conn, rules)
    if not unaligned:
        return None
    return _fs_item(unaligned[0], rules)


def short_unaligned(rows: list[dict]) -> list[dict]:
    return [
        {
            "戳": r["id"],
            "问题": r["问题"],
            "落库": r["stamp_ms"],
            "应得": r["按钟规应得"],
            "原值": r.get("original_stamp_ms"),
        }
        for r in rows
    ]


def _fs_item(row: dict, rules: dict) -> dict:
    return {
        "代码": FS_CODE,
        "戳": row["id"],
        "设备": row.get("device_id"),
        "单": row.get("ticket_id"),
        "落库": row["stamp_ms"],
        "应得": row["按钟规应得"],
        "原值": row.get("original_stamp_ms"),
        "跟随": row["follow"],
        "钟规跟随": rules.get("stamp_follow"),
        "问题": row["问题"],
    }


def latest_switch(conn) -> dict | None:
    row = conn.execute("SELECT * FROM follow_switches ORDER BY id DESC LIMIT 1").fetchone()
    return dict(row) if row is not None else None


def _snapshot_mismatches(conn, sw: dict) -> list[dict]:
    """切换时快照与当前落库值逐笔对照；对不上即「切换后历史被改」。"""
    items = _load(sw.get("snapshot"), []) or []
    out = []
    for item in items:
        cur = conn.execute("SELECT * FROM write_stamps WHERE id=?", (item["id"],)).fetchone()
        if cur is None:
            out.append({"戳": item["id"], "类": "戳已不存在", "切换时": item})
            continue
        cur = dict(cur)
        if int(cur["stamp_ms"]) != int(item["stamp_ms"]) or normalize_follow(cur["follow"]) != normalize_follow(item["follow"]):
            out.append(
                {
                    "戳": item["id"],
                    "类": "切换后历史被改",
                    "切换时": {"stamp_ms": item["stamp_ms"], "follow": item["follow"],
                               "original_stamp_ms": item.get("original_stamp_ms")},
                    "现": {"stamp_ms": cur["stamp_ms"], "follow": cur["follow"],
                           "original_stamp_ms": cur.get("original_stamp_ms")},
                }
            )
    return out


def marker(conn, rules: dict | None = None, unaligned: list[dict] | None = None) -> dict:
    rules = rules if rules is not None else current_rules(conn)
    unaligned = unaligned if unaligned is not None else collect_unaligned(conn, rules)
    sw = latest_switch(conn)
    reasons: list[str] = []
    if sw is None:
        return {
            "已切换": False,
            "状态": MARK_NONE,
            "切换单": None,
            "原因": ["尚未记录改跟随事件"],
            "未对齐笔数": len(unaligned),
        }

    if normalize_follow(rules.get("stamp_follow", "")) != normalize_follow(sw["new_follow"]):
        reasons.append(
            f"钟规跟随已从切换后的 {sw['new_follow']} 回到 {rules.get('stamp_follow')}"
        )
    if normalize_history(rules.get("stamp_history", "")) != normalize_history(sw["policy"]):
        reasons.append(
            f"历史口径徽标为 {rules.get('stamp_history')}，与切换时 {sw['policy']} 不一致"
        )
    for miss in _snapshot_mismatches(conn, sw):
        reasons.append(
            f"戳#{miss['戳']} {miss['类']}：切换时 {miss.get('切换时')}，现 {miss.get('现')}"
        )
    if unaligned:
        first = unaligned[0]
        reasons.append(
            f"{FS_CODE} 戳#{first['id']} 历史戳与钟规对不上（{row_issues(first, rules, open_ticket_ids(conn))}）"
        )

    done = not reasons
    return {
        "已切换": done,
        "状态": MARK_DONE if done else MARK_OPEN,
        "切换单": sw["id"],
        "旧跟随": sw["old_follow"],
        "新跟随": sw["new_follow"],
        "口径": sw["policy"],
        "时间": sw["started_at"],
        "原因": reasons,
        "未对齐笔数": len(unaligned),
    }


def _sample_rows(conn, sw: dict | None, annotated: list[dict], n: int = 2) -> list[dict]:
    by_id = {r["id"]: r for r in annotated}
    picked: list[dict] = []
    if sw is not None:
        for item in _load(sw.get("snapshot"), []) or []:
            row = by_id.get(item["id"])
            if row is not None and row not in picked:
                picked.append(row)
            if len(picked) >= n:
                break
    for row in annotated:
        if len(picked) >= n:
            break
        if row not in picked:
            picked.append(row)
    return picked[: max(n, len(picked))]


def _switch_view(conn, sw: dict, rules: dict, annotated: list[dict], current: bool) -> dict:
    views = {
        "切换": sw["id"],
        "旧跟随": sw["old_follow"],
        "新跟随": sw["new_follow"],
        "口径": sw["policy"],
        "时间": sw["started_at"],
        "在途单": _load(sw.get("in_flight_ticket_ids"), []),
        "改写戳": _load(sw.get("rewritten_ids"), []),
        "当前": bool(current),
        "钟规跟随": rules.get("stamp_follow"),
        "历史口径": rules.get("stamp_history"),
        "历史样例": _sample_rows(conn, sw, annotated),
    }
    if current:
        misses = _snapshot_mismatches(conn, sw)
        mismatched = [r for r in annotated if r["id"] in {m["戳"] for m in misses}]
        views["对齐"] = not misses
        views["未对齐"] = misses + [
            {**{k: r.get(k) for k in ("id", "stamp_ms", "follow", "original_stamp_ms")}, "类": "读数对不上"}
            for r in mismatched
        ]
        policy_note = None
        if normalize_history(rules.get("stamp_history", "")) != normalize_history(sw["policy"]):
            policy_note = f"徽标 {rules.get('stamp_history')} 与切换时 {sw['policy']} 不一致"
        if normalize_follow(rules.get("stamp_follow", "")) != normalize_follow(sw["new_follow"]):
            policy_note = (policy_note or "") + f"；跟随已回到 {rules.get('stamp_follow')}"
        views["说明"] = policy_note
    else:
        views["对齐"] = None
        views["未对齐"] = []
        views["说明"] = "已被后续改跟随接替，样例为当前读数"
    return views


def audit_payload(conn, sample_n: int = 2) -> dict:
    rules = current_rules(conn)
    open_ids = open_ticket_ids(conn)
    annotated = annotate_rows(conn, rules, open_ids)
    unaligned = [r for r in annotated if r["对不上"]]
    unaligned_items = []
    for r in unaligned:
        issues = row_issues(r, rules, open_ids)
        unaligned_items.append(
            {
                "戳": r["id"],
                "设备": r.get("device_id"),
                "单": r.get("ticket_id"),
                "类": issues,
                "落库": r["stamp_ms"],
                "应得": r["按钟规应得"],
                "原值": r.get("original_stamp_ms"),
                "跟随": r["follow"],
                "钟规跟随": rules.get("stamp_follow"),
            }
        )
    fs = _fs_item(unaligned[0], rules) if unaligned else None

    switches = [dict(r) for r in conn.execute("SELECT * FROM follow_switches ORDER BY id DESC LIMIT 10").fetchall()]
    switch_views = [
        _switch_view(conn, sw, rules, annotated, current=(i == 0)) for i, sw in enumerate(switches)
    ]
    rewritten = [
        {**{k: r.get(k) for k in ("id", "device_id", "ticket_id", "stamp_ms", "follow",
                                  "original_stamp_ms", "old_clock_ms", "new_clock_ms",
                                  "rewrite_count", "rewritten_at")}}
        for r in annotated
        if int(r.get("rewrite_count") or 0) > 0
        or int(r["stamp_ms"]) != int(r.get("original_stamp_ms") or r["stamp_ms"])
    ]
    mark = marker(conn, rules, unaligned)
    return {
        "钟规": rules,
        "跟随标记": mark,
        "上一笔切换": switch_views[0] if switch_views else None,
        "切换记录": switch_views,
        "未对齐": unaligned_items,
        "FS-23": fs,
        "历史样例": _sample_rows(conn, latest_switch(conn), annotated, sample_n),
        "已改写行": rewritten,
        "已重算齐": bool(mark["已切换"] and not unaligned),
    }


def record_switch(conn, plan, snapshot: list[dict], rewritten_ids: list[int]) -> int:
    """在改跟随的同一事务里落一条切换事件；事务回滚则事件也不存在。"""
    cur = conn.execute(
        """
        INSERT INTO follow_switches
          (old_follow, new_follow, policy, started_at, snapshot,
           rewritten_ids, in_flight_ticket_ids)
        VALUES (?,?,?,?,?,?,?)
        """,
        (
            plan.old_follow,
            plan.new_follow,
            plan.policy,
            plan.at,
            _dump(snapshot),
            _dump(rewritten_ids),
            _dump(plan.in_flight_ticket_ids),
        ),
    )
    return cur.lastrowid


def snapshot_open_window(conn) -> list[dict]:
    """切换落库后的全量历史读数（不止在途单窗），供日后逐笔对照「被偷改」."""
    rows = conn.execute(
        """
        SELECT id, device_id, ticket_id, follow, stamp_ms,
               original_stamp_ms, old_clock_ms, new_clock_ms
        FROM write_stamps
        ORDER BY id
        """
    ).fetchall()
    return [dict(r) for r in rows]
