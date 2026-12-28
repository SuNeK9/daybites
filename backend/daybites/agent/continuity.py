"""Resolve a reply from private, versioned evidence. No assistant prose is parsed."""

import re
from dataclasses import dataclass
from datetime import date

from agent_core.contracts import Fault, fingerprint

from ..context import MEALS, consult
from ..domain.journal import recorded
from ..tools import Session, records


def reference(row):
    return {"id": row["id"], "day": row["day"], "digest": fingerprint(row)}


def stable_rows(refs, state, ctx):
    by_day = {}
    for ref in refs:
        d = ref["day"]
        if d not in by_day:
            by_day[d] = {
                row["id"]: (reference(row), public)
                for row, public in zip(
                    recorded(state, d), records(ctx, date.fromisoformat(d)), strict=True
                )
            }
        found = by_day[d].get(ref["id"])
        if not found or found[0] != ref:
            raise Fault("resource_changed")
        yield found


def bind_edit(state, command, rows):
    """Only a single grams resize can be continued as a quantity correction."""
    if len(rows) != 1 or not rows[0]["after"]:
        return {}
    a, b = rows[0]["before"], rows[0]["after"]
    if (
        any(a[k] != b[k] for k in ("name", "day", "meal", "unit"))
        or a["unit"] != "g"
        or a["amount"] == b["amount"]
    ):
        return {}
    if (
        command["revision"]["op"] not in ("batch", "grams")
        or len(command["entryIds"]) != 1
    ):
        return {}
    old = next(
        e for e in recorded(state, a["day"]) if e["id"] == command["entryIds"][0]
    )
    return {"targets": [reference(old)], "proposedGrams": b["amount"]}


NO_ACTION = re.compile(
    r"如果|假如|假设|不改|不要改|不用改|先不|别改|不记|不用记|别记|不要记|不需要|取消|算了|只算|不想|试算|新的一餐|另外一餐"
)
PREVIEW = re.compile(
    r"(?:需要|好[的啊]?|可以|行|确认|确认直接改|确定|就这样|继续改|那就改吧|直接改吧?|(?:给你|授予你|已开启)(?:修改|改账)?权限|授权给你|同意|你来估|你自己估|你估一下)"
)
QUANTITY = re.compile(
    r"(?:确认|确定)?(?:不过|但是|但|其实|我|一共|这次|刚才|那就|那碗|只|还|直接|请|帮我)*"
    r"(?P<mode>剩下了?|剩余|剩了?|没吃|吃了?|吃下了?|实际吃了?|改为|改到|改成|调整为|调整到|实际)"
    r"(?:是|约|大概|大约)?(?P<grams>\d{1,6}(?:\.\d{1,3})?)(?:克|g)(?:吧|了)?",
    re.IGNORECASE,
)
AMOUNT_ONLY = re.compile(r"(\d{1,6}(?:\.\d{1,3})?)(?:克|g)", re.IGNORECASE)


@dataclass
class Continuation:
    target: dict | None = None
    result: dict | None = None
    waiting: dict | None = None

    def ask(self, message, **fields):
        self.result = {"action": "keep", "reply": message, "foods": []}
        self.waiting = fields
        return self


def clarify(pairs):
    labels = [f"{MEALS[r['meal']]}的{r['name']} {r['amount']:g} g" for _, r in pairs]
    return (
        "要调整哪一份？"
        + "、".join(f"{i}. {s}" for i, s in enumerate(labels, 1))
        + "。"
    )


def half_portion(req, ctx, state, workspace, text):
    """Bind only an explicit half of a named recorded dish, never half a bowl."""
    if req.day != req.windowDay or req.pendingEdit:
        return None
    aliases = {
        "早饭": "早餐",
        "中午": "午餐",
        "午饭": "午餐",
        "晚饭": "晚餐",
        "晚上": "晚餐",
    }
    meal_pattern = "早餐|早饭|午餐|午饭|中午|晚餐|晚饭|晚上|加餐"
    choice = workspace.get("halfTargets")
    if choice and re.fullmatch(
        rf"(?:第?[1-9]\d?(?:个|项|份)?|(?:{meal_pattern})(?:的|那份)?)", text
    ):
        pairs = list(stable_rows(choice, state, ctx))
        if index := re.search(r"\d+", text):
            n = int(index[0]) - 1
            if n >= len(pairs):
                return Continuation().ask(clarify(pairs), halfTargets=choice)
            pairs = pairs[n : n + 1]
        else:
            meal = re.match(meal_pattern, text)[0]
            pairs = [p for p in pairs if MEALS[p[1]["meal"]] == aliases.get(meal, meal)]
            if not pairs:
                return Continuation().ask(
                    clarify(list(stable_rows(choice, state, ctx))), halfTargets=choice
                )
    else:
        match = re.fullmatch(
            rf"(?:今天)?(?P<meal>{meal_pattern})?(?:的)?(?P<dish>.{{2,40}}?)(?:那个菜|那道菜|那份)?(?:我)?只[吃喝]了一半(?:其他(?:都)?吃完了)?",
            text,
        )
        if not match:
            return None
        meal = match["meal"]
        dish = match["dish"]
        pairs = []
        for entry, row in zip(
            recorded(state, req.day.isoformat()), records(ctx, req.day), strict=True
        ):
            if meal and MEALS[row["meal"]] != aliases.get(meal, meal):
                continue
            if dish == row["name"] or (
                dish + "那个菜" in text and row["name"].startswith(dish)
            ):
                pairs.append((reference(entry), row))
        if not pairs:
            return None
    link = Continuation()
    if len(pairs) > 1:
        return link.ask(
            clarify(pairs) + "请回复餐次或序号。", halfTargets=[ref for ref, _ in pairs]
        )
    row = pairs[0][1]
    if row["unit"] != "g" or not row["amount"]:
        return link.ask("这条记录没有可折半的克数，请说明实际吃了多少克。")
    preview = Session(ctx, req.day, True).direct(
        [row["row"]], {"op": "grams", "amount": row["amount"] / 2}, []
    )
    link.result = {
        "action": "revise",
        "foods": [],
        "reply": "按已记克数的一半预览，请核对。",
        "preview": preview,
    }
    return link


def resolve(req, ctx, state, workspace, prior, *, has_image, readonly):
    link = Continuation()
    if (
        readonly
        or req.newMeal
        or req.draft
        or NO_ACTION.search(req.text)
        or consult(req.text)
    ):
        return link
    text = re.sub(r"[\s，,！!。]", "", req.text)
    if not has_image and (half := half_portion(req, ctx, state, workspace, text)):
        return half
    if (
        not has_image
        and not workspace.get("targets")
        and not workspace.get("halfTargets")
        and (question := clarify_amount(req, ctx, state, workspace, prior, text))
    ):
        return question
    refs = workspace.get("targets", [])
    choice = workspace.get("chooseTarget")
    matching = QUANTITY.fullmatch(text)
    redisplay = bool(PREVIEW.fullmatch(text))
    # A user may also send only a weight when a grams preview is already active.
    only = AMOUNT_ONLY.fullmatch(text) if workspace.get("proposedGrams") else None
    if not (has_image or matching or only or choice or redisplay):
        return link
    if not refs and not workspace.get("edit"):
        refs = prior
    if not refs:
        return link
    candidates = [
        (ref, r)
        for ref, r in stable_rows(refs, state, ctx)
        if (req.day.isoformat() == r["day"] or workspace.get("targets"))
        and r["unit"] == "g"
        and r["amount"]
    ]
    if not candidates:
        return link
    if choice and (idx := re.fullmatch(r"(?:第)?([1-9]\d?)(?:个|项|份)?", text)):
        candidates = candidates[int(idx[1]) - 1 : int(idx[1])] or candidates
    else:
        mentions = [k for k, v in MEALS.items() if v in text]
        if mentions:
            candidates = [(ref, r) for ref, r in candidates if r["meal"] in mentions]
        named = [(ref, r) for ref, r in candidates if r["name"] in text]
        candidates = named or candidates
    if len(candidates) != 1:
        if candidates and (matching or choice or re.search("餐后|剩下|吃剩", text)):
            return link.ask(
                clarify(candidates),
                targets=[p[0] for p in candidates],
                chooseTarget=True,
                quantity=text if matching else workspace.get("quantity"),
            )
        return link
    ref, row = candidates[0]
    link.target = row
    old = row["amount"]
    if has_image:
        return link
    if choice and workspace.get("quantity") and not matching:
        matching = QUANTITY.fullmatch(workspace["quantity"])
    if matching:
        amount = float(matching["grams"])
        if matching["mode"].startswith(("剩", "没吃")):
            if not 0 < amount < old:
                return link.ask(
                    f"{row['name']}原记 {old:g} g，请核对剩余的可食份量。",
                    targets=[ref],
                )
            amount = round(old - amount, 3)
    elif only:
        amount = float(only[1])
    elif redisplay and workspace.get("proposedGrams"):
        amount = workspace["proposedGrams"]
    elif choice:
        return link.ask(
            f"{row['name']}原记 {old:g} g，还剩多少或实际吃了多少？", targets=[ref]
        )
    else:
        return link
    if amount == old or not 0 < amount <= 50000:
        return link.ask(
            f"{row['name']}原记 {old:g} g，账本未变。请核对实际吃下的份量。",
            targets=[ref],
        )
    preview = Session(ctx, date.fromisoformat(row["day"]), True).direct(
        [row["row"]], {"op": "grams", "amount": amount}, []
    )
    link.result = {
        "action": "revise",
        "foods": [],
        "reply": "请核对修改。",
        "preview": preview,
    }
    return link


def relocate(ctx, state, refs, *, receipt_id, source, destination, text):
    """A date-only correction refers to the visible receipt, never its wording."""
    from ..tools import Batch

    if not receipt_id or not ctx.saved or ctx.saved[-1].id != receipt_id:
        raise Fault("resource_changed")
    if not refs or len(refs) > 20 or any(r["day"] != source for r in refs):
        return (
            Continuation()
            .ask("最近一条消息没有对应的入账记录。请说要调整哪一项。")
            .result
        )
    origin = date.fromisoformat(source)
    destination = date.fromisoformat(destination)
    if not 0 < (origin - destination).days <= 365 or NO_ACTION.search(text):
        raise Fault("invalid_request", 400)
    rows = [row for _, row in stable_rows(refs, state, ctx)]
    requested = {key for key, meal in MEALS.items() if meal in text}
    if requested and any(row["meal"] not in requested for row in rows):
        return (
            Continuation()
            .ask("指定的餐次与上一次入账不同，请选中要调整的记录。")
            .result
        )
    batch = Batch.model_validate(
        {
            "changes": [
                {"day": origin, "row": row["row"], "toDay": destination} for row in rows
            ]
        }
    )
    preview = Session(ctx, origin, True).plan(batch, direct=True)
    return {
        "action": "revise",
        "foods": [],
        "reply": "请核对日期。",
        "preview": preview,
    }


def clarify_amount(req, ctx, state, workspace, prior, text):
    """Collect a missing dish or grams without choosing a row on the user's behalf."""
    if req.day != req.windowDay or req.pendingEdit or workspace.get("edit"):
        return None
    link = Continuation()
    pending = workspace.get("amountChoice")
    day = req.day.isoformat()
    if pending:
        pairs = list(stable_rows(pending["refs"], state, ctx))
        grams = pending.get("grams")
        if idx := re.fullmatch(r"第?([1-9]\d?)(?:份|项|个)?", text):
            n = int(idx[1]) - 1
            if n >= len(pairs):
                return link.ask(clarify(pairs), amountChoice=pending)
            pairs = pairs[n : n + 1]
        elif quantity := re.fullmatch(
            r"(?:改成|改到|改为|实际吃了)?(\d{1,5}(?:\.\d{1,3})?)(?:克|g)",
            text,
            re.IGNORECASE,
        ):
            grams = float(quantity[1])
        else:
            chosen = [
                p
                for p in pairs
                if text
                in (
                    p[1]["name"],
                    MEALS[p[1]["meal"]],
                    MEALS[p[1]["meal"]] + p[1]["name"],
                )
            ]
            if not chosen:
                return None
            pairs = chosen
    else:
        match = re.fullmatch(
            r"(?:请)?(?:帮我|给我)?(?:把)?(?:今天)?(早餐|午餐|晚餐|加餐)?(?:的)?(.{0,30}?)(?:改一下|调整一下|修改一下|(?:改成|改到|改为)(\d{1,5}(?:\.\d{1,3})?)(?:克|g))",
            text,
            re.IGNORECASE,
        )
        if not match:
            return None
        meal, name, amount = match.groups()
        grams = float(amount) if amount else None
        vague = name in ("", "这个", "那个", "它", "这份", "那份")
        if vague and not meal and prior:
            if grams is not None:
                return None
            candidates = list(stable_rows(prior, state, ctx))
        else:
            candidates = [
                (reference(entry), row)
                for entry, row in zip(
                    recorded(state, day), records(ctx, req.day), strict=True
                )
            ]
        pairs = [
            (ref, row)
            for ref, row in candidates
            if row["day"] == day
            and (not meal or MEALS[row["meal"]] == meal)
            and (vague or name == row["name"])
        ]
        if not pairs:
            return None
        if len(pairs) == 1 and grams is not None and not vague:
            return None
    if len(pairs) > 12:
        return link.ask("今天有多条记录，请先说要改的餐次和食物。")
    choice = {"refs": [r for r, _ in pairs], "grams": grams}
    if len(pairs) > 1:
        return link.ask(clarify(pairs) + "可回复序号或菜名。", amountChoice=choice)
    _, row = pairs[0]
    title = MEALS[row["meal"]] + "的" + row["name"]
    if row["unit"] != "g" or not row["amount"]:
        return link.ask(f"{title}按{row['unit']}记录。你想改份数、菜名还是餐次？")
    if grams is None or not 0 < grams <= 50000 or grams == row["amount"]:
        choice["grams"] = None
        return link.ask(
            f"{title}当前是 {row['amount']:g} 克。想改成多少克，还是要改别的内容？",
            amountChoice=choice,
        )
    link.result = {
        "action": "revise",
        "foods": [],
        "reply": "请核对修改。",
        "preview": Session(ctx, req.day, True).direct(
            [row["row"]], {"op": "grams", "amount": grams}, []
        ),
    }
    return link
