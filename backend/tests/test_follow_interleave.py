"""交付三：切换与写戳交错。

- 切换和一笔新戳撞在一起：终态要么「旧跟随写旧戳」要么「新跟随写新戳」，不读旧写新。
- 写到一半撤了（失败回滚）：策略回到切换前，脏戳不留，标记不挂。
- 半截回刷：钟规连同历史一起回滚，切换事件也不落库。
"""
import threading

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


def test_flip_and_write_serialized_no_crossed_policy(client):
    """切换与写戳并发：落库的戳与回执口径必须与钟规终态自洽。"""
    open_ticket(client)
    barriers = threading.Barrier(2)
    results = {}

    def flip():
        barriers.wait()
        results["flip"] = set_follow(client, "跟旧钟").status_code

    def write_only():
        barriers.wait()
        results["write"] = write_stamp(client)

    th = [threading.Thread(target=flip), threading.Thread(target=write_only)]
    [t.start() for t in th]
    [t.join() for t in th]

    assert results["flip"] == 200
    row = results["write"]
    # 回执自带写这一笔时吃到的钟规口径，二者必须一致
    assert row["follow"] == row["钟规跟随"]
    rules_follow = client.get("/api/钟规").json()["stamp_follow"]
    if row["follow"] == "跟旧钟":
        assert row["stamp_ms"] == 1000
    else:
        assert row["stamp_ms"] == row["new_clock_ms"]
    # 读侧不得出现「读旧规则写新戳」的不自洽
    assert client.get("/api/写戳/复核").json()["不自洽"] == []
    stored = stamps(client)[row["id"]]
    assert stored["stamp_ms"] == row["stamp_ms"]
    assert stored["follow"] == row["follow"]


def test_new_stamp_after_switch_uses_new_policy(client):
    """切换后立刻写新戳：吃切换后的口径，不吃切换前的旧口径。"""
    open_ticket(client)
    set_policy(client, "回刷")
    set_follow(client, "跟旧钟")
    fresh = write_stamp(client)
    assert fresh["follow"] == "跟旧钟"
    assert fresh["stamp_ms"] == 1000
    assert fresh["new_clock_ms"] == client.get("/api/校时单/1").json()["target_ms"]


def test_half_switch_rolls_back_policy_and_history(client, monkeypatch):
    """写到一半撤了：策略回到切换前的水位，历史戳不留半截。"""
    t = open_ticket(client)
    ids = [write_stamp(client)["id"] for _ in range(3)]
    before = {i: stamps(client)[i]["stamp_ms"] for i in ids}
    set_policy(client, "回刷")
    before_follow = client.get("/api/钟规").json()["stamp_follow"]
    before_switches = audit(client)["切换记录"]
    assert before_switches == []

    import app.services.stamps as svc

    def boom(conn, follow):
        # 真改一笔再抛错，模拟「切换写到一半」
        conn.execute("UPDATE write_stamps SET stamp_ms=-999 WHERE id=?", (ids[0],))
        raise RuntimeError("模拟切换半截失败")

    monkeypatch.setattr("app.routers.rules.apply_follow_change", boom)
    r = client.patch("/api/钟规", json={"stamp_follow": "跟旧钟"})
    assert r.status_code == 500

    monkeypatch.setattr("app.routers.rules.apply_follow_change", svc.apply_follow_change)
    after = stamps(client)
    for i in ids:
        assert after[i]["stamp_ms"] == before[i]  # 脏戳被整事务回滚
    rules = client.get("/api/钟规").json()
    assert rules["stamp_follow"] == before_follow  # 策略回到切换前
    assert audit(client)["切换记录"] == []  # 切换事件也没落库
    assert marker(client)["已切换"] is False  # 不挂完成标记

    # 收回之后重新切一次，标记能正常挂上
    receipt = set_follow(client, "跟旧钟").json()
    assert receipt["跟随标记"]["已切换"] is True
    assert align_view(client)["已重算齐"] is True


def test_unaligned_blocks_claim_of_recompute(client):
    """未对齐项还在时，对读格/校时单详情不得自称已重算齐。"""
    from conftest import tamper_stamp_ms

    t = open_ticket(client)
    sid = write_stamp(client)["id"]
    set_policy(client, "回刷")
    set_follow(client, "跟旧钟")
    assert align_view(client)["已重算齐"] is True

    tamper_stamp_ms(sid, 424242)
    assert align_view(client)["已重算齐"] is False
    assert align_view(client)["未对齐"][0]["戳"] == sid
    detail = ticket_detail(client, t["id"])
    assert detail["已重算齐"] is False
    assert detail["未对齐"][0]["戳"] == sid
    assert audit(client)["已重算齐"] is False


def test_switch_event_and_sampled_history_are_same_stamps(client):
    """切换事件里点到的戳，和审计/对读抽到的历史行是同一批。"""
    open_ticket(client)
    ids = [write_stamp(client)["id"] for _ in range(2)]
    set_policy(client, "回刷")
    receipt = set_follow(client, "跟旧钟").json()
    switch_id = receipt["改跟随"]["切换"]
    payload = audit(client)
    current = next(s for s in payload["切换记录"] if s["当前"])
    assert current["切换"] == switch_id
    assert set(current["改写戳"]) == set(ids)
    sampled = {r["id"] for r in payload["历史样例"]}
    assert sampled <= set(ids) and len(sampled) >= 2
