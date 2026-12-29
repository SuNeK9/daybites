"""Resolve a short reply against an unfinished proposal, never write."""

import re

from ..context import MEALS
from ..domain.journal import recorded
from ..tools import Session, records
from .continuity import reference, stable_rows

ACCEPT = re.compile(
    r"(?:需要|要|好[的啊]?|嗯嗯?|是的?|对[的了]?|行|可以|确认|确定|同意|(?:确认|确定)[，, ]*直接改吧?|"
    r"(?:给你|授予你|已[经]?开启)(?:改账|修改)?权限|授权(?:给你)?|"
    r"(?:那就|就|直接|帮我)?(?:改吧|改|改一下|这样改|这么改|调整吧|按(?:你说的|你估的|这个|刚才的)(?:改|算|来|记)|生成预览)|"
    r"(?:那就|就)?(?:按你估的|按这个|按刚才的)|你自己估|你来估|你估一下)"
)
DECLINE = re.compile(
    r"(?:不需要|不用了?|不改了?|算了|不要了?|取消(?:修改)?|先不改|别改了?)"
)
OFFER = re.compile(
    r"改账|修改|调整|改为|改成|改到|改一下|帮你改|扣除|扣掉|更正|修正|重算摄入|更新记录|预览"
)
TARGET = re.compile(
    r"(?:实际(?:吃下|吃了|摄入|食用|吃掉|应记)?(?:量)?|应记|改为|改成|改到|调整为|调整到|调整至|建议记)"
    r"\s*(?:为|是|约为|约|大约)?\s*(\d+(?:\.\d+)?)\s*(?:克|g)(?!\w*[a-z])",
    re.IGNORECASE,
)
ORIGINAL = re.compile(
    r"原(?:来)?(?:已?入账|记录|记了?|为|重)\s*(?:为|是|约)?\s*(\d+(?:\.\d+)?)\s*(?:克|g)",
    re.IGNORECASE,
)


def short_reply(text):
    return text.strip().rstrip("。！!，,~～ ")


FAILED = "无法核对原记录，请确认日期、餐次和菜名。"
RETRY = re.compile(
    r"能改|可以改|能不能改|给我改|帮我改|直接改|怎么还没改|再改一次|重新改|改好了没|改一下|改不了|继续改"
)
STOP = re.compile(
    r"不改|不要|不用|别改|不需要|取消|假设|如果|昨天|前天|明天|删除|移到|换成|改为|改成|改到|改完了|已经改|[0-9]|[一二两三四五六七八九十半]+(?:克|份|碗|斤|成)"
)
REFERENCE = re.compile(
    r"(?:这|那)(?:一)?(?:碗|盘|杯|个|份|盒|顿)([\u4e00-\u9fff]{1,12})"
)


def retry_edit(text):
    return bool(RETRY.search(text) and not STOP.search(text))


def compatible(text, name, meal):
    if any(label in text and key != meal for key, label in MEALS.items()):
        return False
    if name in text:
        return True
    for ref in REFERENCE.findall(text):
        noun = re.split("能|现在|是|怎么|请|给我|帮我|改|可以|还|呢|啊|吧|吗", ref)[0]
        if noun and noun not in name:
            return False
    # Do not carry the old amount to a newly named dish.
    rest = re.sub(
        r"(?:那现在|现在|那|这|刚刚|刚才|之前|上次|刚才的|刚|就|的|了|吗|呀|吧|呢|啊|再|还|直接|确认|确定|请|一下|你|我|能|可以|不能|帮|给|改|好|没|怎么|重新|继续|一次|这碗|吃完|餐后|是|那碗|碗|盘|杯|个|份|盒|顿|早[餐饭]|午[餐饭]|晚[餐饭]|加餐|[，,。.！!？?、\s])",
        "",
        text,
    )
    return not rest or rest in name


def is_reply(text):
    text = short_reply(text)
    return bool(ACCEPT.fullmatch(text) or DECLINE.fullmatch(text) or retry_edit(text))


def keep(reply):
    return {"action": "keep", "reply": reply, "foods": []}


def continue_edit(req, state):
    """Return a verified preview, or the unique target row for the normal model."""
    if (
        req.draft
        or req.photos
        or req.newMeal
        or req.pendingEdit
        or req.day != req.windowDay
        or not is_reply(req.text)
    ):
        return None, None
    seen = {t.id for t in state.saved if t.id}
    turns = [*state.saved, *(t for t in req.recent if not t.id or t.id not in seen)]
    retries = []
    if retry_edit(req.text):
        retries.append(req.text)
    for turn in reversed(turns):
        if turn.day != req.windowDay:
            return None, None
        if turn.answer != FAILED:
            answer = turn.answer
            break
        if not (ACCEPT.fullmatch(short_reply(turn.ask)) or retry_edit(turn.ask)):
            return None, None
        if retry_edit(turn.ask):
            retries.append(turn.ask)
    else:
        return None, None
    if not OFFER.search(answer) or re.search(
        "已取消|已修改|已更新|已删除|不再改|假设|如果(?!需要|想改|你需要)|昨天|前天|明天|未入账|草稿|删除|移到|移至",
        answer,
    ):
        return None, None
    if DECLINE.fullmatch(short_reply(req.text)):
        return keep("好的，账本保持不变。"), None
    rows = [r for r in records(state, req.day) if r["name"] in answer]
    if len(rows) > 1:
        meals = [m for m, name in MEALS.items() if name in answer]
        if len(meals) == 1 and len({r["name"] for r in rows}) == 1:
            rows = [r for r in rows if r["meal"] == meals[0]]
        if len(rows) != 1:
            return keep("有多条记录符合，请指明要改的餐次或菜名。"), None
    if not rows:
        if re.search("改账|修改记录|调整记录", answer) and not re.search(
            "建议|计划", answer
        ):
            return keep("没找到对应的当天记录。请告诉我菜名或餐次。"), None
        return None, None
    row = rows[0]
    if row["unit"] != "g" or not row["amount"]:
        return None, None
    if any(not compatible(t, row["name"], row["meal"]) for t in retries):
        return None, None
    original = {float(x) for x in ORIGINAL.findall(answer)}
    if original and original != {row["amount"]}:
        return keep(
            f"账本里{row['name']}现在是 {row['amount']:g} g，请核对要改到多少。"
        ), None
    amounts = {float(x) for x in TARGET.findall(answer)}
    if len(amounts) == 1 and not re.search(
        r"至|到\s*\d+\s*[-~～]|[-~～或]\s*\d+|每百克|每100|不改成|不要改", answer
    ):
        amount = amounts.pop()
        if amount == row["amount"]:
            return keep(f"{row['name']}已经是 {amount:g} g，无需重复修改。"), None
        if 0 < amount <= 50000:
            session = Session(state, req.day, True)
            preview = session.direct(
                [row["row"]], {"op": "grams", "amount": amount}, []
            )
            return {**keep("请核对修改。"), "preview": preview}, None
    return None, row["row"]


def replacement_target(req, state, ctx, pending):
    """Only for questions saved before routing was enabled."""
    if (
        not pending
        or req.newMeal
        or not re.fullmatch(
            r"(?:沿用原份量|按原量|原量|份量不变|不变|包含在内|包含在里面|额外加的|另外加的|(?:一共|总共|总量)?\d{1,5}(?:\.\d+)?(?:克|g))[。！!]*",
            req.text,
        )
    ):
        return req, None
    _, row = next(stable_rows([pending["ref"]], state, ctx))
    text = f"修改{MEALS[row['meal']]}的{row['name']}，只替换当天第{row['row']}行。原要求「{pending['instruction']}」，本次补充「{req.text}」。"
    return req.model_copy(update={"text": text}), row


def finish_replacement(req, result, state, bound, waiting):
    if bound:
        preview = result.get("preview") or {}
        changes = preview.get("changes", [])
        if (
            not preview.get("replacement")
            or len(changes) != 1
            or changes[0]["before"] != bound
        ):
            return keep(
                "本次未能生成对应菜品的替换预览，原记录未变。可在账本中点这道菜直接编辑。"
            )
        return result
    text, day = req.text, req.day.isoformat()
    if (
        result.get("action") == "keep"
        and re.search("哪一|哪份|哪道|哪个|多少克|[？?]", result.get("reply", ""))
        and not req.pendingEdit
        and not re.search("昨天|前天|上周|不要|别改|假设|如果|不改|取消|删除", text)
        and re.search("其实.{0,8}是|换成|配料|里面还有", text)
    ):
        original = re.split("其实|换成|配料|里面还有", text)[0]
        mentions = [
            key
            for key, label in MEALS.items()
            if label
            in original.replace("中午", "午餐")
            .replace("早饭", "早餐")
            .replace("晚饭", "晚餐")
            .replace("午饭", "午餐")
        ]
        matches = [
            e
            for e in recorded(state, day)
            if e["name"] in original and (not mentions or mentions == [e["meal"]])
        ]
        if len(matches) == 1:
            waiting["replacementQuestion"] = {
                "ref": reference(matches[0]),
                "instruction": text,
            }

    return result


def photo_followup(req, ctx, raw):
    """Legacy clients do not have a server-side task to refer to."""
    text = req.text
    resolved, expected_row = continue_edit(req.model_copy(update={"photos": []}), ctx)
    if resolved and not raw:
        return req, resolved, None
    if raw and resolved and resolved.get("preview"):
        # A new or explicitly referenced image can supersede the old estimate.
        expected_row = resolved["preview"]["changes"][0]["before"]["row"]
    if expected_row:
        req = req.model_copy(
            update={
                "text": (
                    f"用户原话「{text}」。请按上一轮讨论的方案调整当天已入账第{expected_row}行的摄入克数，直接生成修改预览。"
                    "结合照片解析和剩余量估算，依据不足只问缺失信息。"
                )
            }
        )

    return req, None, expected_row


def verify_followup(result, expected_row, day):
    changes = (result.get("preview") or {}).get("changes", [])
    if (
        len(changes) != 1
        or not changes[0]["after"]
        or changes[0]["before"]["row"] != expected_row
        or changes[0]["before"]["day"] != day
        or result["preview"].get("replacement")
        or any(
            changes[0]["before"][k] != changes[0]["after"][k]
            for k in ("day", "meal", "unit", "name")
        )
    ):
        reply = keep("还不能确定实际吃下的份量。大约剩下几成？")
        if result.get("photoText"):
            reply["photoText"] = result["photoText"]
        return reply

    return result
