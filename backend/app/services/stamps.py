"""钟规跟随切换与历史戳回刷。

口径（mutually exclusive，由 clock_rules.stamp_history 决定）：
- 只向后（POLICY_FORWARD）：改跟随只约束之后新写的戳，已落库 stamp_ms 一律冻结。
- 回刷（POLICY_BACKFILL）：改跟随在同一事务里把「本单窗内」已落库戳按新跟随回刷。

本单窗 = 该设备当前在途校时单；改跟随只回刷这些单号下的戳，
已收口/已回滚单、无单戳、他设备戳都不动。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.services.common import (
    FOLLOW_NEW,
    FOLLOW_OLD,
    POLICY_BACKFILL,
    POLICY_FORWARD,
    normalize_follow,
    normalize_history,
    now_iso,
    stamp_value,
)


class FollowChangeError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass
class FollowChangePlan:
    """改跟随前的预演结果，供调用方决定是否落库，也供测试断言。"""
    old_follow: str
    new_follow: str
    policy: str
    at: str = ""
    in_flight_ticket_ids: list[int] = field(default_factory=list)
    affected_stamp_ids: list[int] = field(default_factory=list)
    changes: list[dict] = field(default_factory=list)

    @property
    def rewrites_history(self) -> bool:
        return bool(self.changes)


def open_ticket_ids(conn) -> list[int]:
    rows = conn.execute(
        "SELECT id FROM sync_tickets WHERE status='在途' ORDER BY id"
    ).fetchall()
    return [r["id"] for r in rows]


def stamps_in_open_windows(conn) -> list[dict]:
    """所有落在「当前在途单窗」内的戳（按单号归属，不按设备猜）。"""
    rows = conn.execute(
        """
        SELECT s.* FROM write_stamps s
        JOIN sync_tickets t ON t.id = s.ticket_id
        WHERE t.status = '在途'
        ORDER BY s.id
        """
    ).fetchall()
    return [dict(r) for r in rows]


def _target_clock(conn, row: dict) -> int | None:
    """某一戳在「跟新钟」下应取的目标钟；无单窗返回 None。"""
    tid = row.get("ticket_id")
    if not tid:
        return None
    t = conn.execute("SELECT target_ms FROM sync_tickets WHERE id=?", (tid,)).fetchone()
    return int(t["target_ms"]) if t else None


def preview_follow_change(conn, new_follow: str) -> FollowChangePlan:
    rules = conn.execute("SELECT * FROM clock_rules WHERE id=1").fetchone()
    if not rules:
        raise FollowChangeError(404, "钟规不存在")
    new_follow = normalize_follow(new_follow)
    if new_follow not in (FOLLOW_NEW, FOLLOW_OLD):
        raise FollowChangeError(400, "stamp_follow 只能是 跟新钟 或 跟旧钟")
    old_follow = rules["stamp_follow"]
    policy = normalize_history(rules["stamp_history"])
    plan = FollowChangePlan(
        old_follow=old_follow,
        new_follow=new_follow,
        policy=policy,
        at=now_iso(),
        in_flight_ticket_ids=open_ticket_ids(conn),
    )
    if policy != POLICY_BACKFILL or new_follow == old_follow:
        return plan
    for row in stamps_in_open_windows(conn):
        old_v = row["old_clock_ms"]
        new_v = row["new_clock_ms"]
        next_value = stamp_value(new_follow, old_v, new_v)
        plan.affected_stamp_ids.append(row["id"])
        if next_value != row["stamp_ms"]:
            plan.changes.append(
                {
                    "id": row["id"],
                    "ticket_id": row["ticket_id"],
                    "device_id": row["device_id"],
                    "before": row["stamp_ms"],
                    "after": next_value,
                    "follow_before": row["follow"],
                    "follow_after": new_follow,
                }
            )
    return plan


def apply_follow_change(conn, new_follow: str) -> tuple[dict, FollowChangePlan]:
    """在调用方的 db() 事务内执行；任何异常由外层整事务回滚，回到改规前。"""
    from app.services import follow_audit

    plan = preview_follow_change(conn, new_follow)
    rules = conn.execute("SELECT * FROM clock_rules WHERE id=1").fetchone()
    if normalize_history(rules["stamp_history"]) not in (POLICY_FORWARD, POLICY_BACKFILL):
        raise FollowChangeError(400, "stamp_history 只能是 只向后 或 回刷")

    rewritten_ids: list[int] = []
    relabeled_ids: list[int] = []
    if plan.policy == POLICY_BACKFILL and plan.new_follow != plan.old_follow:
        ts = now_iso()
        for change in plan.changes:
            conn.execute(
                """
                UPDATE write_stamps
                SET stamp_ms=?, follow=?, rewritten_at=?,
                    rewrite_count=COALESCE(rewrite_count,0)+1
                WHERE id=?
                """,
                (change["after"], plan.new_follow, ts, change["id"]),
            )
            rewritten_ids.append(change["id"])
            conn.execute(
                "INSERT INTO align_bucket(kind, ref_id, projection, at) VALUES (?,?,?,?)",
                (
                    "回刷戳",
                    change["id"],
                    f"单{change['ticket_id']}/{plan.old_follow}->{plan.new_follow}/{change['before']}->{change['after']}",
                    ts,
                ),
            )
        # 数值没跳但 follow 仍是旧口径的行（旧钟/新钟恰好相等时会这样）也要换标签，
        # 否则读侧会把它们判成「口径滞后」，切换标记永远挂不上。
        for row in stamps_in_open_windows(conn):
            if row["id"] in rewritten_ids:
                continue
            if normalize_follow(row["follow"]) == plan.new_follow:
                continue
            conn.execute(
                """
                UPDATE write_stamps
                SET follow=?, rewritten_at=?,
                    rewrite_count=COALESCE(rewrite_count,0)+1
                WHERE id=?
                """,
                (plan.new_follow, ts, row["id"]),
            )
            relabeled_ids.append(row["id"])

    conn.execute(
        "UPDATE clock_rules SET stamp_follow=? WHERE id=1",
        (plan.new_follow,),
    )
    if plan.policy == POLICY_BACKFILL and plan.changes:
        conn.execute(
            "INSERT INTO align_bucket(kind, ref_id, projection, at) VALUES (?,?,?,?)",
            (
                "改跟随",
                1,
                f"{plan.old_follow}->{plan.new_follow}/{plan.policy}/回刷{len(plan.changes)}笔",
                now_iso(),
            ),
        )
    if plan.new_follow != plan.old_follow:
        # 切换事件与「切换后应有的历史读数」一起落库，供审计逐笔对照。
        follow_audit.record_switch(
            conn, plan, follow_audit.snapshot_open_window(conn), rewritten_ids + relabeled_ids
        )
    updated = dict(conn.execute("SELECT * FROM clock_rules WHERE id=1").fetchone())
    return updated, plan


def attach_ticket_stamp(conn, device_id: int, payload: str) -> dict:
    """写一笔新戳：跟随口径以「当前事务内读到的钟规」为准，与改跟随互斥。"""
    d = conn.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    if not d:
        raise FollowChangeError(404, "设备不存在")
    rules = conn.execute("SELECT * FROM clock_rules WHERE id=1").fetchone()
    follow = normalize_follow(rules["stamp_follow"])
    ticket = conn.execute(
        "SELECT * FROM sync_tickets WHERE device_id=? AND status='在途' ORDER BY id DESC LIMIT 1",
        (device_id,),
    ).fetchone()
    old_clock = int(d["local_ms"])
    new_clock = int(ticket["target_ms"]) if ticket else None
    stamp_ms = stamp_value(follow, old_clock, new_clock)
    cur = conn.execute(
        """
        INSERT INTO write_stamps
          (device_id, ticket_id, stamp_ms, follow, at, payload,
           original_stamp_ms, old_clock_ms, new_clock_ms, rewrite_count)
        VALUES (?,?,?,?,?,?,?,?,?,0)
        """,
        (
            device_id,
            ticket["id"] if ticket else None,
            stamp_ms,
            follow,
            now_iso(),
            payload,
            stamp_ms,
            old_clock,
            new_clock,
        ),
    )
    return dict(conn.execute("SELECT * FROM write_stamps WHERE id=?", (cur.lastrowid,)).fetchone())


def reconcile_projection(conn) -> list[str]:
    """读侧复核：落库 stamp_ms 必须等于按当前 follow 从快照算出的值。"""
    problems: list[str] = []
    for row in conn.execute("SELECT * FROM write_stamps ORDER BY id").fetchall():
        expect = stamp_value(row["follow"], row["old_clock_ms"], row["new_clock_ms"])
        if int(row["stamp_ms"]) != expect:
            problems.append(
                f"戳#{row['id']} 落库{row['stamp_ms']} != 按{row['follow']}应得{expect}"
            )
    return problems
