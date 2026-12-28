import { Evidence, MealTable } from "./MealTable";
import { foodSource } from "@/lib/meal-analysis";
import { Camera, Pencil, Plus, Trash2, Undo2 } from "lucide-react";
import { categoryLabels, nutritionFields, weightLabels, type Nutrition, type Entry, type Meal } from "@/lib/journal";
import { amountText, mealName, nutritionText, summary, type MealGroup } from "@/lib/presentation";

type EntryActions = { edit: (entry: Entry) => void; remove: (entry: Entry) => void };
type MealActions = { add: (meal: Meal, amend?: boolean) => void; detail: (meal: Meal) => void };

export function MealList({ groups, undo, edit, add, detail }: MealActions & {
  groups: MealGroup[]; undo?: () => void; edit: EntryActions["edit"];
}) {
  return <section>
    <div className="section-title">
      <h2>餐次记录</h2>
      {undo && <button className="link" onClick={undo}><Undo2 size={16} />撤销上一步</button>}
    </div>
    <div className="meal-list">
      {groups.map(({ id, label, items, skipped }) => {
        const hasItems = items.length > 0;
        return <article key={id} className="meal">
          <div className="meal-row">
            <button className="meal-main" onClick={() => detail(id)} aria-label={label + "详情"}>
              <img src={"/art/" + id + ".svg"} width="70" height="62" alt="" />
              <div className="meal-name">
                <h3>{label}</h3>
                {!hasItems && <span>{skipped ? "未吃" : "未记录"}</span>}
              </div>
              {hasItems && <span className="meal-kcal"><b>{summary(items).value("kcal")}</b> kcal</span>}
            </button>
            <button className="round-add" aria-label={"记录" + label} onClick={() => add(id)}><Plus size={20} strokeWidth={2.4} /></button>
          </div>
          {hasItems && <p className="meal-foods">
            {items.map((item, index) => <button key={item.id} onClick={() => edit(item)}
              aria-label={"编辑" + item.name + " " + amountText(item)}>
              <span>{item.name}</span>{index < items.length - 1 && "、"}
            </button>)}
          </p>}
        </article>;
      })}
    </div>
  </section>;
}

export function EntryDetail({ entry, edit, remove }: EntryActions & { entry: Entry }) {
  return <div className="entry-detail stack">
    <div className="spread">
      <div><h3>{entry.name}</h3><p className="muted">{amountText(entry)} {weightLabels[entry.weight]} · {categoryLabels[entry.category]} · {foodSource(entry)}</p></div>
      <div className="row">
        <button className="icon-button" aria-label={"编辑" + entry.name} onClick={() => edit(entry)}><Pencil size={18} /></button>
        <button className="icon-button" aria-label={"删除" + entry.name} onClick={() => remove(entry)}><Trash2 size={18} /></button>
      </div>
    </div>
    <div className="nutrition-row">{nutritionFields.map(({ key, label, unit }) => <div key={key}>
      <span>{label}</span><b>{nutritionText(key, entry.nutrition[key])}</b><span>{unit}</span>
    </div>)}</div>
    <Evidence entry={entry} />
  </div>;
}

export function MealDetail({ group, goals, add, skip, initialId, ...actions }: EntryActions & {
  group: MealGroup; goals: Nutrition; initialId?: string; add: MealActions["add"]; skip: () => void;
}) {
  return <div className="stack">
    {group.items.length ? <MealTable initialId={initialId} items={group.items} goals={goals} {...actions} /> : <div className="empty"><img src={"/art/" + group.id + ".svg"} alt="" width="92" />
      <h3>{group.skipped ? "这餐未吃" : "这餐还没有记录"}</h3></div>}
    <div className="row equal">
      {group.items.length ? <button className="secondary" onClick={() => add(group.id, true)}><Camera size={18} />补图或更正</button>
        : <button className="secondary" onClick={skip}>{group.skipped ? "取消未吃" : "标为未吃"}</button>}
      <button className="primary" onClick={() => add(group.id)}><Plus size={18} />{group.items.length ? "另记一笔" : "记一笔"}</button>
    </div>
  </div>;
}

export function TrialList({ groups, confirm, ...actions }: EntryActions & { groups: Entry[][]; confirm: (entry: Entry) => void }) {
  if (!groups.length) return null;
  return <section>
    <div className="section-title"><h2>待确认试算</h2><span className="muted">未计入累计</span></div>
    {groups.map(items => <article className="trial stack" key={items[0].groupId}>
      <div className="spread"><b>{mealName(items[0].meal)} · {summary(items).value("kcal")} kcal</b>
        <button className="primary compact" onClick={() => confirm(items[0])}>确认入账</button></div>
      {items.map(entry => <EntryDetail key={entry.id} entry={entry} {...actions} />)}
    </article>)}
  </section>;
}
