import asyncio
import json
import os
import re
from contextlib import nullcontext
from datetime import date

from pydantic import Field

from ..agent.continuity import reference, relocate, resolve, stable_rows
from ..agent.evidence import indexed, metadata, observed, project
from ..agent.legacy_followup import FAILED, continue_edit, is_reply, keep, retry_edit
from ..agent.meal_plan import packaged_meal, parallel_meal
from ..bill import repeat_share
from ..context import MEALS, encode, summary
from ..database import meter
from ..domain.journal import (
    FIELDS,
    UNITS,
    basis,
    context_state,
    convert,
    recorded,
    require,
    snapshot,
    uid,
)
from ..domain.nutrition import breakdown
from ..harness import Harness, image_parts, messages
from ..infrastructure.accounts import identity, purge, reserve, today
from ..infrastructure.contributions import stage
from ..infrastructure.conversation import prior_refs
from ..infrastructure.food_lookup import official
from ..infrastructure.media_review import MediaReview
from ..infrastructure.photo_lookup import (
    PhotoLookup,
    declines_photos,
    photo_index,
    read_images,
    review_group,
)
from ..infrastructure.session import snapshot_for
from ..prompts import PROMPTS
from ..schema import Draft, Request, Turn


class LegacyRequest(Request):
    """The original /analyze form allows six images, chat allows three."""

    photos: list[str] = Field(default_factory=list, max_length=6)


def label(data):
    require(data.get("status") == "label", "请提供清晰的单个营养表", 422)
    units = {"g": "g", "克": "g", "ml": "mL", "毫升": "mL"}
    u = data["unit"].lower()
    unit = units.get(
        u, "份" if u in UNITS or u in ("桶", "支", "枚", "听", "只") else None
    )
    energy = data.get("energy")
    kind = (data.get("energyUnit") or "").lower()
    n = {k: data.get(k) for k in FIELDS}
    n["kcal"] = None
    if energy is not None:
        if kind in ("kj", "千焦", "千焦耳"):
            n["kcal"] = round(energy / 4.184, 1)
        if kind in ("kcal", "千卡", "大卡"):
            n["kcal"] = energy
    require(any(v is not None for v in n.values()), "营养数据不清晰", 422)
    b = {"nutrition": n, "amount": data["amount"], "unit": unit}
    size = data.get("portionSize")
    if unit in ("g", "mL") and type(size) in (float, int) and 0 < size <= 50000:
        b["portion"] = {"size": size, "unit": "份"}
    return {
        "name": (data.get("name") or "").strip(),
        "aliases": [],
        "category": data.get("category", "food"),
        "source": "label",
        "basis": basis(b),
    }


def adapt(result, state, day):
    if preview := result.pop("preview", None):
        ids = []
        edits = []
        snaps = {d: encode(snapshot(recorded(state, d))) for d in preview["snapshots"]}
        for c in preview["changes"]:
            old, new = c["before"], c["after"]
            i = recorded(state, old["day"])[old["row"] - 1]["id"]
            ids.append(i)
            edit = {"id": i}
            if new is None:
                edit["remove"] = True
            else:
                if new["meal"] != old["meal"]:
                    edit["meal"] = new["meal"]
                if new["day"] != old["day"]:
                    edit["day"] = new["day"]
                if new["amount"] != old["amount"]:
                    edit["grams"] = new["amount"]
            edits.append(edit)
        revision = {"op": "batch", "edits": edits, "snapshots": snaps}
        if len(ids) == 1 and new and preview.get("replacement"):
            revision = {
                "op": "replace",
                "food": {
                    "name": new["name"],
                    "amount": new["amount"],
                    "unit": new["unit"],
                    "nutrition": {k: new[k] for k in FIELDS},
                    "category": "food",
                    "weight": "unknown",
                    "note": preview["replacement"]["note"],
                    "source": "estimate",
                    "explicitAmount": preview["replacement"]["explicitAmount"],
                },
            }
        result["change"] = {
            "kind": "reviseDay",
            "revision": revision,
            "entryIds": ids,
            "requestId": uid(),
            "snapshot": snaps.get(day, ""),
            "day": day,
        }
        result["reply"] = "；".join(
            describe_change(c["before"], c["after"]) for c in preview["changes"]
        ) + ("，可能重复" if preview["warnings"] else "")
        if preview.get("replacement"):
            details = revision["food"]["note"]
            if details:
                result["reply"] += " · " + details
            for key, unit in (("kcal", "kcal"), ("sodiumMg", "mg 钠")):
                if old.get(key) != new.get(key) and new.get(key) is not None:
                    result["reply"] += f" · {new[key]:g} {unit}"
        result["action"] = "keep"
    products = []
    for offer in result.pop("offers", []):
        if offer["kind"] == "habit":
            result["habit"] = offer["text"]
        if offer["kind"] == "label":
            b = offer["basis"]
            if b.get("portionSize"):
                b["portion"] = {"unit": "份", "size": b["portionSize"]}
            products.append(
                {
                    "id": uid(),
                    "name": offer["name"],
                    "source": "label",
                    "basis": basis(b),
                    "aliases": [],
                    "category": "food",
                }
            )
    result["offers"] = products
    for f in result["foods"]:
        f["weight"] = "unknown"
        if not f.get("mealHint"):
            f.pop("mealHint", None)
        if f["source"] in ("library", "fixed"):
            f.update(
                fromLibrary=True,
                source="label" if f["source"] == "library" else "estimate",
            )
    result.pop("trace", None)
    return result


def resume_preview(turns, state, day):
    """Rebuild only an unambiguous failed grams preview against the live ledger."""
    if not turns or turns[-1]["answer"] != FAILED or not turns[-1].get("id"):
        return None
    ctx = context_state(state)
    ctx.saved = [
        Turn.model_validate({k: v for k, v in t.items() if k in Turn.model_fields})
        for t in turns
    ]
    req = Request(text="继续改", day=day, windowDay=day)
    result, _ = continue_edit(req, ctx)
    if not result or not result.get("preview"):
        return None
    data = adapt(result, state, day)
    return {
        "turnId": turns[-1]["id"],
        "change": data["change"],
        "reply": "按之前讨论的估算，" + data["reply"],
    }


def describe_change(old, new):
    if not new:
        return old["name"] + " → 删除"
    if (
        old["amount"]
        and new["amount"]
        and old["amount"] != new["amount"]
        and all(old[k] == new[k] for k in ("name", "meal", "unit", "day"))
    ):
        text = f"{describe(old)} → {new['amount']:g}{new['unit']}"
        if old["kcal"] is not None and new["kcal"] is not None:
            text += f"（{old['kcal']:g} → {new['kcal']:g} kcal）"
        return text
    return old["name"] + " → " + describe(new)


def describe(e):
    from ..context import MEALS

    amount = f"{e['amount']:g}" if e["amount"] else ""
    return f"{e['day']} {MEALS[e['meal']]} {e['name']} {amount}{e['unit']}"


def shortcut(text, state, day):
    if text.rstrip("？?。") in (
        "今天吃了多少",
        "看我今天的数据",
        "今天吃了什么",
        "看我今日的数据",
    ):
        rows = recorded(state, day)
        if not rows:
            return {"action": "keep", "reply": "当天还没有已确认的记录。", "foods": []}
        total = summary(context_state(state), date.fromisoformat(day))["已知合计"]
        reply = (
            "、".join(e["name"] for e in rows)
            + "。"
            + "，".join(
                title
                + " "
                + (f"{total[k]:g}{unit}" if total[k] is not None else "未知")
                for k, title, unit in zip(
                    FIELDS,
                    ["热量", "碳水", "蛋白质", "脂肪", "钠", "膳食纤维"],
                    ["kcal", "g", "g", "g", "mg", "g"],
                    strict=True,
                )
            )
        )
        return {"action": "keep", "reply": reply, "foods": []}
    return None


class Metered:
    def __init__(self, model, emit):
        self.model = model
        self.trace = []
        self.emit = emit

    async def generate(self, stage, inputs, tools, limit):
        self.emit("正在复查原图" if stage == "photoReview" else stage)
        resp = await self.model.generate(stage, inputs, tools, limit)
        self.trace.append(
            {"stage": stage, "usage": resp.usage.model_dump() if resp.usage else None}
        )
        return resp


async def recognize(
    store, token, form, photos, factory, mode, emit=lambda _: None, *, execution=None
):
    day = form.get("day") or today()
    window = form.get("windowDay") or (
        max(today(), day) if not form.get("interactive") else today()
    )
    text = form.get("text", "").strip()
    require((text or photos) and len(text) <= 6000)
    span = execution.trace.span if execution else nullcontext
    with span("context"), store.transaction() as db:
        purge(db)
        user = identity(db, token)
        owner = user["owner"]
        state, ctx = snapshot_for(db, user, window)
        features = execution.features if execution else frozenset()
        linked = mode == "meal" and "continuity" in features
        link = None
        review_enabled = execution is None or execution.media_allowed()
        scoped_media = mode == "meal" and "evidence" in features
        refused = declines_photos(text) or (
            scoped_media and declines_photos(form.get("ask", ""))
        )
        if receipt_id := form.get("moveReceipt"):
            require(
                linked
                and execution.task.kind == "meal"
                and not execution.task.workspace
                and not photos
                and not form.get("retryPhotoTurn")
                and form.get("consult") != "1"
            )
            result = relocate(
                ctx,
                state,
                prior_refs(db, owner, window, ctx.saved),
                receipt_id=receipt_id,
                source=window,
                destination=day,
                text=text,
            )
            return adapt(result, state, window)
        retry = None if refused else form.get("retryPhotoTurn")
        lookup = None
        if retry:
            require(review_enabled, "暂时无法复查原图，可继续使用照片解析文字。", 403)
            require(mode == "meal" and not photos)
            raw = [] if scoped_media else read_images(db, owner, window, retry)
            require(scoped_media or raw, "原照片已失效，请重新上传。", 404)
        else:
            raw = [i["data"] for i in photos]
        if mode != "label" and not raw and not retry:
            if "nutrition" in features and (
                not form.get("draft")
                or form.get("draft") == "[]"
                or form.get("consult") == "1"
            ):
                ranked = breakdown(text, day, state["entries"], MEALS)
                if ranked:
                    return ranked
            local = shortcut(text, state, day)
            if local:
                return local
        if mode != "label":
            draft = [
                Draft.model_validate(
                    {k: v for k, v in f.items() if k in Draft.model_fields}
                )
                for f in json.loads(form.get("draft", "[]"))
            ]
            schema = LegacyRequest if mode in ("trial", "record", "amend") else Request
            recent = json.loads(form.get("recent", "[]"))
            require(isinstance(recent, list))
            for turn in recent:
                require(isinstance(turn, dict))
                # /api/chat-day adds a display count, not part of model context.
                turn.pop("photoCount", None)
            req = schema(
                text=text,
                day=day,
                windowDay=window,
                draft=draft,
                photos=[] if retry else raw,
                localTime=form.get("localTime"),
                recent=recent,
                draftDay=form.get("draftDay") or None,
                draftMeal=form.get("draftMeal"),
                newMeal=form.get("newMeal") == "1",
                pendingEdit=form.get("pendingEdit"),
            )
            if mode in ("trial", "record", "amend"):
                conversation = json.loads(form.get("conversation", "[]"))
                require(len(conversation) <= 3)
                req.recent = [
                    Turn(day=window, ask=t["input"], answer=t["reply"])
                    for t in conversation
                ]
                if mode == "amend":
                    req.draft = [
                        Draft.model_validate(
                            {k: v for k, v in item.items() if k in Draft.model_fields}
                        )
                        for item in recorded(state, day)
                        if item["meal"] == form["meal"]
                    ][:20]
        if scoped_media:
            meta = metadata(db, owner, window)
            if (
                ctx.saved
                and not raw
                and not retry
                and not req.newMeal
                and not draft
                and not execution.task.workspace
                and day == window
            ):
                previous = meta.get(ctx.saved[-1].id)
                if previous and previous[1]["kind"] == "answer":
                    reply = repeat_share(text, previous[1], execution.scope.rt.clock())
                    if reply:
                        execution.observations["bill"] = previous[1]["bill"]
                        return adapt(keep(reply), state, day)
            project(ctx, req, execution, meta, explicit=retry)
            if review_enabled and not raw and not req.newMeal and not refused:
                groups = indexed(
                    db,
                    owner,
                    window,
                    ctx.saved,
                    meta,
                    task_id=execution.task.id,
                    text=text,
                    explicit=retry,
                    observations=execution.observations,
                )
                if retry:
                    require(retry in groups, "原照片已失效，可补发照片。", 404)
                if groups:
                    lookup = MediaReview(execution, groups, text)
            elif retry:
                require(False, "当前不支持复查旧图。", 403)
        bound_replacement = None
        if linked:
            pending = execution.task.workspace.get("replacementQuestion")
            if (
                pending
                and not raw
                and not retry
                and not req.draft
                and not req.newMeal
                and day == window
                and form.get("consult") != "1"
                and execution.task.kind == "meal"
                and re.fullmatch(
                    r"(?:沿用原份量|按原量|原量|份量不变|不变|包含在内|包含在里面|额外加的|另外加的|(?:一共|总共|总量)?\d{1,5}(?:\.\d+)?(?:克|g))[。！!]*",
                    text,
                )
            ):
                _, bound_replacement = next(stable_rows([pending["ref"]], state, ctx))
                req = req.model_copy(
                    update={
                        "text": f"修改{MEALS[bound_replacement['meal']]}的{bound_replacement['name']}，只替换当天第{bound_replacement['row']}行。原要求「{pending['instruction']}」，本次补充「{text}」。"
                    }
                )
            link = resolve(
                req,
                ctx,
                state,
                execution.task.workspace,
                prior_refs(db, owner, window, ctx.saved),
                has_image=bool(raw or retry),
                readonly=execution.task.kind == "query" or form.get("consult") == "1",
            )
            if link.result:
                if link.waiting and link.waiting.get("amountChoice"):
                    execution.context_stats["editClarifications"] = 1
                execution.waiting.update(link.waiting or {})
                if photos:
                    stage(
                        db, user, form, link.result, photos, window, execution=execution
                    )
                return adapt(
                    link.result, state, link.target["day"] if link.target else day
                )
        if (
            not scoped_media
            and review_enabled
            and mode == "meal"
            and not raw
            and not req.newMeal
            and not refused
        ):
            turns = list(ctx.saved)
            seen = {t.id for t in turns}
            turns.extend(t for t in req.recent if t.id not in seen)
            groups = photo_index(db, owner, window, turns)
            if groups:
                question = text
                if is_reply(text) and turns and turns[-1].day == req.windowDay:
                    question = f"上一轮回复（仅作参考）{turns[-1].answer[:500]}。本次用户回答「{text}」。"
                lookup = PhotoLookup(store, token, owner, window, groups, question)
        followup = mode == "meal" and is_reply(text) and (not raw or retry_edit(text))
        expected_row = None
        if followup and not linked and not (retry and scoped_media):
            resolved, expected_row = continue_edit(
                req.model_copy(update={"photos": []}), ctx
            )
            if resolved and not raw:
                return adapt(resolved, state, window)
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
        if (
            mode == "meal"
            and not raw
            and not retry
            and (
                single := packaged_meal(
                    req, state["products"], optimized="portions" in features
                )
            )
        ):
            stage(db, user, form, single, photos, window, execution=execution)
            return adapt(single, state, window)
        require(factory, "当前未开启模型识别", 503)
        if execution is None:
            reserve(db, user)
    if execution:
        execution.day = day
    model = Metered(execution.wrap(factory()) if execution else factory(), emit)
    try:
        if mode == "label":
            async with asyncio.timeout(20):
                msg = await model.generate(
                    "import",
                    messages(PROMPTS["import"], {"text": text}, image_parts(raw)),
                    [],
                    1800,
                )
            return label(json.loads(msg.message.content))
        review = None
        if retry and scoped_media:
            with span("tool.review_photo"):
                review = await lookup.explicit(model, retry)
            lookup = None
        elif retry:
            caption = ""
            receipt = ""
            for i, turn in enumerate(ctx.saved):
                if turn.id != retry:
                    continue
                caption = turn.ask
                for later in ctx.saved[i + 1 :]:
                    if later.answer.startswith("已记入 "):
                        receipt = later.answer
                        break
                    if "张照片" in later.ask or "放弃草稿" in later.answer:
                        break
                break
            review = await review_group(
                model, raw, {"原图说明": caption, "随后入账回执": receipt}, text
            )
        result = None
        if (
            mode == "meal"
            and not review
            and not followup
            and not bound_replacement
            and form.get("planMeal") == "1"
        ):
            with span("plan"):
                result = await parallel_meal(
                    model, req, ctx, state["products"], execution=execution
                )
        if result is None:
            bill_context = {} if scoped_media and day == window and not retry else None
            result = await Harness(model, span=span).run(
                req,
                ctx,
                photo_review=review,
                bill_context=bill_context,
                tool_stats=execution.context_stats if execution else None,
                photo_lookup=lookup,
                correction_row=expected_row,
                linked=linked,
                trusted_target=link.target if link else None,
                evidence=execution.projection if scoped_media else None,
            )
            if bill_context:
                execution.observations["bill"] = {
                    **bill_context,
                    "until": execution.task.expires,
                }
        if bound_replacement:
            preview = result.get("preview") or {}
            changes = preview.get("changes", [])
            if (
                not preview.get("replacement")
                or len(changes) != 1
                or changes[0]["before"] != bound_replacement
            ):
                result = keep(
                    "本次未能生成对应菜品的替换预览，原记录未变。可在账本中点这道菜直接编辑。"
                )
        elif (
            linked
            and result.get("action") == "keep"
            and re.search("哪一|哪份|哪道|哪个|多少克|[？?]", result.get("reply", ""))
            and day == window
            and not raw
            and not retry
            and not req.draft
            and not req.pendingEdit
            and form.get("consult") != "1"
            and execution.task.kind == "meal"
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
                execution.waiting["replacementQuestion"] = {
                    "ref": reference(matches[0]),
                    "instruction": text,
                }
        if expected_row:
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
                result = reply
        if review:
            result["photoText"] = review["观察"]
        for f in result["foods"]:
            count = f.pop("officialCount", None)
            if (
                count
                and count <= 20
                and not f.get("differentRecipe")
                and form.get("noWeb") != "true"
                and os.getenv("DAYBITES_PY_OFFICIAL") == "1"
            ):
                try:
                    async with asyncio.timeout(4):
                        ref = await official(f["name"])
                except TimeoutError:
                    ref = None
                if ref:
                    f.update(
                        **ref,
                        unit="个",
                        amount=count,
                        nutrition=convert(ref["basis"], count, "个"),
                        note=ref["official"]["explanation"],
                    )
        with store.transaction() as db:
            current = identity(db, token)
            require(current["owner"] == owner, "会话已变化", 401)
            if scoped_media:
                execution.observations.update(observed(text, photos, result))
            stage(db, current, form, result, photos, window, execution=execution)
        if (
            link
            and link.target
            and result.get("action") == "keep"
            and not result.get("foods")
        ):
            row = link.target
            execution.waiting["targets"] = [
                reference(recorded(state, row["day"])[row["row"] - 1])
            ]
        return adapt(
            result, state, link.target["day"] if link and link.target else window
        )
    finally:
        if not execution and model.trace:
            with store.transaction() as db:
                tid = uid()
                db.execute(
                    "INSERT INTO turns(owner,id,nonce,digest,day,window_day,result,status) VALUES(?,?,?,?,?,?,?,?)",
                    (owner, tid, tid, "", day, window, "{}", "answered"),
                )
                meter(db, owner, tid, model.trace)
