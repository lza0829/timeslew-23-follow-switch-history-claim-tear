import os
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

# 必须在 import app.* 之前钉住独立库，避免污染开发库。
_TMP = tempfile.mkdtemp(prefix="timeslew-test-")
os.environ["TIMESLEW_DB"] = str(Path(_TMP) / "test.db")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app as fastapi_app  # noqa: E402
from app.db import db  # noqa: E402


def reset_db() -> None:
    with db() as conn:
        for t in (
            "write_stamps",
            "follow_switches",
            "align_bucket",
            "drift_rows",
            "slew_runs",
            "step_runs",
            "sync_tickets",
            "sources",
            "devices",
            "clock_rules",
        ):
            conn.execute(f"DELETE FROM {t}")
        conn.execute(
            "INSERT INTO devices(id,name,local_ms,drift_ppm,sync_state,note) VALUES (1,'边缘门禁-A',1000,0,'空闲','')"
        )
        conn.execute(
            "INSERT INTO devices(id,name,local_ms,drift_ppm,sync_state,note) VALUES (2,'仓温探针-B',2000,0,'空闲','')"
        )
        conn.execute(
            "INSERT INTO sources(id,name,reachable,offset_ms,weight) VALUES (1,'厂区主源',1,60,10)"
        )
        conn.execute(
            "INSERT INTO clock_rules(id,default_mode,step_threshold_ms,slew_rate_ppm,stamp_follow,stamp_history) "
            "VALUES (1,'缓变',5000,200,'跟新钟','只向后')"
        )


@pytest.fixture()
def client():
    reset_db()
    with TestClient(fastapi_app, raise_server_exceptions=False) as c:
        yield c


# ---- 共用小工具（脚本里显式调用，便于逐句复核） ----

def set_follow(client, follow):
    return client.patch("/api/钟规", json={"stamp_follow": follow})


def set_policy(client, policy):
    return client.patch("/api/钟规", json={"stamp_history": policy})


def open_ticket(client, device_id=1, mode="缓变"):
    r = client.post("/api/校时单", json={"device_id": device_id, "source_id": 1, "mode": mode})
    assert r.status_code == 200, r.text
    return r.json()


def write_stamp(client, device_id=1):
    r = client.post("/api/写戳", json={"device_id": device_id, "payload": "现场事件"})
    assert r.status_code == 200, r.text
    return r.json()


def stamps(client):
    return {s["id"]: s for s in client.get("/api/写戳").json()}


def audit(client):
    return client.get("/api/跟随审计").json()


def marker(client):
    return client.get("/api/钟规").json()["跟随标记"]


def align_view(client):
    return client.get("/api/对读").json()


def ticket_detail(client, tid):
    return client.get(f"/api/校时单/{tid}").json()


def tamper_stamp_ms(stamp_id, value):
    """绕过接口直接改库，模拟「有人偷改历史」。"""
    from app.db import db

    with db() as conn:
        conn.execute("UPDATE write_stamps SET stamp_ms=? WHERE id=?", (value, stamp_id))


def ticket_target(client, tid):
    return next(t["target_ms"] for t in client.get("/api/校时单").json() if t["id"] == tid)
