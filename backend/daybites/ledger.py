"""Apply only a server-held preview, within the caller's SQLite transaction."""

import json
from datetime import date
from uuid import uuid4

from fastapi import HTTPException
from pydantic import Field, StrictBool, StrictInt

from .context import encode
from .schema import Dish, Entry, Input, Meal, Measure, Nutrition, Product
from .tools import fingerprint, key


class Confirm(Input):
    meal: Meal | None = None
    accept: list[StrictInt] = Field(default_factory=list, max_length=40)
    allowDuplicates: StrictBool = False


def add_entries(state, day, foods, options):
    added = []
    for food in foods:
        meal = food["mealHint"] or options.meal
        if not meal:
            raise HTTPException(422, "meal required")
        if not options.allowDuplicates and any(
            e.day == day
            and e.status == "recorded"
            and e.meal == meal
            and key(e.name) == key(food["name"])
            for e in state.entries
        ):
            raise HTTPException(409, "possible duplicate")
        item = Entry(
            id=uuid4().hex,
            day=day,
            status="recorded",
            meal=meal,
            name=food["name"],
            amount=food["amount"],
            unit=food["unit"],
            nutrition=food["nutrition"],
            source=food["source"],
            fromLibrary=food["source"] == "library",
            explicitAmount=food.get("explicitAmount", False),
        )
        state.entries.append(item)
        added.append(item.id)
    return added


def revise(state, preview, options):
    if preview["warnings"] and not options.allowDuplicates:
        raise HTTPException(409, "possible duplicate")
    indexes = {}
    for day, digest in preview["snapshots"].items():
        target = date.fromisoformat(day)
        if fingerprint(state, target) != digest:
            raise HTTPException(409, "ledger changed; generate another preview")
        indexes[day] = [
            i
            for i, e in enumerate(state.entries)
            if e.day == target and e.status == "recorded"
        ]
    deleted = []
    changed = []
    for change in preview["changes"]:
        old, new = change["before"], change["after"]
        index = indexes[old["day"]][old["row"] - 1]
        entry = state.entries[index]
        changed.append(entry.id)
        if new is None:
            deleted.append(index)
            continue
        if new["name"] != entry.name or new["unit"] != entry.unit:
            entry.source = "estimate"
            entry.fromLibrary = entry.official = entry.explicitAmount = False
        elif new["amount"] != entry.amount:
            entry.explicitAmount = True
        entry.day = date.fromisoformat(new["day"])
        entry.meal = new["meal"]
        entry.amount = new["amount"]
        entry.unit = new["unit"]
        entry.name = new["name"]
        entry.nutrition = Nutrition(**{k: new[k] for k in Nutrition.model_fields})
    for index in sorted(deleted, reverse=True):
        state.entries.pop(index)
    return changed


def accept_offers(state, offers, selection):
    if len(set(selection)) != len(selection) or any(
        i < 0 or i >= len(offers) for i in selection
    ):
        raise HTTPException(422, "invalid offer selection")
    for i in selection:
        offer = offers[i]
        kind = offer["kind"]
        if kind == "habit":
            if offer["text"] not in state.habits:
                if len(state.habits) >= 30:
                    raise HTTPException(409, "habit limit")
                state.habits.append(offer["text"])
            continue
        name = offer["name"]
        if kind == "measure":
            state.measures = [m for m in state.measures if key(m.name) != key(name)]
            state.measures.append(
                Measure(name=name, scoops=offer["scoops"], grams=offer["grams"])
            )
        elif kind == "dish":
            if not any(key(d.name) == key(name) for d in state.dishes):
                state.dishes.append(Dish(name=name))
        elif kind == "label":
            if any(key(name) in map(key, [p.name, *p.aliases]) for p in state.products):
                raise HTTPException(409, "product exists")
            state.products.append(
                Product(name=name, basis=offer["basis"], source="label")
            )
        else:
            raise HTTPException(422, "unsupported offer")


def samples(db, owner, state):
    # Resolve final labels from current entries so edits never leave stale labels.
    by_id = {e.id: e.model_dump(mode="json", exclude={"id"}) for e in state.entries}
    result = []
    for row in db.execute("SELECT ids,wording FROM samples WHERE owner=?", (owner,)):
        labels = [by_id[i] for i in json.loads(row["ids"]) if i in by_id]
        if labels:
            result.append(
                {"labels": labels, "inputs": json.loads(row["wording"] or "null")}
            )
    return result


def confirm(db, account, state, turn, options):
    owner = account["owner"]
    nonce = options.model_dump(mode="json")
    if turn["receipt"]:
        previous = json.loads(turn["receipt"])
        if previous["options"] != nonce:
            raise HTTPException(409, "confirmation already consumed")
        return previous
    if turn["status"] != "pending":
        raise HTTPException(409, "turn is not pending")
    result = json.loads(turn["result"])
    action = result["action"]
    ids = []
    if action == "update":
        ids = add_entries(
            state, date.fromisoformat(turn["day"]), result["foods"], options
        )
        if account["epoch"] and account["epoch"] == turn["epoch"]:
            db.execute(
                "INSERT INTO samples VALUES(?,?,?,?)",
                (
                    owner,
                    turn["id"],
                    encode(ids),
                    turn["wording"] if account["wording"] else None,
                ),
            )
    elif action == "revise":
        ids = revise(state, result["preview"], options)
        remaining = {e.id for e in state.entries}
        for row in db.execute(
            "SELECT turn,ids FROM samples WHERE owner=?", (owner,)
        ).fetchall():
            if not remaining.intersection(json.loads(row["ids"])):
                db.execute(
                    "DELETE FROM samples WHERE owner=? AND turn=?", (owner, row["turn"])
                )
    accept_offers(state, result["offers"], options.accept)
    receipt = {"options": nonce, "action": action, "entryIds": ids}
    db.execute(
        "UPDATE accounts SET state=? WHERE owner=?", (state.model_dump_json(), owner)
    )
    db.execute(
        "UPDATE turns SET status='confirmed',receipt=?,wording=NULL WHERE owner=? AND id=?",
        (encode(receipt), owner, turn["id"]),
    )
    return receipt
