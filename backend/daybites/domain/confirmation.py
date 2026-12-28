"""Explicit text can confirm only a visible, unambiguous, low-risk proposal."""

import re

from agent_core.contracts import Fault


def accepts(text, op):
    if not isinstance(text, str):
        return False
    rows = op.display["rows"]
    word = re.sub(r"[\s。！!，,]", "", text)
    if op.display.get("duplicates"):
        return False
    if op.operation == "save":
        return word in (
            "记上",
            "记下",
            "记下来",
            "确认",
            "确定",
            "确认入账",
            "确认记入",
            "保存",
            "好",
            "好的",
        )
    if len(rows) != 1 or not rows[0]["after"]:
        return False
    a, b = rows[0]["before"], rows[0]["after"]
    if (
        any(a[k] != b[k] for k in ("day", "meal", "name", "unit"))
        or a["unit"] != "g"
        or a["amount"] == b["amount"]
    ):
        return False
    change = op.command["revision"]
    if change["op"] not in ("grams", "batch"):
        return False
    return bool(re.fullmatch(r"(?:确认|确定)(?:修改|直接改(?:吧|了)?)?", word))


def check(op, task, text, acknowledge, *, multiple, clock_day):
    if op.display.get("duplicates") and acknowledge != task.proposal:
        raise Fault("duplicate_review")
    if text is not None and (
        multiple or task.conversation != clock_day or not accepts(text, op)
    ):
        raise Fault("explicit_button")
