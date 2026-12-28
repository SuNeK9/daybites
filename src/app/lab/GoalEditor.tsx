import { useState } from "react";
import { NutritionFields } from "@/components/record/FoodEditor";
import { type DailyGoals } from "@/lib/journal";
import { defaultLimits } from "@/lib/day-progress";
import { goalPlan, type GoalMode } from "@/lib/goal-plan";

export function GoalEditor({ goals, save }: { goals: DailyGoals; save: (v: DailyGoals) => void }) {
  const [draft, setDraft] = useState({ ...defaultLimits, ...goals });
  const [mode, setMode] = useState<GoalMode>("维持体重");
  const [sex, setSex] = useState("");
  const [height, setHeight] = useState("");
  const [weight, setWeight] = useState("");
  const [age, setAge] = useState("");
  const [activity, setActivity] = useState(1.5);
  const plan = goalPlan(+height, +weight, +age, sex, activity, mode);
  const mismatch = plan && (mode === "增肌" ? plan.goals.kcal <= plan.maintenance :
    mode === "减脂" && plan.goals.kcal >= plan.maintenance);
  return <div className="stack">
    <section className="goal-guide stack">
      <strong>帮我算目标</strong>
      <small>适用于一般成年人。身体信息仅在本页计算，也可跳过，直接填写下方目标。</small>
      <div className="nutrition-fields">
        <label>身高 <small>cm</small><input type="number" inputMode="decimal" placeholder="如 175" value={height} onChange={e => setHeight(e.target.value)} /></label>
        <label>体重 <small>kg</small><input type="number" inputMode="decimal" placeholder="如 70" value={weight} onChange={e => setWeight(e.target.value)} /></label>
        <label>年龄 <small>岁</small><input type="number" inputMode="numeric" placeholder="满 18 岁" value={age} onChange={e => setAge(e.target.value)} /></label>
        <label>公式性别<select value={sex} onChange={e => setSex(e.target.value)}>
          <option value="">请选择</option><option>男</option><option>女</option>
        </select></label>
      </div>
      <label>日常活动量<select value={activity} onChange={e => setActivity(+e.target.value)}>
        <option value="1.5">较少 · 久坐为主</option>
        <option value="1.75">中等 · 经常走动或锻炼</option>
        <option value="2.1">较高 · 高强度体力活动</option>
      </select></label>
      <div className="goal-modes">
        {(["增肌","维持体重","减脂"] as const).map(m => <button key={m} type="button"
          aria-pressed={m === mode} onClick={() => setMode(m)}>{m}</button>)}
      </div>
      <p>{mode === "维持体重" ? "按全天消耗估算，碳水、蛋白质、脂肪分别占热量的 55%、20%、25%。" :
        "每公斤体重配 " + (mode === "增肌" ? 4 : 2) + " g 碳水、2 g 蛋白质，每天脂肪 60 g。热量按三项合计。"}</p>
      {plan ? <>
        <div>基础代谢参考值 <strong>{plan.resting} kcal/天</strong><br />
          全天消耗约 {plan.maintenance} kcal（静息消耗 × {activity}）</div>
        <div>模板合计 <strong>{plan.goals.kcal} kcal</strong><br />
          碳水 {plan.goals.carbs} g · 蛋白质 {plan.goals.protein} g · 脂肪 {plan.goals.fat} g</div>
        {plan.goals.kcal < plan.resting ? <p className="goal-warning">模板热量低于估算静息消耗，请先核对并调整，避免直接照搬。</p> :
          mismatch && <p className="goal-warning">这组克数未形成预期的热量{mode === "增肌" ? "盈余" : "缺口"}，请结合实际活动量调整。</p>}
        <button type="button" className="secondary" onClick={() => setDraft({ ...draft, ...plan.goals })}>填入下方目标</button>
      </> : <small>{height && weight && age && sex ? "请核对身高、体重和年龄（18–100 周岁）。" : "填完四项信息即可查看估算结果。"}</small>}
      <small><a href="https://www.ncbi.nlm.nih.gov/books/NBK278991/table/diet-treatment-obes.table12est/" target="_blank" rel="noreferrer">Mifflin–St Jeor 公式</a>估算静息消耗。饮食模板可调整，孕哺期或有肾脏等疾病请咨询专业人员。</small>
    </section>
    <form className="stack" onSubmit={e => { e.preventDefault(); save(draft); }}>
      <strong>每日摄入目标</strong>
      <NutritionFields value={draft} onChange={v => setDraft({ ...draft, ...v })} placeholder="未设置" />
      <div className="nutrition-fields">
        {(["sodiumLimitMg","fiberMinimumG"] as const).map(k => <label key={k}>{k === "sodiumLimitMg" ? "钠 <" : "膳食纤维 ≥"} <small>{k === "sodiumLimitMg" ? "mg" : "g"}</small>
          <input type="number" min="0" max="100000" step="any" inputMode="decimal" value={draft[k] ?? ""} placeholder="未设置"
            onChange={e => setDraft({ ...draft, [k]: e.target.value === "" ? null : +e.target.value })} /></label>)}
      </div>
      <small>所有日期共用，留空表示不设目标。钠按上限计算，膳食纤维按最低目标计算。</small>
      <button className="primary">保存目标</button>
    </form>
  </div>;
}
