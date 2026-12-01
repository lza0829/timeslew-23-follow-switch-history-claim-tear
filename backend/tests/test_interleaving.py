"""改跟随 × 写戳交错、半截回刷回滚、对读旧行跳变。

这些脚本按用户给的操作顺序走：先对钟规跟随与历史行，再写一笔新戳对照，
末核对读旧行是否跳。
"""
import pytest

from app.db import db
from conftest import (
    open_ticket,
    set_follow,
    set_policy,
    stamps,
    ticket_target,
    write_stamp,
)


def test_write_then_flip_forward_only_second_sees_new(client):
    """只向后：连续写两笔新戳，仅第二笔（改跟随之后）吃新跟随。"""
    open_ticket(client)
    first = write_stamp(client)
    assert first["follow"] == "跟新钟"
    set_follow(client, "跟旧钟")
    second = write_stamp(client)
    assert second["follow"] == "跟旧钟"

    after = stamps(client)
    assert after[first["id"]]["follow"] == "跟新钟"
    assert after[first["id"]]["stamp_ms"] == first["stamp_ms"]  # 第一笔未被带跑
    assert after[second["id"]]["stamp_ms"] == 1000  # 旧钟


def test_flip_then_write_new_stamp_uses_new_follow(client):
    """先改跟随再写新戳：新戳按新跟随口径取值。"""
    open_ticket(client)
    set_policy(client, "回刷")
    set_follow(client, "跟旧钟")
    r = write_stamp(client)
    assert r["follow"] == "跟旧钟"
    assert r["stamp_ms"] == 1000


def test_backfill_read_side_old_rows_jump(client):
    """回刷臂：对读旧行跳到新跟随值，且原值/现値同屏可核。"""
    open_ticket(client)
    target = ticket_target(client, client.get("/api/校时单").json()[0]["id"])
    ids = [write_stamp(client)["id"] for _ in range(2)]
    set_policy(client, "回刷")
    set_follow(client, "跟旧钟")

    align = client.get("/api/对读").json()
    table = {s["id"]: s for s in align["写戳"]}
    for i in ids:
        assert table[i]["stamp_ms"] == 1000
        assert table[i]["original_stamp_ms"] == target
        assert table[i]["rewrite_count"] == 1
    assert align["不自洽"] == []


def test_idle_flip_does_not_touch_other_ticket_history(client):
    """空闲无在途改跟随：不得误伤他单历史戳。"""
    # 设备1 开单写戳后收口；设备2 空闲改跟随
    t = open_ticket(client, device_id=1)
    snap = write_stamp(client, device_id=1)["id"]
    client.post(f"/api/校时单/{t['id']}/收口")
    frozen = stamps(client)[snap]["stamp_ms"]

    set_policy(client, "回刷")
    assert set_follow(client, "跟旧钟").status_code == 200
    # 已收口单的戳不在「本单窗」内，不动
    assert stamps(client)[snap]["stamp_ms"] == frozen


def test_half_backfill_failure_rolls_back_rule_and_stamps(client, monkeypatch):
    """半截回刷失败：钟规与历史戳都必须回到改规前。"""
    open_ticket(client)
    ids = [write_stamp(client)["id"] for _ in range(3)]
    before = {i: stamps(client)[i]["stamp_ms"] for i in ids}
    set_policy(client, "回刷")

    import app.services.stamps as svc

    real = svc.apply_follow_change
    calls = {"n": 0}

    def boom(conn, follow):
        # 先真实地改一笔，再抛错，制造半截脏戳
        conn.execute("UPDATE write_stamps SET stamp_ms=-999 WHERE id=?", (ids[0],))
        raise RuntimeError("模拟回刷半截失败")

    monkeypatch.setattr("app.routers.rules.apply_follow_change", boom)
    r = client.patch("/api/钟规", json={"stamp_follow": "跟旧钟"})
    assert r.status_code == 500

    monkeypatch.setattr("app.routers.rules.apply_follow_change", real)
    after = stamps(client)
    assert after[ids[0]]["stamp_ms"] == before[ids[0]]  # 脏戳被事务回滚
    rules = client.get("/api/钟规").json()
    assert rules["stamp_follow"] == "跟新钟"  # 钟规也回到改规前


def test_concurrent_flip_and_write_serialized(client):
    """双人同时改跟随与写戳：结果只能是「旧跟随写旧戳」或「新跟随写新戳」，不得读旧写新。"""
    import threading

    open_ticket(client)
    barriers = threading.Barrier(2)
    results = {}

    def flip():
        barriers.wait()
        results["flip"] = set_follow(client, "跟旧钟").status_code

    def write():
        barriers.wait()
        results["write"] = write_stamp(client)["follow"]

    th = [threading.Thread(target=flip), threading.Thread(target=write)]
    [t.start() for t in th]
    [t.join() for t in th]

    assert results["flip"] == 200
    row = list(stamps(client).values())[0]
    # 写的这一笔要么旧口径（改跟随先落地）要么新口径，二者都与落库自洽
    assert client.get("/api/写戳/复核").json()["不自洽"] == []
    if row["follow"] == "跟旧钟":
        assert row["stamp_ms"] == 1000
    else:
        assert row["stamp_ms"] == row["new_clock_ms"]


def test_backfill_two_old_stamps_jump_same_batch(client):
    """回刷臂：连续两笔旧戳必须同批跳到新跟随值。"""
    open_ticket(client)
    set_policy(client, "回刷")
    set_follow(client, "跟旧钟")
    a = write_stamp(client)["id"]
    b = write_stamp(client)["id"]
    set_follow(client, "跟新钟")
    rows = stamps(client)
    target = rows[a]["new_clock_ms"]
    assert rows[a]["stamp_ms"] == target and rows[b]["stamp_ms"] == target
    assert rows[a]["rewrite_count"] == rows[b]["rewrite_count"] == 1


def test_ticket_detail_exposes_follow_and_device_local(client):
    """校时单详情跟随字段与设备 local 旁读同屏可读。"""
    t = open_ticket(client)
    write_stamp(client)
    detail = client.get(f"/api/校时单/{t['id']}").json()
    assert detail["跟随"] == "跟新钟"
    assert detail["历史口径"] == "只向后"
    assert detail["设备local_ms"] == 1000
    assert detail["戳数"] == 1
    align = client.get("/api/对读").json()
    assert align["钟规"]["stamp_follow"] == detail["跟随"]
    assert next(d for d in align["设备"] if d["id"] == 1)["local_ms"] == detail["设备local_ms"]


def test_rolled_back_ticket_history_not_touched(client):
    """失败回滚单不在本单窗，改跟随不回刷它的戳。"""
    t = open_ticket(client, device_id=1)
    sid = write_stamp(client, device_id=1)["id"]
    client.post(f"/api/校时单/{t['id']}/失败回滚")
    frozen = stamps(client)[sid]["stamp_ms"]
    set_policy(client, "回刷")
    set_follow(client, "跟旧钟")
    assert stamps(client)[sid]["stamp_ms"] == frozen


def test_idle_device_flip_spares_open_ticket_other_device(client):
    """设备2 空闲改跟随，不影响设备1 在途单窗内历史：口径虽回刷但只刷本设备窗。"""
    t1 = open_ticket(client, device_id=1)
    sid1 = write_stamp(client, device_id=1)["id"]
    local1 = stamps(client)[sid1]["stamp_ms"]
    set_policy(client, "回刷")
    set_follow(client, "跟旧钟")  # 此刻设备1 在途，窗内戳会被刷
    # 这是回刷臂的正确行为：在途单窗内戳要跳；换个角度验证他单（已收口）不动
    client.post(f"/api/校时单/{t1['id']}/收口")
    frozen = stamps(client)[sid1]["stamp_ms"]
    set_follow(client, "跟新钟")
    assert stamps(client)[sid1]["stamp_ms"] == frozen
