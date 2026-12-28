"""Compare synthetic TS transitions with the Python application, offline."""

import json
import sys

from daybites.web.journal import mutate, summarize_month


def normalize(state):
    # Generated UUIDs and creation times differ. Keep group membership and order.
    groups = {}
    for item in state["entries"]:
        item.pop("createdAt")
        item.pop("id")
        item["groupId"] = groups.setdefault(item["groupId"], len(groups))
    for product in state["products"] + state["suggestions"]:
        product.pop("id")
    return state


count = 0
failures = []
for line in sys.stdin:
    case = json.loads(line)
    state = case["before"]
    command = case["command"]
    mutate(state, command)
    if summarize_month(case["month"]["month"], state["entries"]) != case["month"]:
        failures.append((count + 1, command["kind"], "calendar"))
    actual = normalize(state)
    expected = normalize(case["after"])
    count += 1
    for k in actual.keys() | expected.keys():
        if actual.get(k) != expected.get(k):
            failures.append((count, command["kind"], k, actual.get(k), expected.get(k)))
if failures or count != 23:
    for failure in failures:
        print(failure)
    raise SystemExit(f"{len(failures)} differences across {count} cases")
print(f"{count} ledger transitions match")
