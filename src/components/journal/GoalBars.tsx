import { dayProgress } from "@/lib/day-progress";
import { emptyNutrition, type LedgerView } from "@/lib/journal";
import { recorded } from "@/lib/lab";
import { nutritionText } from "@/lib/presentation";
import "./goal-bars.css";

export function GoalBars({ view, compact = false }: { view?: LedgerView; compact?: boolean }) {
  const all = dayProgress(recorded(view), view?.goals ?? emptyNutrition, view?.metrics);
  const rows = compact ? all.filter(row => row.key === "kcal" || row.key === "protein") : all;
  return <span className={compact ? "goal-bars compact-goals" : "goal-bars"}>
    {rows.map(({ key, label, goal, unit, amount, missing, ratio, atLimit }) => {
      const value = view && amount != null ? nutritionText(key, amount) : "—";
      const target = goal == null ? "—" : nutritionText(key, goal);
      const title = key === "sodiumMg" ? "钠上限" : label;
      const partial = missing > 0 && amount != null;
      return <span key={key} data-nutrient={key} data-limit={atLimit} className="goal-stat">
        <span className="goal-label">{title}{partial && "*"} <span>{unit}</span></span>
        <span className="goal-values"><b>{value}</b>{(!compact || goal != null) && " / " + target}</span>
        <span className="goal-track" aria-hidden="true">
          <span style={{width: Math.min(1, view ? ratio ?? 0 : 0) * 100 + "%"}} />
        </span>
      </span>;
    })}
    {!compact && rows.some(row => row.missing) && <span className="goal-note">* 仅合计已知值，缺失值不计为零</span>}
  </span>;
}
