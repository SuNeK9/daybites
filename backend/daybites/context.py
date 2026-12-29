import json
import re
from datetime import date

from .domain.nutrition import aggregate
from .schema import Request, Snapshot, Turn

LIMIT = 144000
MEALS = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐", "snack": "加餐"}
MARKER = re.compile(
    "早餐|早饭|早上|早晨|今早|昨早|午餐(?!肉)|午饭|中午|晚餐|晚饭|晚上|今晚|昨晚|加餐|夜宵|宵夜|下午茶|练后|训练后|健完身(?:之后|后)?|健身后|吃完饭又|饭后又|饭后加餐"
)


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def history(
    saved: list[Turn],
    recent: list[Turn],
    day: date,
    limit: int = LIMIT,
    *,
    max_turns=None,
):
    seen = set()
    turns = []
    for t in [*saved, *recent]:
        if t.day != day or (t.id and t.id in seen):
            continue
        if t.id:
            seen.add(t.id)
        turns.append(t)
    lines = []
    for t in reversed(turns[-max_turns:] if max_turns else turns):
        row = {"用户": t.ask, "回复": t.answer}
        if t.photoText:
            row["照片解析（当时估计）"] = t.photoText
        if t.snapshot is not None:
            row["当时明细"] = t.snapshot
        line = encode(row)
        limit -= len(line.encode("utf-16-le")) // 2 + 1
        if limit < 0:
            break
        lines.append(line)
    return "\n".join(reversed(lines))


def sections(text: str):
    marks = list(MARKER.finditer(text))
    if len(marks) < 2:
        return []
    result = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        part = text[m.end() : end].strip(" \r\n\t，,:：。")
        skipped = bool(
            re.search(r"(?:没吃|没喝|跳过|不吃)了?$", text[: m.start()])
            or re.fullmatch(
                r"(?:我|都|也)?(?:没吃|没喝|不吃|没有吃|没用餐|跳过|没吃饭|没吃东西|空腹|无)(?:了|的)?",
                part,
            )
        )
        if not part and not skipped:
            continue
        word = m.group()
        meal = (
            "breakfast"
            if "早" in word
            else "lunch"
            if "午" in word and word != "下午茶"
            else "dinner"
            if "晚" in word
            else "snack"
        )
        result.append(
            {
                "meal": meal,
                "skipped": skipped,
                "text": "没吃" if skipped else part,
                "photo": bool(re.search("图|照片|拍的", part)),
            }
        )
    return result


def consult(text: str):
    text = text.strip()
    if (
        re.match(
            "^(?:能不能|可不可以|可以|能否)(?:帮我|请你|麻烦你)?(?:把|将|帮我改)", text
        )
        and re.search("换成|替换|改成|改为|移到|移至|删掉|删除", text)
        and not re.search(
            "如果|假设|要是|怎么样|差多少|多少热量|合适|建议|会不会", text
        )
    ):
        return False
    if re.match(
        "如果|假如|假设|要是|要不要|建议|能不能|可不可以|可以把|考虑|打算", text
    ):
        return True
    if re.search("[，,。：: ](?:如果|假如|假设|要是)", text) and not re.search(
        "实际吃了|帮我记", text
    ):
        return True
    if re.search(
        "没吃|没喝|只吃了|只喝了|实际吃了|实际喝了|删掉|删除|移除|清空草稿|放弃草稿",
        text,
    ) and not re.search("如果|假如|假设|要是|是不是", text):
        return False
    if re.search("帮我记|记一[笔下]|记入|补记|录入|更新草稿", text):
        return False
    if re.search(
        r"(?:你自己|直接|按图|按照片)估(?:算)?(?:一下)?[吧啊呀呢啦？?！!。]*$", text
    ) and not re.search(
        "不要估|别估|不用估|不用你|不要你|不想|能不能|可以吗|能否", text
    ):
        return False
    return bool(
        re.search(
            "饮食总结|总结今天|总结这周|周报|五种营养素|营养成分有|营养素含量|怎么吃|怎么选|如何吃|怎么安排|吃什么|吃点啥|吃啥|怎么搭配|如何搭配|搭配建议|够不够|合不合理|能不能吃|可不可以吃|怎么补|如何补|还能吃|吃多了吗|均衡吗|合理吗|够吗|够了[吗没]|达标[了没吗]|还差|还缺|缺什么|有何建议|建议吃|推荐|建议|评价|点评|分析一下|营养分析|食谱|饮食建议|适合我|多少热量|多少卡路里|多少蛋白质|蛋白质.{0,6}(?:多少|够|超|不足)|[?？]$",
            text,
        )
        and not re.search(
            "改成|改为|减到|加到|减半|去掉|加上|换成|再加|高估|低估|偏高估|偏低估", text
        )
    )


def summary(state: Snapshot, day: date):
    entries = [e for e in state.entries if e.day == day and e.status == "recorded"]
    stats = aggregate(e.nutrition.model_dump() for e in entries)
    totals = stats["totals"]
    missing = [k for k, count in stats["missing"].items() if count]
    rows = [
        {
            "行号": i,
            "餐次": MEALS[e.meal],
            "名称": e.name,
            "数量": e.amount,
            "单位": e.unit,
            **({"记录说明": e.note} if e.note else {}),
            **e.nutrition.model_dump(exclude_unset=True),
        }
        for i, e in enumerate(entries, 1)
    ]
    return {
        "日期": day.isoformat(),
        "已记食物数": len(entries),
        "已知合计": totals,
        "数据不全": missing,
        "已入账明细": rows,
        "目标": {"sodiumLimitMg": 2000, "fiberMinimumG": 25, **state.goals},
    }


def build(req: Request, state: Snapshot, *, part_of=None, readonly=None):
    day_summary = summary(state, req.day)
    if readonly is None:
        readonly = consult(req.text)
    ctx = {
        "食品勺重换算": [m.model_dump() for m in state.measures],
        "个人菜名词表": [d.name for d in state.dishes],
        "做法与默认份量": [
            [d.name, d.recipe, d.serving.model_dump() if d.serving else None]
            for d in state.dishes
            if d.fixed and (d.serving or d.recipe)
        ],
        "固定做法每百克": [
            [d.name, d.fixed.model_dump(exclude_unset=True)]
            for d in state.dishes
            if d.fixed
        ],
        "营养库索引": [
            [p.name, *p.aliases] for p in state.products if p.source == "label"
        ],
        "已确认饮食习惯": state.habits,
        "分餐线索": sections(req.text) if not req.draft and not readonly else None,
        "模式": "只读咨询" if readonly else "按本次意图判断",
        "允许改账": not readonly
        and req.day == req.windowDay
        and bool(day_summary["已入账明细"]),
        "允许查询后批量预览": False,
        "待确认修改": req.pendingEdit,
        "当日汇总": day_summary,
        "对话日期": req.windowDay.isoformat(),
        "目标日期": req.day.isoformat(),
        "当天对话": history(state.saved, req.recent, req.windowDay, 12000, max_turns=12)
        if part_of
        else history(state.saved, req.recent, req.windowDay),
        "整餐原文（仅供理解本项）": part_of,
        "另起一餐": req.newMeal,
        "草稿日期": req.draftDay.isoformat() if req.draftDay else None,
        "草稿餐次": req.draftMeal,
        "当前时间": req.localTime,
        "草稿": [
            {
                **d.model_dump(
                    include={"name", "amount", "unit", "note", "partialSoup"},
                    exclude_none=True,
                ),
                **({"meal": d.mealHint} if d.mealHint else {}),
                **d.nutrition.model_dump(exclude_unset=True),
            }
            for d in req.draft
        ],
        "本次": req.text,
    }
    sizes = [
        f"{p.name} 每{b.portionUnit} {b.portionSize:g} {b.unit}"
        for p in state.products
        if (b := p.basis)
        and b.portionUnit
        and b.portionSize
        and any(n in req.text for n in [p.name, *p.aliases])
    ]
    if sizes:
        ctx["食品库规格（按件时优先，明确克数或容量以用户为准）"] = sizes
    if not ctx["分餐线索"]:
        ctx.pop("分餐线索")
    return {k: v for k, v in ctx.items() if v is not None}
