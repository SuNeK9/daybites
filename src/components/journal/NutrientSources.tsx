import { useState } from "react";
import { ChartNoAxesColumn, ChevronDown } from "lucide-react";
import { dayProgress } from "@/lib/day-progress";
import { basisFactor, type Entry, type LedgerView, type Nutrition } from "@/lib/journal";
import { foodSource } from "@/lib/meal-analysis";
import { amountText, mealName, numberText, nutritionText } from "@/lib/presentation";

type Field = keyof Nutrition;

function sourceHint(food: Entry, field: Field, unit: string) {
  if (field === "sodiumMg" && food.partialSoup) return "汤汁摄入不明，钠未计入合计";
  if (food.nutrition[field] == null) return "该项没有记录";
  const origin = foodSource(food);
  const { basis, amount } = food;
  if (!basis || !amount) return origin + (food.source === "label" ? " · 未保留原换算基准" : "");
  const per = basis.nutrition[field];
  if (per == null) return "该项为补充估算，原换算基准缺失";
  const factor = basisFactor(basis, amount, food.unit);
  if (factor == null) return origin + " · 换算单位不一致";
  const hint = "每 " + numberText(basis.amount) + " " + basis.unit + " 含 " + numberText(per) + " " + unit;
  const portion = basis.portion?.unit === food.unit
    ? " · 每" + food.unit + " " + numberText(basis.portion.size) + " " + basis.unit
    : "";
  return origin + " · " + hint + portion;
}

export function NutrientSources({ view, items }: { view: LedgerView; items: Entry[] }) {
  const [selected, select] = useState<Field>("sodiumMg");
  const all = dayProgress(items, view.goals, view.metrics);
  const { amount, missing, unit, label } = all.find(r => r.key === selected)!;
  const rank = (e: Entry) => e.nutrition[selected] ?? -1;
  const ordered = [...items].sort((a, b) => rank(b) - rank(a));
  const leading = amount && amount > 0 ? ordered[0] : undefined;
  return <details className="nutrient-sources">
    <summary><ChartNoAxesColumn size={17} aria-hidden />查看营养来源<ChevronDown size={16} aria-hidden /></summary>
    <div className="source-pick" role="group" aria-label="选择营养项">
      {all.map(({ key, label }) => <button key={key} type="button" aria-pressed={key === selected}
        onClick={() => select(key)}>{label}</button>)}
    </div>
    <p className="source-total">{label}{missing ? "已知" : ""}合计
      <strong>{amount == null ? "未知" : nutritionText(selected,amount) + " " + unit}</strong>
    </p>
    {!!missing && <p className="source-note">{missing} 项缺失，未按 0 计算。</p>}
    <ol>{ordered.map(food => {
      const value = food.nutrition[selected];
      const share = value != null && amount && amount > 0 ? Math.min(100, value / amount * 100) : null;
      return <li key={food.id}>
        <div className="source-line"><span>{mealName(food.meal)} · {food.name}</span>
          <strong>{value == null ? "未知" : nutritionText(selected,value) + " " + unit}</strong></div>
        {share != null && <div className="source-line source-share">
          <span aria-hidden><i data-leading={food === leading} style={{width: share + "%"}} /></span>
          <small>{numberText(share)}%</small>
        </div>}
        <p className="source-note">{amountText(food)} · {sourceHint(food,selected,unit)}</p>
      </li>;
    })}</ol>
    {selected === "sodiumMg" && <p className="source-note">钠按账本中的毫克数合计。调料用量、剩汤和估算份量会影响实际摄入。</p>}
  </details>;
}
