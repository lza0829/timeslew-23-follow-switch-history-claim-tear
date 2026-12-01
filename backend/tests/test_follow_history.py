"""改跟随 × 历史戳：两臂分叉、交错、半截回滚、对读跳变的验收脚本。

核心不变项（同一夹具：在途单窗内先写几笔戳，再改跟随）：
- 只向后臂：历史 stamp_ms 必须一笔不变。
- 回刷臂  ：历史 stamp_ms 必须变成新跟随口径同批跳值。
两臂业务结论相反，不能混用。
"""
from conftest import (
    open_ticket,
    set_follow,
    set_policy,
    stamps,
    ticket_target,
    write_stamp,
)


def test_forward_policy_freezes_history(client):
    """只向后：先写 3 笔戳，改跟随，历史 stamp_ms 全冻结。"""
    tid = (t := open_ticket(client))["id"]
    target = t["target_ms"]
    first = write_stamp(client)["stamp_ms"]
    second = write_stamp(client)["stamp_ms"]
    third = write_stamp(client)["stamp_ms"]
    before = stamps(client)

    r = set_follow(client, "跟旧钟")
    assert r.status_code == 200
    body = r.json()
    assert body["改跟随"]["口径"] == "只向后"
    assert body["改跟随"]["回刷笔数"] == 0

    after = stamps(client)
    for sid in before:
        assert after[sid]["stamp_ms"] == before[sid]["stamp_ms"]
        assert after[sid]["rewrite_count"] == 0
    # 三笔都还是跟新钟时写下的目标钟值
    assert {first, second, third} == {target}
    assert all(after[s]["follow"] == "跟新钟" for s in after)


def test_backfill_policy_rewrites_history_in_place(client):
    """回刷：同样是先在途写了 3 笔，改跟随后历史 stamp_ms 同批跳到旧钟口径。"""
    tid = (t := open_ticket(client))["id"]
    target = t["target_ms"]
    local = 1000
    ids = [write_stamp(client)["id"] for _ in range(3)]
    before = stamps(client)
    assert all(before[i]["stamp_ms"] == target for i in ids)

    set_policy(client, "回刷")
    r = set_follow(client, "跟旧钟")
    assert r.status_code == 200
    body = r.json()
    assert body["改跟随"]["口径"] == "回刷"
    assert body["改跟随"]["回刷笔数"] == 3

    after = stamps(client)
    for i in ids:
        assert after[i]["stamp_ms"] == local
        assert after[i]["follow"] == "跟旧钟"
        assert after[i]["rewrite_count"] == 1
        assert after[i]["original_stamp_ms"] == target  # 原值可核
    assert target != local  # 两臂结论确实相反


def test_two_arms_diverge_on_same_fixture(client):
    """同一夹具两臂对照：只向后不动历史，回刷同批跳值。"""
    # 臂一：只向后
    open_ticket(client, device_id=1)
    set_follow(client, "跟旧钟")  # 起点无戳
    set_follow(client, "跟新钟")
    a = write_stamp(client, device_id=1)["id"]
    set_follow(client, "跟旧钟")
    arm_forward = stamps(client)[a]["stamp_ms"]

    # 重置，臂二：回刷
    from conftest import reset_db
    reset_db()
    open_ticket(client, device_id=1)
    set_policy(client, "回刷")
    set_follow(client, "跟旧钟")  # 起点无戳
    set_follow(client, "跟新钟")
    b = write_stamp(client, device_id=1)["id"]
    before_b = stamps(client)[b]["stamp_ms"]
    set_follow(client, "跟旧钟")
    arm_backfill = stamps(client)[b]["stamp_ms"]

    assert arm_forward == before_b  # 只向后：不动
    assert arm_backfill != before_b  # 回刷：改了
    assert arm_forward != arm_backfill  # 两臂相反
