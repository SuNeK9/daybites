"""Persist the missing field and resolve a choice against verified records."""

import re
from typing import TypedDict

from ..context import MEALS
from ..domain.journal import recorded
from ..tools import records
from .continuity import Continuation, clarify, reference
from .legacy_followup import keep
from .routing import Missing
from .utterance import (
    GRAMS,
    REPLACE,
    Quantity,
    matched,
    meal_text,
    quantity,
    source_meals,
)


def select_target(pairs, text):
    """Separate an old weight used as an identifier from a new requested amount."""
    label, _, change = text.partition(",")
    weight = GRAMS.match(label)
    if weight and re.fullmatch(
        r"(?:的)?(?:[那这]?一?[份碗盘条笔个道杯]的?)?", label[weight.end() :]
    ):
        selected = [
            pair
            for pair in pairs
            if pair[1]["unit"] == "g" and pair[1]["amount"] == float(weight[1])
        ]
        return selected, change
    return choose(pairs, label), change or label


def choose(pairs, text):
    """Never silently default an invalid selection to the first matching item."""
    text = meal_text(text)
    if re.fullmatch(
        r"(?:就|选|是|要|用|改)?(?:后面|后|最末|最后)(?:的|那|一|一个|那一)*(?:项|个|条|份|笔|道)?",
        text,
    ):
        return pairs[-1:]
    index = re.fullmatch(
        r"(?:就|选|是|要|用|改)?(?:第)?([1-9]\d?|[一二三四五六七八九]|前面|前)(?:的|那|一)*(?:项|个|条|份|笔|道)?",
        text,
    )
    if index:
        token = index[1]
        i = (
            int(token)
            if token.isdigit()
            else (
                1 if token.startswith("前") else "一二三四五六七八九".index(token) + 1
            )
        )
        return pairs[i - 1 : i]
    named = matched([row for _, row in pairs], text)
    if named:
        return [p for p in pairs if p[1] in named]
    return [p for p in pairs if MEALS[p[1]["meal"]] in text]


def ref_for(row, state):
    return reference(recorded(state, row["day"])[row["row"] - 1])


class Question(TypedDict):
    """The only pending edit shape written by the routing policy."""

    field: Missing
    refs: list[dict]
    instruction: str
    quantity: Quantity | None


def question_from(workspace):
    """Normalize legacy task shapes at the boundary, before interpreting any reply."""
    if current := workspace.get("editQuestion"):
        return current
    if pending := workspace.get("amountChoice"):
        refs = pending["refs"]
        q = (
            {"kind": "amount", "value": pending["grams"]}
            if pending.get("grams")
            else None
        )
    elif targets := workspace.get("halfTargets"):
        refs, q = targets, {"kind": "fraction", "value": 0.5}
    elif workspace.get("chooseTarget"):
        refs, q = workspace["targets"], quantity(workspace.get("quantity") or "")
    else:
        return None
    return Question(
        field="target" if len(refs) > 1 else "amount",
        refs=refs,
        quantity=q,
        instruction="",
    )


def ask_for(field: Missing, pairs, q=None, instruction="", *, route):
    if not pairs or len(pairs) > 12:
        return Continuation(result=keep("请说一下要调整的餐次和食物，账本未变。"))
    refs = [ref for ref, _ in pairs]
    pending = Question(
        field=field, refs=refs, quantity=q, instruction=instruction[:1200]
    )
    if route:
        route.stats["missing"] = field
        waiting = {"editQuestion": pending}
    elif q and q["kind"] == "fraction":
        waiting = {"halfTargets": refs}
    elif q and q["kind"] == "subtract":
        waiting = {"chooseTarget": True, "targets": refs, "quantity": instruction}
    else:
        waiting = {"amountChoice": {"refs": refs, "grams": q["value"] if q else None}}
    return Continuation(path="clarify").ask(question_prompt(field, pairs), **waiting)


def question_prompt(field, pairs):
    if field == "scope":
        return "草稿和已入账记录都有这道菜。想调整草稿，还是已入账的那一份？"
    if len(pairs) > 1:
        return clarify(pairs) + "可回复序号、原份量、菜名或餐次。"
    row = pairs[0][1]
    label = MEALS[row["meal"]] + "的" + row["name"]
    if field == "target":
        return f"你指的是{label}吗？请回复菜名或序号 1，账本未变。"
    if field == "total":
        return f"{label}的配料已经算在原来的总重里吗？也可以直接说这道菜的总重。"
    if row["unit"] != "g" or not row["amount"]:
        return f"{label}按{row['unit']}记录，请说明要怎么调整。"
    return f"{label}当前是 {row['amount']:g} 克。想改成多少克，还是要改别的内容？"


def missing_field(route, result):
    """The model may name a slot, but only real alternatives justify a choice."""
    slot = result.pop("missing", None)
    reply = result.get("reply", "")
    if not slot and not re.search(r"[？?]|多少克|哪[项份一道]", reply):
        return None
    if len(route.candidates) > 1:
        return "target"
    if route.answering == "total" or REPLACE.search(route.instruction or route.text):
        return "total"
    if slot in ("target", "amount", "total"):
        return slot
    if route.correction and re.search("多少克|实际吃|份量|重量", reply):
        return "amount"
    return None


def remember_question(route, result, state, ctx, execution):
    if route.readonly or route.draft or result.get("action") != "keep":
        return
    missing = missing_field(route, result)
    if not route.candidates:
        if route.rejected != "unresolved_target" and missing != "target":
            return
        # A model-supplied row is a suggestion, never an automatic match for
        # a nickname. Ask from the user's actual meal and retain the amount.
        labels = source_meals(route.text)
        options = [
            r for r in records(ctx, route.days[0]) if not labels or r["meal"] in labels
        ]
        pairs = [(ref_for(row, state), row) for row in options]
        follow = ask_for("target", pairs, quantity(route.text), route.text, route=route)
        execution.waiting.update(follow.waiting)
        result["reply"] = follow.result["reply"]
        return
    if missing:
        route.stats["missing"] = missing
        execution.waiting["editQuestion"] = Question(
            field=missing,
            refs=[ref_for(row, state) for row in route.candidates[:12]],
            quantity=quantity(route.text) if missing == "target" else None,
            instruction=(route.instruction or route.text)[:1200],
        )
