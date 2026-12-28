import { Beef, ChevronRight, Droplet, Flame, Wheat } from "lucide-react";
import { nutritionFields, type Entry, type Nutrition } from "@/lib/journal";
import { numberText, nutritionText, summary } from "@/lib/presentation";

const icons = { kcal: Flame, carbs: Wheat, protein: Beef, fat: Droplet };

function Progress({ total, goal }: { total: number | null; goal: number | null }) {
  const percent = goal && total ? Math.min(total / goal * 100, 100) : 0;
  return <div className="meter" aria-hidden><span style={{ width: percent + "%" }} /></div>;
}

export function Summary({ entries, goals, openGoals }: {
  entries: Entry[]; goals: Nutrition; openGoals: () => void;
}) {
  const { totals, value, missing, estimated } = summary(entries);
  const calories = value("kcal");
  return <>
    <section className="summary" aria-label="摄入概览">
      <div className="energy">
        <div>
          <h2><Flame size={23} fill="#ff935c" />摄入热量</h2>
          <div className="energy-value" data-long={calories.length > 5}><strong>{calories}</strong> kcal</div>
          {goals.kcal !== null && <Progress total={totals.kcal} goal={goals.kcal} />}
          <button className="energy-goal" onClick={openGoals}>
            {goals.kcal === null ? "设置每日目标" : "目标 " + nutritionText("kcal", goals.kcal) + " kcal"}<ChevronRight size={15} />
          </button>
        </div>
        <img className="mascot" src="/art/walk.svg" alt="" />
      </div>
      <div className="macros">
        {nutritionFields.slice(1).map(({ key, label, unit }) => {
          const Icon = icons[key];
          const amount = value(key);
          return <div className={"macro " + key} key={key}>
            <div className="metric-title"><span><Icon size={19} /></span>{label}</div>
            <div className="metric-value" data-long={amount.length > 5}>
              <strong>{amount.replace(/\*$/, "")}{amount.endsWith("*") && <sup>*</sup>}</strong> {unit}
            </div>
            <Progress total={totals[key]} goal={goals[key]} />
            <div className="metric-goal">{goals[key] === null ? "未设置" : "目标 " + numberText(goals[key])}</div>
          </div>;
        })}
      </div>
    </section>
    {(estimated || missing.length > 0) && <p className="summary-note">
      {estimated && "含估算值"}{estimated && missing.length > 0 && " · "}
      {missing.length > 0 && "部分数据缺失，* 仅含已知小计"}
    </p>}
  </>;
}
