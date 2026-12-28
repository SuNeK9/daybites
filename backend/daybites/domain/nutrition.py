"""A projection over recorded rows. Values are totals as entered, not a second estimate."""

import math
import re

FIELDS = {
    "kcal": ("热量", "kcal", "热量|卡路里|大卡"),
    "carbs": ("碳水", "g", "碳水"),
    "protein": ("蛋白质", "g", "蛋白质|蛋白(?!粉)"),
    "fat": ("脂肪", "g", "脂肪"),
    "sodiumMg": ("钠", "mg", "钠"),
    "fiberG": ("膳食纤维", "g", "纤维"),
}
SOURCE = {
    "estimate": "估算",
    "label": "营养标签",
    "official": "官网",
    "manual": "手动记录",
}
SKIP = re.compile(
    "如果|假设|假如|可以吃|还能|建议|健康|怎么办|对身体|危险|有没有事|推荐|试算|补记|少记|修改|换成|改成|记上|帮我记|不要记|加上|移到|删掉|最近|这周|一周|几天|对比|目标|上限是多少|应该|可以吗|会不会"
)
QUERY = re.compile(
    "为什么|怎么(会|这么|有)|多少|多高|哪[里些个道餐项]|来源|来自|合计|汇总|贡献|明细|分布|分析|怎么来的|这么[高多]|那么[多高]|算的|算出来|占比|排[行名]|超了|超标|查一下|看一下|看看"
)


def aggregate(nutritions):
    items = list(nutritions)
    totals = {}
    missing = {}
    for key in FIELDS:
        known = [n[key] for n in items if n.get(key) is not None]
        totals[key] = (
            None if items and not known else math.floor(sum(known) * 100 + 0.5) / 100
        )
        missing[key] = len(items) - len(known)
    return {"count": len(items), "totals": totals, "missing": missing}


def daily(entries):
    return aggregate(e["nutrition"] for e in entries if e["status"] == "recorded")


def format_value(value):
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def attribution(row, key, unit):
    if row.get("partialSoup") and key == "sodiumMg":
        return "汤汁摄入不明"
    if row["nutrition"].get(key) is None:
        return "缺少数据"
    source = SOURCE[row["source"]]
    if row.get("fromLibrary"):
        source = "食品库 · " + source
    basis = row.get("basis")
    if basis and (v := basis["nutrition"].get(key)) is not None:
        return f"{source}，每 {basis['amount']:g} {basis['unit']} 含 {format_value(v)} {unit}"
    if basis:
        return "该项为补充估算，原基准缺失"
    return source + ("，未保留原换算基准" if row["source"] == "label" else "")


def breakdown(text, day, entries, labels):
    """Respond only to supported ledger questions. Do not swallow meal/correction text."""
    if SKIP.search(text) or not QUERY.search(text):
        return None
    keys = [k for k, (_, _, pattern) in FIELDS.items() if re.search(pattern, text)]
    if not keys or re.search(
        "对吗|准确|合理|要不要|能不能|能吃|可以喝|怎么吃|还剩|剩下|吃了.*[克份勺盒]|不对|喝了.*[盒杯瓶]",
        text,
    ):
        return None
    meals = [key for key, label in labels.items() if label in text]
    rows = [
        r
        for r in entries
        if r["day"] == day
        and r["status"] == "recorded"
        and (not meals or r["meal"] in meals)
    ]
    named = [r for r in rows if r["name"] in text]
    if named:
        rows = named
    if not rows:
        return {
            "action": "keep",
            "foods": [],
            "reply": f"{day} 还没有符合条件的已确认记录。",
        }
    report = daily(rows)
    output = [day + " · " + "、".join(labels[k] for k in meals) if meals else day]
    for key in keys:
        title, unit, _ = FIELDS[key]
        total = report["totals"][key]
        missing = report["missing"][key]
        known = "已知" if missing else ""
        output.append(
            f"{title}{known}合计 {format_value(total)} {unit}"
            if total is not None
            else f"{title}未知"
        )
        if missing:
            output.append(f"{missing} 项缺失，未按 0 计算。")
        ranked = sorted(
            rows,
            key=lambda e: (
                e["nutrition"].get(key) is None,
                -(e["nutrition"].get(key) or 0),
            ),
        )
        for r in ranked[:15]:
            amount = r["nutrition"].get(key)
            contribution = (
                f"{format_value(amount)} {unit}" if amount is not None else "未知"
            )
            if total and amount is not None:
                contribution += f"（{amount / total:.1%}）"
            weight = f" {r['amount']:g} {r['unit']}" if r.get("amount") else ""
            output.append(
                f"{labels[r['meal']]} · {r['name']}{weight}　{contribution} · {attribution(r, key, unit)}"
            )
        if len(ranked) > 15:
            output.append("其余项目可在账本的营养来源中查看。")
    if "sodiumMg" in keys:
        output.append(
            "钠按账本中的毫克数相加。调料用量、剩汤和估算份量会影响实际摄入。"
        )
    return {
        "action": "keep",
        "foods": [],
        "reply": "\n".join(output),
        "metrics": report,
    }
