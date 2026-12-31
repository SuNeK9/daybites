"""Local shortcuts. Optional official lookup only reads fixed public menu paths."""

import re
import unicodedata
from datetime import UTC, date, datetime, timedelta

import httpx

from ..agent.food_reference import serving
from ..domain.journal import UNITS, convert, recorded, require
from ..domain.rice import NOTE, PER_100G, is_plain_rice
from ..domain.units import key
from .accounts import today

HOST = "https://www.mcdonalds.com.cn"
MENU = "/product/mcdonalds/hamburgers"


async def official(title, transport=None):
    target = re.sub("^麦当劳(?:中国)?的?", "", key(title))
    if not title.startswith("麦当劳") and target not in (
        "板烧鸡腿堡",
        "巨无霸",
        "麦辣鸡腿汉堡",
        "麦香鸡",
        "麦香鱼",
    ):
        return None
    async with httpx.AsyncClient(
        base_url=HOST,
        transport=transport,
        trust_env=False,
        follow_redirects=False,
        timeout=3,
    ) as client:

        async def load(path):
            buf = bytearray()
            async with client.stream("GET", path) as r:
                r.raise_for_status()
                async for chunk in r.aiter_bytes():
                    buf.extend(chunk)
                    if len(buf) > 1000000:
                        raise ValueError
            return buf.decode()

        try:
            menu = await load(MENU)
            paths = [
                path
                for path, body in re.findall(
                    r'<a\s+href="(/product/[\w%-]{1,180})">([\s\S]*?)</a>', menu
                )
                if any(
                    key(n) == target
                    for n in re.findall('<span class="name">([^<]+)</span>', body)
                )
            ]
            if len(paths) != 1:
                return None
            page = await load(paths[0])
            title = re.search("<h3>([^<]+)</h3>", page)
            if not title or key(title[1]) != target:
                return None
            section = page.split('class="classified-table">')[1].split(
                'class="add-calculator"'
            )[0]
            tabs = re.findall(r"<tbody>([\s\S]*?)</tbody>", section)
            if (
                len(tabs) != 1
                or "营养成分" not in section
                or [s.strip() for s in re.findall(r"<li\b[^>]*>([^<]*)</li>", section)]
                != ["1个"]
            ):
                return None
            mapping = {
                "能量千焦": "kcal",
                "碳水化合物克": "carbs",
                "蛋白质克": "protein",
                "脂肪克": "fat",
            }
            n = {}
            for label, num, unit in re.findall(
                r"<span>([^<]+)</span>\s*<strong>(\d+(?:\.\d+)?)<i>([^<]+)</i></strong>",
                tabs[0],
            ):
                field = mapping.get(label.strip() + unit.strip())
                if field in n:
                    return None
                if field:
                    n[field] = float(num)
            if (
                len(n) != 4
                or not 0 < n["kcal"] <= 10000
                or max(n[k] for k in ("carbs", "protein", "fat")) > 500
            ):
                return None
            n["kcal"] /= 4.184
            return {
                "name": "麦当劳" + target,
                "category": "food",
                "source": "official",
                "basis": {"amount": 1, "unit": "个", "nutrition": n},
                "official": {
                    "url": HOST + paths[0],
                    "checkedAt": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                    "explanation": "麦当劳中国大陆标准份。",
                },
            }
        except (httpx.HTTPError, ValueError, IndexError):
            return None


def local(form, s):
    text = unicodedata.normalize("NFKC", form["text"]).strip().rstrip("。!")
    mode = form["mode"]
    day = form["day"]
    slot = form["meal"]
    marker = re.match("^(早餐|早饭|午餐|午饭|中午|晚餐|晚饭|加餐|夜宵)[：:,， ]*", text)
    if marker:
        slot = dict(
            zip(
                (
                    "早餐",
                    "早饭",
                    "午餐",
                    "午饭",
                    "中午",
                    "晚餐",
                    "晚饭",
                    "加餐",
                    "夜宵",
                ),
                (
                    "breakfast",
                    "breakfast",
                    "lunch",
                    "lunch",
                    "lunch",
                    "dinner",
                    "dinner",
                    "snack",
                    "snack",
                ),
                strict=True,
            )
        )[marker[1]]
        require(mode != "amend" or slot == form["meal"])
        text = text[marker.end() :]

    def result(kind, **k):
        return {"meal": slot, "proposal": {"kind": kind, **k}}

    if text in ("结算今天", "结算昨天"):
        return result(
            "view",
            day=(
                date.fromisoformat(today()) - timedelta(days=int(text.endswith("昨天")))
            ).isoformat(),
        )
    trial = mode == "trial" or bool(
        re.match("^(试算|假设|如果|假如|先算|算一下)", text)
    )
    if marker and not trial and text in ("没吃", "没有吃", "不吃了"):
        return result("skip", meal=slot)
    if not trial and text in ("吃了", "我吃了", "已经吃了", "确认", "确认入账"):
        trials = {
            e["groupId"]: e["id"]
            for e in s["entries"]
            if e["day"] == day and e["status"] == "trial"
        }
        return (
            result("confirm", entryId=next(iter(trials.values())))
            if len(trials) == 1
            else result("clarify", question="请核对待确认的试算。")
        )

    def save(f, entry=None):
        if form.get("queryOnly") == "true":
            return result(
                "answer", text=f"{f['name']} 约 {f['nutrition']['kcal']} kcal"
            )
        return result(
            "save",
            changes=[{"food": f, "entryId": entry}],
            status="trial" if trial else "recorded",
        )

    def amount_unit(x):
        n = float(x[1])
        require(0 < n <= 50000)
        return n, {"克": "g", "毫升": "mL", "ml": "mL"}.get(x[2].lower(), x[2].lower())

    amt = r"(\d+(?:\.\d+)?)\s*(克|毫升|" + "|".join(UNITS) + ")"
    edit = re.fullmatch("(.+?)(?:改成|更正为|改为|改到) *" + amt, text, re.IGNORECASE)
    if edit:
        if trial:
            return result("clarify", question="试算不能修改记录。")
        n, u = amount_unit([None, edit[2], edit[3]])
        rows = [
            e
            for e in recorded(s, day)
            if (not marker and mode != "amend" or e["meal"] == slot)
            and e["unit"] == u
            and edit[1].strip() in (e["name"], e["name"].lstrip("生熟"))
        ]
        if len(rows) > 1:
            return result(
                "select",
                entryIds=[e["id"] for e in rows],
                amount=n,
                question="请选择要修改的一笔。",
            )
        if not rows or not rows[0]["amount"]:
            return result("clarify", question="未找到同单位的记录。")
        f = rows[0].copy()
        f.setdefault(
            "basis", {"amount": f["amount"], "unit": u, "nutrition": f["nutrition"]}
        )
        f.update(nutrition=convert(f["basis"], n, u), amount=n, explicitAmount=True)
        slot = f["meal"]
        return save(f, f["id"])
    text = re.sub("^(?:如果我?吃|试算:?|算一下|我又吃了|又吃了|吃了) *", "", text)
    f = {
        "weight": "unknown",
        "category": "food",
        "explicitAmount": True,
        "source": "estimate",
        "note": "按常见份量估算。",
    }
    count_text = re.sub(
        r"^[一二三四五六七八九十两](?=个|颗|粒|份|杯|瓶|碗|勺|片|块|袋|包|根|条|盒|罐)",
        lambda m: str("零一二三四五六七八九十".index(m[0].replace("两", "二"))),
        text,
    )
    count = re.search(amt, count_text, re.IGNORECASE)
    if count:
        n, u = amount_unit(count)
        title = key(count_text[: count.start()] + count_text[count.end() :])
        matches = [p for p in s["products"] if key(p["name"]) == title] or [
            p for p in s["products"] if title in map(key, p["aliases"])
        ]
        if len(matches) == 1:
            p = matches[0]
            target = p["basis"].get("portion", {}).get("unit", p["basis"]["unit"])
            if u in ("个", "颗", "粒") and target in ("颗", "粒"):
                u = target
            return save(
                {
                    **f,
                    **p,
                    "amount": n,
                    "unit": u,
                    "fromLibrary": True,
                    "nutrition": convert(p["basis"], n, u),
                }
            )
        if not matches and is_plain_rice(title) and u == "g":
            b = {
                "amount": 100,
                "unit": "g",
                "nutrition": PER_100G,
            }
            return save(
                {
                    **f,
                    "weight": "cooked",
                    "name": "熟米饭",
                    "note": NOTE,
                    "amount": n,
                    "unit": u,
                    "basis": b,
                    "nutrition": convert(b, n, u),
                }
            )
        if not matches and u == "g" and (matched := serving(title, n, s)):
            return save(matched)
    coffee = re.fullmatch("(一杯|大杯|中杯|小杯)?(冰|热)?(美式|美式咖啡|黑咖啡)", text)
    if coffee or re.fullmatch(
        "(一瓶|一杯)?(白开水|白水|纯净水|矿泉水)(一瓶|一杯)?", text
    ):
        return save(
            {
                **f,
                "name": ("大杯美式" if text.startswith("大杯") else "美式咖啡")
                if coffee
                else "饮用水",
                "amount": 1,
                "unit": "瓶" if "瓶" in text else "杯",
                "category": "drink",
                "nutrition": {
                    "kcal": 5 if coffee else 0,
                    "carbs": 0,
                    "protein": None if coffee else 0,
                    "fat": 0,
                },
            }
        )
    return None
