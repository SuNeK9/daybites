"""Server-owned turns and private, time-bounded pointers to displayed records."""

import json
import time

from ..domain.journal import FIELDS, require, uuid, valid_day
from ..schema import Turn


def prior_refs(db, owner, window, saved):
    if not saved or not saved[-1].id:
        return []
    row = db.execute(
        "SELECT payload FROM agent_evidence WHERE owner=? AND key=? AND expires>unixepoch()",
        (owner, saved[-1].id),
    ).fetchone()
    if not row:
        return []
    data = json.loads(row[0])
    return (
        data["records"] if data["day"] == window and data["kind"] == "receipt" else []
    )


def snapshot(foods):
    def scalar(x):
        if isinstance(x, float):
            return f"{x:g}"
        return str(x) if x is not None else ""

    lines = []
    for food in foods:
        amount = food.get("amount")
        fields = [
            food["name"],
            scalar(amount) + food["unit"] if amount else "",
            *(food["nutrition"].get(k) for k in FIELDS),
            food.get("mealHint") or food.get("meal"),
            food.get("note"),
        ]
        lines.append("/".join(map(scalar, fields)))
    return "；".join(lines)[:18000] or None


def put_turn(db, owner, turn, *, expires=None, ignore=False):
    day = turn.day.isoformat()
    tid = uuid(turn.id)
    deadline = (
        min(int(time.time()) + 86400, int(expires))
        if expires
        else int(time.time()) + 86400
    )
    stmt = "INSERT OR IGNORE" if ignore else "INSERT"
    inserted = db.execute(
        stmt + " INTO chat VALUES(?,?,?,?,?)",
        (owner, day, tid, turn.model_dump_json(exclude_none=True), deadline),
    ).rowcount
    if inserted:
        # A retry must not extend the original 24-hour photo lifetime.
        db.execute(
            "UPDATE media SET expires=? WHERE owner=? AND day=? AND id=? AND expires>?",
            (deadline, owner, day, tid, int(time.time())),
        )


def feedback_transcript(db, owner, day, turn_ids):
    """Freeze exactly the displayed turns, independent of the model context limit."""
    day = valid_day(day)
    require(isinstance(turn_ids, str))
    requested = json.loads(turn_ids)
    require(isinstance(requested, list) and requested)
    ids = [uuid(item) for item in requested]
    require(len(ids) == len(set(ids)))
    rows = db.execute(
        "SELECT id,payload FROM chat WHERE owner=? AND day=? AND expires>unixepoch()",
        (owner, day),
    )
    saved = dict(rows)
    require(
        all(key in saved for key in ids),
        "部分对话未同步或已过期，未提交。请稍后重试或到「我的」手动反馈。",
        409,
    )
    lines = [f"【首页对话反馈】{day} · 共 {len(ids)} 轮"]
    for n, key in enumerate(ids, 1):
        turn = json.loads(saved[key])
        fields = {"用户": turn["ask"], "食迹": turn["answer"]}
        if turn.get("photoText"):
            fields["照片解析"] = turn["photoText"]
        if turn.get("snapshot"):
            fields["当时明细"] = turn["snapshot"]
        lines.append(f"第 {n} 轮 " + json.dumps(fields, ensure_ascii=False))
    return "\n".join(lines)


def exchange(
    task, ask, answer, *, foods=(), photo_text=None, turn_id=None, photo_count=0
):
    t = Turn(
        id=turn_id or task.turn,
        day=task.conversation,
        ask=ask[:1200],
        answer=answer[:32000],
        snapshot=snapshot(foods),
        photoText=(photo_text or "")[:2000] or None,
    )
    return {
        **t.model_dump(mode="json", exclude_none=True),
        **({"photoCount": photo_count} if photo_count else {}),
    }


def store_exchange(tx, owner, task, data, *, refs=(), observations=None):
    t = Turn.model_validate({k: v for k, v in data.items() if k in Turn.model_fields})
    put_turn(tx.conn, owner, t, expires=task.expires)
    tx.put(
        "evidence",
        owner,
        t.id,
        {
            "day": task.conversation,
            "turn": task.turn,
            "id": t.id,
            "records": list(refs),
            "kind": task.result["kind"],
            **(observations or {}),
        },
        task=task.id,
        expires=task.expires,
        new=True,
    )
