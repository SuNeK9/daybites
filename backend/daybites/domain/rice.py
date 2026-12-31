"""DayBites' plain cooked rice reference. Saved ledger values stay historical."""

import re

from .units import key, scaled

KCAL_PER_100G = 150
BOWL_GRAMS = 150
NAMES = ("米饭", "熟米饭", "白饭", "白米饭", "熟白米饭", "大米饭")
NOTE = f"按无盐白米饭每 100 克 {KCAL_PER_100G} 千卡估算。"
PER_100G = {"kcal": KCAL_PER_100G, "carbs": 28.2, "protein": 2.7, "fat": 0.3}


def is_plain_rice(name):
    return re.sub(r"[（(]熟(?:重|制)?[)）]$", "", key(name)) in NAMES


def energy(grams):
    return round(grams * KCAL_PER_100G / 100, 2)


def custom_rice(state):
    return any(
        is_plain_rice(d.name) and (d.fixed or d.recipe or d.serving)
        for d in state.dishes
    ) or any(
        is_plain_rice(name) for p in state.products for name in (p.name, *p.aliases)
    )


def rice_clause(text, foods):
    """Leave out instructions tied to other dishes, e.g. 鸡腿200大卡."""
    others = [key(f["name"]) for f in foods if not is_plain_rice(f["name"])]
    clauses = re.split(r"[,，。；;、+和]|还有|以及|另外|再加", key(text))
    return "，".join(
        c
        for c in clauses
        if ("米饭" in c or "白饭" in c) or not any(n in c for n in others)
    )


def bowl_grams(text):
    plain = re.sub(
        r"^(?:今天|昨天|早餐|午餐|晚餐|加餐|我|吃了|[:：])+", "", key(text)
    ).strip("。!")
    count = re.search(r"(?:一|1|半|0\.5)碗", plain)
    if count and is_plain_rice(plain[: count.start()] + plain[count.end() :]):
        return BOWL_GRAMS * (0.5 if count[0] in ("半碗", "0.5碗") else 1)


def bowl_estimate(text, state):
    grams = bowl_grams(text)
    if not grams or custom_rice(state):
        return None
    return {
        "name": "米饭",
        "amount": grams,
        "unit": "g",
        "category": "food",
        "source": "estimate",
        "explicitAmount": False,
        "nutrition": scaled(PER_100G, grams / 100),
        "note": NOTE,
    }


def apply_reference(food, state, text, has_label, *, draft=(), photo=False):
    """Set energy after net weight is known, without changing other nutrients."""
    if (
        not food.get("amount")
        or food["unit"] != "g"
        or not is_plain_rice(food["name"])
        or food["source"] != "estimate"
        or food.get("differentRecipe")
        or has_label
        or re.search(
            r"生米|生重|干重|\d\s*(?:千卡|大卡|千焦|kcal|kj)", text, re.IGNORECASE
        )
        or custom_rice(state)
    ):
        return False
    if draft and not photo and "米饭" not in text and "白饭" not in text:
        previous = [d for d in draft if d.name == food["name"] and d.unit == "g"]
        if len(previous) == 1 and previous[0].amount == food["amount"]:
            food.update(
                nutrition=previous[0].nutrition.model_dump(), note=previous[0].note
            )
            return False
    if not photo and not draft and (grams := bowl_grams(text)):
        food.update(
            amount=grams,
            nutrition=scaled(food["nutrition"], grams / food["amount"]),
            note="",
        )
    food["nutrition"]["kcal"] = energy(food["amount"])
    note = food["note"]
    if re.search("千卡|大卡|千焦|kcal|kj", note, re.IGNORECASE):
        note = ""
    food["note"] = (NOTE + note)[:300]
    return True


def apply_meal_reference(foods, state, req, pred, photo):
    """Respect labels attached to individual items and leave unrelated meals alone."""
    rice = [(i, f) for i, f in enumerate(foods, 1) if is_plain_rice(f["name"])]
    if not rice:
        return False
    text = rice_clause(req.text, foods)
    labeled = {
        row
        for group in pred.photoGroups or []
        if any(p.role == "label" for p in group.photos)
        for row in group.items
    }
    if (
        pred.hasLabel
        and not labeled
        and not any(f["source"] == "label" for f in foods)
        and (photo or "每" in text or len(foods) == 1)
    ):
        return False
    changed = False
    for row, food in rice:
        if apply_reference(
            food, state, text, row in labeled, draft=req.draft, photo=photo
        ):
            changed = True
    return changed


def reference_answer(text):
    """Only match a serving question. A diary query must use recorded totals."""
    text = key(text).rstrip("?？。")
    match = re.fullmatch(
        r"(.+?)(?:的?热量(?:是|有)?多少|有?多少(?:热量|大卡|千卡|卡路里|卡|kcal))",
        text,
    )
    if not match:
        return None
    dish = match[1]
    size = re.search(r"(?:\d{1,5}(?:\.\d+)?(?:克|g)|[一半]碗)", dish)
    if not size or not is_plain_rice(dish[: size.start()] + dish[size.end() :]):
        return None
    grams = (
        BOWL_GRAMS * (0.5 if size[0] == "半碗" else 1)
        if size[0].endswith("碗")
        else float(size[0][:-1])
    )
    if 0 < grams <= 50000:
        return f"普通熟米饭 {grams:g} 克约 {energy(grams):g} 千卡。{NOTE}"
