"""交付二：偷改历史之后，跟随完成标记会不会重新挂上。

标记是「算出来的」：切换时留快照，之后逐笔对照；对不上就不能挂。
"""
from conftest import (
    align_view,
    audit,
    marker,
    open_ticket,
    set_follow,
    set_policy,
    stamps,
    tamper_stamp_ms,
    ticket_detail,
    write_stamp,
)


def _complete_switch(client):
    """回刷臂下把标记真正挂上，返回 (切换前的两笔戳, 原值)."""
    t = open_ticket(client)
    ids = [write_stamp(client)["id"] for _ in range(2)]
    original = t["target_ms"]
    set_policy(client, "回刷")
    receipt = set_follow(client, "跟旧钟").json()
    assert receipt["跟随标记"]["状态"] == "已完成", receipt["跟随标记"]
    return t, ids, original


def test_tamper_after_completion_takes_marker_down(client):
    """切换完成后有人偷改一笔历史：标记必须撤下，FS-23 点名那一笔。"""
    t, ids, original = _complete_switch(client)
    assert marker(client)["已切换"] is True

    tamper_stamp_ms(ids[1], original + 777)

    mark = marker(client)
    assert mark["已切换"] is False
    assert mark["状态"] == "未对齐"
    joined = " ".join(mark["原因"])
    assert f"戳#{ids[1]}" in joined
    assert "切换后历史被改" in joined
    assert f"FS-23 戳#{ids[1]}" in joined

    # 四个入口都能看出 FS-23
    assert audit(client)["FS-23"]["戳"] == ids[1]
    assert align_view(client)["FS-23"]["戳"] == ids[1]
    review = client.get("/api/写戳/复核").json()
    assert review["FS-23"]["戳"] == ids[1]
    ticket = ticket_detail(client, t["id"])
    assert ticket["FS-23"]["戳"] == ids[1]

    # 纯值篡改也会被判「口径不自洽」，不只看开关
    assert "自洽" in audit(client)["FS-23"]["问题"]


def test_tamper_reverting_redraws_marker(client):
    """把偷改值改回去：标记重新挂上。"""
    t, ids, original = _complete_switch(client)
    tamper_stamp_ms(ids[1], original + 777)
    assert marker(client)["已切换"] is False
    tamper_stamp_ms(ids[1], 1000)  # 改回回刷后的正常值
    assert marker(client)["已切换"] is True
    assert audit(client)["FS-23"] is None


def test_tamper_follow_label_also_detected(client):
    """偷改的只是 follow 标签（值没动）：快照对不上，标记也不能挂。"""
    from app.db import db

    t, ids, original = _complete_switch(client)
    with db() as conn:
        conn.execute("UPDATE write_stamps SET follow='跟新钟' WHERE id=?", (ids[0],))
    mark = marker(client)
    assert mark["已切换"] is False
    assert "切换后历史被改" in " ".join(mark["原因"])


def test_no_fake_success_after_tamper(client):
    """偷改后，任何读面都不得回「成功/已重算齐」来粉饰。"""
    t, ids, original = _complete_switch(client)
    tamper_stamp_ms(ids[0], -5)
    align = align_view(client)
    assert align["已重算齐"] is False
    assert align["未对齐"]
    assert audit(client)["已重算齐"] is False
    assert client.get("/api/钟规").json()["跟随标记"]["状态"] != "已完成"
    # 新写戳入口回执也不宣称切完了
    fresh = write_stamp(client)
    assert fresh["跟随标记"]["已切换"] is False
    assert fresh["FS-23"]["戳"] == ids[0]
