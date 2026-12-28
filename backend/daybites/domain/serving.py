"""Match one measured or packaged item, without making density assumptions."""

import re
import unicodedata

from ..domain.journal import convert

QUANTITY = r"(?:\d{1,5}(?:\.\d{1,3})?|[一二两三四五六七八九十半])"
COUNT = dict(
    zip(
        "一二两三四五六七八九十半", [1, 2, 2, 3, 4, 5, 6, 7, 8, 9, 10, 0.5], strict=True
    )
)
HEADER = re.compile(r"^(?:今天|昨天|早餐|午餐|晚餐|加餐|我|吃了|喝了|还有|另外|[:,])+")
ACTUAL = (
    r"(?:实际(?:吃了|喝了|用了|摄入|为)?|实测|称了|只喝了|只吃了|按|共|净重|是|约)?"
)


def clean(text):
    return "".join(unicodedata.normalize("NFKC", text).lower().split())


def number(value):
    return COUNT[value] if value in COUNT else float(value)


def match_one(text, product):
    b = product["basis"]
    if b["unit"] not in ("g", "mL") or b["nutrition"].get("kcal") is None:
        return None
    portion = b.get("portion")
    packaging = re.escape(clean(portion["unit"])) if portion else None
    metric = "(?:克|g)" if b["unit"] == "g" else "(?:ml|毫升)"
    for alias in (product["name"], *product.get("aliases", [])):
        name = re.escape(clean(alias))
        if not name or name not in text:
            continue
        size = f"{QUANTITY}{packaging}" if packaging else None
        label = f"(?:{size}{name}|{name}{size}|{name})" if size else name
        measured = re.fullmatch(
            rf"(?:{label},?{ACTUAL}({QUANTITY}){metric}|({QUANTITY}){metric}{name})",
            text,
        )
        if measured:
            amount = number(measured[1] or measured[2])
            note = f"按这次提供的 {amount:g} {b['unit']} 和个人食品库的营养标签计算。"
        elif packaging and (
            counted := re.fullmatch(
                rf"(?:({QUANTITY}){packaging}{name}|{name}({QUANTITY}){packaging})",
                text,
            )
        ):
            count = number(counted[1] or counted[2])
            amount = round(count * portion["size"], 3)
            note = f"按个人食品库每{portion['unit']} {portion['size']:g} {b['unit']} 换算，共 {count:g} {portion['unit']}。"
        else:
            continue
        if 0 < amount <= 50000:
            return {
                "name": product["name"],
                "amount": amount,
                "unit": b["unit"],
                "category": product["category"],
                "source": product["source"],
                "fromLibrary": True,
                "explicitAmount": True,
                "basis": b,
                "nutrition": convert(b, amount, b["unit"]),
                "note": note,
            }
    return None


def exact_portion(text, products):
    text = HEADER.sub("", clean(text)).strip("。!,")
    found = [food for p in products if (food := match_one(text, p))]
    return found[0] if len(found) == 1 else None


def independent(text, parts):
    """A successful lossless parse is still not a license to split related quantities."""
    return not (
        re.search(
            r"总重|合计|一起称|加起来|合起来|总价|一共|共计|各占|一人一半|平分|均分|分着吃|元|块钱|[¥￥]|总共|合重|共\s*\d|除去|没吃|不含|不要|未吃|不喝|没喝|剩了|剩下|减去|少算|多算|不算|不记|实际(?:吃|喝|用)了",
            text,
        )
        or any(
            re.fullmatch(
                rf"{QUANTITY}(?:g|毫升|克|ml|份|包|袋|盒|勺|杯|瓶|个|碗|人份)?",
                clean(p),
            )
            for p in parts
        )
    )
