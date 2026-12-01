"""交付一：历史戳与策略是否一致。

操作顺序照用户要求：先拿跟随回执对策略，再抽历史戳行和对读历史格，
最后写一笔新戳，看它吃的是哪套口径。
"""
from conftest import (
    align_view,
    audit,
    marker,
    open_ticket,
    set_follow,
    set_policy,
    stamps,
    ticket_detail,
    write_stamp,
)


def test_receipt_policy_and_history_rows_agree_forward(client):
    """只向后：回执口径、历史行、对读格、新戳入口四处口径同一。"""
    t = open_ticket(client)
    target = t["target_ms"]
    ids = [write_stamp(client)["id"] for _ in range(2)]
    before = {i: stamps(client)[i]["stamp_ms"] for i in ids}
    assert all(v == target for v in before.values())

    receipt = set_follow(client, "跟旧钟").json()
    # 1) 先拿跟随回执对策略
    assert receipt["stamp_follow"] == "跟旧钟"
    assert receipt["改跟随"]["口径"] == "只向后"
    assert receipt["改跟随"]["回刷笔数"] == 0
    assert receipt["改跟随"]["旧"] == "跟新钟"
    assert receipt["改跟随"]["新"] == "跟旧钟"
    assert receipt["跟随标记"]["已切换"] is True, receipt["跟随标记"]

    # 2) 再抽历史戳行（至少两行）与对读历史格；原值一并带上
    rows = stamps(client)
    for i in ids:
        assert rows[i]["stamp_ms"] == before[i]  # 只向后冻结
        assert rows[i]["original_stamp_ms"] == before[i]  # 改写前原值
        assert rows[i]["follow"] == "跟新钟"
    assert rows[i]["对不上"] is False

    aligned = align_view(client)
    align_rows = {s["id"]: s for s in aligned["写戳"]}
    for i in ids:
        assert align_rows[i]["stamp_ms"] == before[i]
        assert align_rows[i]["original_stamp_ms"] == before[i]
    assert aligned["未对齐"] == []
    assert aligned["不自洽"] == []
    assert aligned["已重算齐"] is True

    # 校时单详情与历史行同读数
    detail = ticket_detail(client, t["id"])
    assert detail["跟随"] == "跟旧钟" and detail["历史口径"] == "只向后"
    assert detail["戳数"] == 2
    assert [s["stamp_ms"] for s in detail["戳"]] == [before[i] for i in ids]

    # 3) 最后写一笔新戳，吃的是切换后的口径
    fresh = write_stamp(client)
    assert fresh["follow"] == "跟旧钟"
    assert fresh["钟规跟随"] == "跟旧钟"
    assert fresh["stamp_ms"] == 1000
    assert fresh["跟随标记"]["已切换"] is True
    # 历史两行一笔没动
    assert stamps(client)[ids[0]]["stamp_ms"] == before[ids[0]]


def test_backfill_receipt_history_and_read_side_agree(client):
    """回刷：历史行同批跳到新口径，原值保留；对读与新戳同口径。"""
    t = open_ticket(client)
    target = t["target_ms"]
    ids = [write_stamp(client)["id"] for _ in range(2)]
    set_policy(client, "回刷")
    receipt = set_follow(client, "跟旧钟").json()
    assert receipt["改跟随"]["口径"] == "回刷"
    assert receipt["改跟随"]["回刷笔数"] == 2
    assert receipt["跟随标记"]["状态"] == "已完成"

    rows = stamps(client)
    for i in ids:
        assert rows[i]["stamp_ms"] == 1000
        assert rows[i]["original_stamp_ms"] == target  # 改写前原值可核
        assert rows[i]["rewrite_count"] == 1
        assert rows[i]["follow"] == "跟旧钟"

    aligned = align_view(client)
    for s in aligned["写戳"]:
        if s["id"] in ids:
            assert s["stamp_ms"] == 1000 and s["original_stamp_ms"] == target
    assert aligned["不自洽"] == []
    assert aligned["未对齐"] == []
    assert aligned["已重算齐"] is True

    detail = ticket_detail(client, t["id"])
    assert [s["stamp_ms"] for s in detail["戳"]] == [1000, 1000]
    assert detail["已重算齐"] is True
    assert detail["未对齐"] == []

    fresh = write_stamp(client)
    assert fresh["follow"] == "跟旧钟" and fresh["stamp_ms"] == 1000


def test_audit_switch_row_samples_match_policy_or_show_gaps(client):
    """跟随审计里切换行：历史样例要么与策略对得上，要么未对齐项摊在旁边。"""
    t = open_ticket(client)
    ids = [write_stamp(client)["id"] for _ in range(2)]
    set_policy(client, "回刷")
    receipt = set_follow(client, "跟旧钟").json()
    switch_id = receipt["改跟随"]["切换"]
    payload = audit(client)
    assert payload["上一笔切换"]["切换"] == switch_id
    assert payload["上一笔切换"]["对齐"] is True
    assert payload["上一笔切换"]["新跟随"] == "跟旧钟"
    assert len(payload["上一笔切换"]["历史样例"]) >= 2
    for sample in payload["上一笔切换"]["历史样例"]:
        assert sample["follow"] == "跟旧钟"
        assert sample["stamp_ms"] == 1000
        assert sample["original_stamp_ms"] == t["target_ms"]
    assert payload["FS-23"] is None
    assert payload["已重算齐"] is True

    # 抽两行核对改写后的值与原值
    assert payload["已改写行"] and {r["id"] for r in payload["已改写行"]} >= set(ids)


def test_each_read_surface_opens_independently(client, tmp_path):
    """策略、历史列表、对读、新戳入口、校时单详情、跟随审计各自能打开。"""
    open_ticket(client)
    write_stamp(client)
    for path in ("/api/钟规", "/api/写戳", "/api/对读", "/api/跟随审计",
                 "/api/写戳/复核", "/api/校时单", "/api/校时单/1"):
        r = client.get(path)
        assert r.status_code == 200, (path, r.text[:200])
