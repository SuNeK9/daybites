from pydantic import StrictInt, TypeAdapter

from .schema import Meal, Nutrition


async def repair(pred, ctx, ask):
    clues = ctx.get("分餐线索") or []
    required = {s["meal"] for s in clues if not s["skipped"]}
    skipped = {s["meal"] for s in clues if s["skipped"]} - required

    def valid(meals):
        return (
            len(meals) == len(pred.foods)
            and None not in meals
            and required <= set(meals)
            and not skipped.intersection(meals)
        )

    if valid([f.meal for f in pred.foods]):
        return True
    raw = await ask(
        "split", {"context": ctx, "foods": [item.name for item in pred.foods]}
    )
    try:
        meals = TypeAdapter(list[Meal]).validate_python(raw.get("meals"))
    except ValueError:
        return False
    if not valid(meals):
        return False
    for item, meal in zip(pred.foods, meals, strict=True):
        item.meal = meal
    return True


async def supplement(foods, pred, state, ask):
    tasks = {}
    for i, food in enumerate(foods):
        if food["source"] != "estimate" or pred.hasLabel or food.get("catalog"):
            continue
        missing = [
            k
            for k, v in food["nutrition"].items()
            if v is None and not (k == "sodiumMg" and food.get("partialSoup"))
        ]
        if missing:
            tasks[i] = {"index": i, **food, "missing": missing}
    if not tasks:
        return
    raw = await ask("supplement", {"foods": list(tasks.values())})
    patches = raw.get("foods")
    if not isinstance(patches, list) or len(patches) > len(tasks):
        return
    updates = {}
    for patch in patches:
        if not isinstance(patch, dict):
            return
        try:
            i = TypeAdapter(StrictInt).validate_python(patch.get("index"))
            if i not in tasks or i in updates:
                return
            item = pred.foods[i]
            values = {k: patch[k] for k in tasks[i]["missing"] if k in patch}
            checked = (
                type(item)
                .model_validate({**item.model_dump(), **values})
                .resolve(state)
            )
            updates[i] = {
                k: checked["nutrition"][k]
                for k in values
                if k in Nutrition.model_fields
            }
        except ValueError:
            return
    for i, values in updates.items():
        foods[i]["nutrition"].update(values)
