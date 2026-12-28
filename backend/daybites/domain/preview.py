"""Render a stable diff from two snapshots. No client commands in the projection."""

from collections import defaultdict
from math import floor

from agent_core.contracts import fingerprint

from ..context import MEALS


def day_guards(state, days):
    return {
        day: fingerprint(
            [
                e
                for e in state["entries"]
                if e["day"] == day and e["status"] == "recorded"
            ]
        )
        for day in sorted(days)
    }


def project(row):
    if row is None:
        return None
    return {
        k: row.get(k)
        for k in (
            "day",
            "meal",
            "name",
            "amount",
            "unit",
            "nutrition",
            "note",
            "source",
            "partialSoup",
            "fromLibrary",
        )
    }


def diff(before, after, ids):
    def index(s):
        return {row["id"]: row for row in s["entries"]}

    initial, final = index(before), index(after)
    pairs = [
        {"before": project(initial.get(k)), "after": project(final.get(k))} for k in ids
    ]
    days = {r["day"] for pair in pairs for r in pair.values() if r}
    return pairs, sorted(days)


def describe(row):
    amount = f" {row['amount']:g} {row['unit']}" if row.get("amount") else ""
    return f"{row['day']} {MEALS[row['meal']]} · {row['name']}{amount}"


def change_text(pair):
    a, b = pair["before"], pair["after"]
    if not b:
        return describe(a) + " → 删除"
    if (
        all(a[k] == b[k] for k in ("name", "day", "meal", "unit"))
        and b["amount"]
        and b["amount"] != a["amount"]
    ):
        change = describe(a) + f" → {b['amount']:g} {b['unit']}"
    else:
        change = describe(a) + " → " + describe(b)
    for k, u in (("kcal", "kcal"), ("sodiumMg", "mg 钠")):
        old, new = a["nutrition"].get(k), b["nutrition"].get(k)
        if old != new:
            left = "未知" if old is None else f"{old:g}"
            right = "未知" if new is None else f"{new:g}"
            change += f"（{left} → {right} {u}）"
    return change


def describe_save(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["meal"]].append(row["name"])
    names = "；".join(
        label + " · " + "、".join(groups[k])
        for k, label in MEALS.items()
        if k in groups
    )
    values = [row["nutrition"].get("kcal") for row in rows]
    known = [value for value in values if value is not None]
    energy = "热量未知" if not known else f"{floor(sum(known) + 0.5)} kcal"
    if known and len(values) != len(known):
        energy += "（部分）"
    return f"{rows[0]['day']} {names} · {energy}"
