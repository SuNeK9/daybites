"""One-tap conversation reports must be complete and confined to displayed turns."""

import json
from uuid import uuid4

from daybites.web.storage import today


def turn(client, **values):
    data = {"id": str(uuid4()), "day": today(), "ask": "问题", "answer": "回复"}
    data.update(values)
    client.post("/api/chat-day", json=data).raise_for_status()
    return data["id"]


def report(*ids):
    return {"id": str(uuid4()), "day": today(), "turnIds": json.dumps(ids)}


def test_home_feedback_is_complete_ordered_private_and_retryable(v2):
    c, b, store, _, _, calls = v2
    first = turn(
        c, ask="午饭", answer="已登记", photoText="一盒牛奶", snapshot="牛奶/200mL"
    )
    turn(c, ask="另一设备后来发的")
    turn(c, day="2000-01-01", ask="其他日期")
    turn(b, ask="其他账号")
    ids = [turn(c, ask=f"问{i}", answer=str(i) * 30000) for i in range(5)]
    form = report(first, *reversed(ids))
    c.post("/api/feedback", data=form).raise_for_status()
    with store.transaction() as db:
        db.execute("UPDATE chat SET expires=1")
    # Lost response, followed by a retry after the underlying turns expired.
    c.post("/api/feedback", data=form).raise_for_status()
    with store.connection() as db:
        (row,) = db.execute("SELECT text FROM feedback").fetchall()
        lines = row[0].splitlines()
        assert len(lines) == 7 and "共 6 轮" in lines[0]
        data = [json.loads(line.split(" ", 3)[-1]) for line in lines[1:]]
        assert data[0] == {
            "用户": "午饭",
            "食迹": "已登记",
            "照片解析": "一盒牛奶",
            "当时明细": "牛奶/200mL",
        }
        assert data[1:] == [
            {"用户": f"问{i}", "食迹": str(i) * 30000} for i in reversed(range(5))
        ]
        assert not db.execute("SELECT 1 FROM feedback_images").fetchone()
        assert not db.execute("SELECT 1 FROM usage").fetchone()
    assert not calls


def test_invalid_feedback_never_creates_a_partial_report(v2):
    c, b, store, *_ = v2
    first = turn(c)
    other = turn(b)
    yesterday = turn(c, day="2000-01-01")
    expired = turn(c)
    with store.transaction() as db:
        db.execute("UPDATE chat SET expires=1 WHERE id=?", (expired,))
    for missing in (other, yesterday, expired, str(uuid4())):
        assert c.post("/api/feedback", data=report(first, missing)).status_code == 409
    for data in (
        report(),
        report(first, first),
        report("bad"),
        {**report(first), "text": "hidden"},
        {**report(first), "turnIds": "null"},
    ):
        assert c.post("/api/feedback", data=data).status_code == 400
    assert (
        c.post(
            "/api/feedback",
            data=report(first),
            files={"photo": ("a.jpg", b"x", "image/jpeg")},
        ).status_code
        == 400
    )
    with store.connection() as db:
        assert not db.execute("SELECT 1 FROM feedback").fetchone()
    assert (
        c.post(
            "/api/feedback", data={"id": str(uuid4()), "text": "a" * 2001}
        ).status_code
        == 400
    )
