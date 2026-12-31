"""The site default applies to estimates only, never to existing ledger rows."""

import pytest
from test_agent import FOOD, answer, run
from test_phase2 import LABEL, OK, PRODUCT, ROW, step
from test_policies import display, send
from test_web import MILK, write

from daybites.domain.rice import reference_answer


@pytest.mark.parametrize(
    "name", ["米饭", "熟米饭", "白饭", "白米饭", "熟白米饭", "米饭（熟）"]
)
def test_estimate_uses_net_weight(name):
    food = dict(FOOD, name=name, amount=120, kcal=139.2, note="约139千卡")
    result = run(
        answer([food], reply="共139千卡"),
        text=f"午餐{name}120克",
        snapshot={"kcalPercent": 25},
    ).json()
    item = result["foods"][0]
    assert item["nutrition"]["kcal"] == 180
    assert item["nutrition"]["carbs"] == FOOD["carbs"]
    assert "150 千卡" in item["note"]
    assert "139" not in item["note"] + result["reply"]


@pytest.mark.parametrize(
    "name,text",
    [
        ("生米", "生米100克"),
        ("糙米饭", "糙米饭100克"),
        ("蛋炒饭", "蛋炒饭100克"),
        ("肉末盖浇米饭", "肉末盖浇米饭100克"),
        ("米饭", "米饭按生重100克算"),
        ("米饭", "米饭100克，只有110大卡"),
    ],
)
def test_other_foods_and_explicit_energy(name, text):
    result = run(answer([dict(FOOD, name=name)]), text=text).json()
    assert result["foods"][0]["nutrition"]["kcal"] == 110


def test_replacement_uses_reference_but_resizing_keeps_the_original():
    def preview(op, row, text):
        result = run(
            answer(
                [FOOD] if op["op"] == "replace" else [], "revise", revision=op, rows=[1]
            ),
            text=text,
            snapshot={"entries": [row]},
        ).json()
        return result["preview"]["changes"][0]["after"]["kcal"]

    assert preview({"op": "replace"}, dict(ROW, name="面条"), "午餐面条换成米饭") == 150
    assert preview({"op": "grams", "amount": 80}, ROW, "午餐米饭改成80克") == 88


def test_rice_library_and_queries():
    result = run(answer(), snapshot={"products": [PRODUCT]}).json()
    assert result["foods"][0]["nutrition"]["kcal"] == 128
    assert "180 千卡" in reference_answer("120g 白米饭有多少热量？")
    assert "225 千卡" in reference_answer("一碗米饭多少千卡")
    assert "112.5 千卡" in reference_answer("半碗米饭多少大卡")
    assert reference_answer("今天午餐米饭100g的热量是多少？") is None
    assert reference_answer("炒米饭100g的热量是多少？") is None


@pytest.mark.parametrize("portion,grams", [("一碗", 150), ("半碗", 75)])
def test_split_bowl_with_milk_label(writable, portion, grams):
    c, _, _, q, flags, calls = writable
    flags["v2_policy_version"] = "v2.portions"
    write(c, "remember", products=[MILK])
    parts = [portion + "白米饭", "一盒牛奶"]
    q.append([step("mealPlan", parts=parts)])
    task = send(c, "和".join(parts), planMeal="1")
    rice, milk = display(task)["foods"]
    assert rice["amount"] == grams and rice["nutrition"]["kcal"] == 1.5 * grams
    assert milk["nutrition"]["kcal"] == 66.4 and len(calls) == 1


def test_energy_of_another_dish_does_not_override_rice():
    chicken = dict(FOOD, name="鸡腿", kcal=200)
    response = run(answer([FOOD, chicken]), text="半碗米饭，鸡腿200大卡").json()
    rice, meat = response["foods"]
    assert rice["amount"] == 75 and rice["nutrition"]["kcal"] == 112.5
    assert meat["nutrition"]["kcal"] == 200


def test_other_label_and_unchanged_draft():
    side = dict(FOOD, name="米糊")
    meal = run(
        answer([FOOD, side], hasLabel=True),
        OK,
        step("verifyLabel", **dict(LABEL, name="米糊", item=2)),
        text="米饭100克和标签上的米糊",
        photos=["/9j/"],
    ).json()
    assert [f["nutrition"]["kcal"] for f in meal["foods"]] == [150, 75]
    draft = [{"name": "米饭", "unit": "g", "amount": 100, "nutrition": {"kcal": 123}}]
    changed = run(answer([FOOD, side]), text="再加米糊", draft=draft).json()
    assert changed["foods"][0]["nutrition"]["kcal"] == 123
