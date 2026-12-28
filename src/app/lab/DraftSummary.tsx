import { ChevronDown } from "lucide-react";
import { dayProgress } from "@/lib/day-progress";
import { emptyNutrition, type Food } from "@/lib/journal";
import { nutritionText } from "@/lib/presentation";

export function DraftSummary({ foods, date, folded, toggle }: {
  foods: Food[]; date: string; folded: boolean; toggle: () => void;
}) {
  const [energy, ...nutrients] = dayProgress(foods, emptyNutrition);
  const partial = [energy, ...nutrients].some(row => row.missing && row.amount != null);
  return <>
    <button type="button" className="draft-toggle" aria-expanded={!folded} onClick={toggle}>
      <span className="draft-badge">待确认</span>
      <span>{date} · {foods.length} 项</span>
      <b>{energy.amount != null ? "约 " + Math.round(energy.amount) + " kcal" + (energy.missing ? "*" : "") : "热量未知"}</b>
      <ChevronDown size={16} />
    </button>
    {!folded && <div className="draft-nutrients">
      {nutrients.map(({ key, label, amount, unit, missing }) =>
        <span key={key} data-nutrient={key}>
          {label}
          <b>{amount == null ? "—" : nutritionText(key, amount) + unit + (missing ? "*" : "")}</b>
        </span>)}
      {partial && <small>* 仅合计已知值</small>}
    </div>}
  </>;
}
