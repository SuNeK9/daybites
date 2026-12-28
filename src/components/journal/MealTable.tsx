import { useState } from "react";
import { ChartNoAxesColumn, ExternalLink, Pencil, Trash2 } from "lucide-react";
import { beijingDate, estimatedPortion, nutritionFields, weightLabels, type Entry, type Nutrition } from "@/lib/journal";
import { amountText, numberText, nutritionText, summary } from "@/lib/presentation";
import { calculation, foodSource, mealAnalysis } from "@/lib/meal-analysis";
import { ResearchNote } from "../ResearchNote";

function Cell({ value }: { value: string }) {
  const text = value.replaceAll(",", "").replace("未知", "—");
  return <td data-length={text.length >= 7 ? "long" : text.length >= 5 ? "medium" : undefined}>{text}</td>;
}

function shortSource(item: Entry) {
  if (estimatedPortion(item)) return "单重估算";
  if (item.source === "estimate" || !item.explicitAmount && !item.official) return "估算";
  if (item.fromLibrary) return "食品库";
  return item.official ? "官网" : item.source === "label" ? "标签" : "手动";
}

export function Evidence({ entry }: { entry: Entry }) {
  const { official, basis, note } = entry;
  const equation = calculation(entry);
  return <>
    {equation && <p>{equation}</p>}
    {note && !(entry.fromLibrary && note.startsWith("沿用我的食品库") && equation) && <p>{note}</p>}
    {basis && entry.source === "label" && <p className="muted">{nutritionFields.slice(1).map(({ key, label, unit }) =>
      label + " " + numberText(basis.nutrition[key]) + (basis.nutrition[key] === null ? "" : unit)).join("，")}（每 {basis.amount} {basis.unit}）</p>}
    <ResearchNote research={entry.research} />
    {official && !entry.research?.sources.some(s => s.url === official.url) && <a className="source-link" href={official.url} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">
      查看官网营养表 <ExternalLink size={13} /> · {beijingDate(new Date(official.checkedAt))}</a>}
  </>;
}

export function MealTable({ items, goals, edit, remove, initialId }: {
  items: Entry[]; goals: Nutrition; initialId?: string; edit: (entry: Entry) => void; remove: (entry: Entry) => void;
}) {
  const [selected, setSelected] = useState(initialId ?? items.at(-1)?.id);
  const active = items.find(item => item.id === selected) ?? items[0];
  const { value } = summary(items);
  const { insight, gaps, uncertainty } = mealAnalysis(items, goals);
  return <div className="meal-report">
    <div className="meal-grid">
      <table aria-label="本餐营养明细">
        <thead><tr><th>食物与份量</th>{nutritionFields.map(({ key, label, unit }) =>
          <th key={key}>{label}<small>{unit}</small></th>)}</tr></thead>
        <tbody>{items.map(item => <tr key={item.id} data-selected={active.id === item.id}>
          <th scope="row">
            <button aria-pressed={active.id === item.id} aria-label={"查看" + item.name + "依据"} onClick={() => setSelected(item.id)}>
              {item.name}<small>{amountText(item)}<span className="weight">{weightLabels[item.weight]}</span> · {shortSource(item)}</small>
            </button>
          </th>
          {nutritionFields.map(({ key }) => <Cell key={key} value={nutritionText(key, item.nutrition[key])} />)}
        </tr>)}</tbody>
        <tfoot><tr><th>本餐合计</th>{nutritionFields.map(({ key }) =>
          <Cell key={key} value={value(key)} />)}</tr></tfoot>
      </table>
    </div>
    <section className="meal-insight">
      <h3><ChartNoAxesColumn size={17} />本餐分析</h3>
      <p>{insight}</p>
      {uncertainty && <p>{uncertainty}</p>}
      {gaps && <p className="muted">{gaps}</p>}
    </section>
    <section className="meal-evidence" aria-live="polite">
      <div className="spread">
        <div className="grow"><h3>{active.name}</h3><p className="muted">{foodSource(active)} {weightLabels[active.weight]}</p></div>
        <button className="icon-button" aria-label={"编辑" + active.name} onClick={() => edit(active)}><Pencil size={17} /></button>
        <button className="icon-button" aria-label={"删除" + active.name} onClick={() => remove(active)}><Trash2 size={17} /></button>
      </div>
      <Evidence entry={active} />
      {!active.note && !active.basis && <p>按手动填写的本次摄入总量记录。</p>}
      {items.length > 1 && <p className="hint">点表格中的食物，可查看依据或修改记录。</p>}
    </section>
  </div>;
}
