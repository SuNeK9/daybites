import { useState } from "react";
import { createPortal } from "react-dom";
import { duplicateIds, DuplicateWarning } from "@/lib/meal-duplicates";
import { DuplicateReview } from "./DuplicateReview";
import { Sheet } from "@/components/ui";
import { FoodEditor } from "@/components/record/FoodEditor";
import { requestId } from "@/client/request-id";
import type { Action, JournalApi } from "@/lib/contracts";
import { meals, type Entry, type LedgerView } from "@/lib/journal";
import { recorded, total } from "@/lib/lab";
import { previewChange } from "@/lib/day-chat";
import { localDay } from "@/lib/meal-date";
import "./today-meals.css";

type Panel =
  | { kind: "list" }
  | { kind: "move"; entries: Entry[]; label: string; ids: string[]; target: Entry["meal"] }
  | { kind: "edit"; entry: Entry }
  | { kind: "remove"; entries: Entry[]; label: string; whole: boolean };

export function TodayMeals({ api, view, update }: {
  api: JournalApi;
  view: LedgerView;
  update: (next: LedgerView, message: string) => void;
}) {
  const [panel, setPanel] = useState<Panel>({ kind: "list" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const entries = recorded(view);
  const flagged = duplicateIds(entries);
  const [review, setReview] = useState<{
    warning: DuplicateWarning;
    action: Extract<Action, {kind:"save"}>;
    id: string;
    message: string;
  }>();

  function show(next: Panel) {
    setError("");
    setNotice("");
    setPanel(next);
  }
  async function commit(action: Action, message: string, id = requestId()) {
    if (busy) return;
    if (view.day !== localDay()) return setError("日期已变，请重新打开今日目标。");
    setBusy(true);
    setError("");
    try {
      const next = await api.write(view.day, { ...action, requestId: id });
      update(next, message);
      show({ kind: "list" });
      setNotice(message);
    } catch (e) {
      if (e instanceof DuplicateWarning && action.kind === "save") {
        setReview({warning:e, action, id, message});
        return;
      }
      setError(e instanceof Error ? e.message : "更新失败，请重试。");
    } finally { setBusy(false); }
  }

  const move = panel.kind === "move" ? previewChange(view.day, entries,
    panel.entries.filter(e => panel.ids.includes(e.id)), {op:"move", meal:panel.target}, requestId()) : undefined;
  const title = panel.kind === "move" ? "从" + panel.label + "批量移餐" : panel.kind === "list" ? "今日目标与明细" : panel.kind === "edit" ? "修改菜品" :
    panel.whole ? "删除整餐" : "删除菜品";
  const back = () => show({ kind: "list" });
  return <>
    <div className="today-breakdown" role="region" aria-label="今日餐食明细" tabIndex={0}>
      <div className="today-meals">
        {notice && <p role="status">{notice}</p>}
        {!entries.length && <p className="muted">今天还没有已确认的记录。</p>}
        {meals.map(({ id, label }) => {
          const items = entries.filter(e => e.meal === id);
          if (!items.length) return null;
          return <div className="meal-group" key={id} aria-label={label}>
            <div className="spread">
              <h3>{label} <small>{total(items)} kcal</small></h3>
              <button onClick={() => show({kind:"move", label, entries:items, ids:[], target:id === "lunch" ? "dinner" : "lunch"})}>批量移餐</button>
              <button className="remove-record" onClick={() => show({ kind: "remove", whole: true, entries: items, label })}>删除整餐</button>
            </div>
            {items.map(item => <div key={item.id} className="today-dish">
              <div>
                <b>{item.name}</b> {flagged.has(item.id) && <span className="duplicate-flag">可能重复</span>}
                <p>{item.amount != null && item.amount + item.unit + " · "}
                  {item.nutrition.kcal == null ? "热量未知" : Math.round(item.nutrition.kcal) + " kcal"}</p>
              </div>
              <button aria-label={"修改" + item.name} onClick={() => show({ kind: "edit", entry: item })}>修改</button>
              <button className="remove-record" aria-label={"删除" + item.name}
                onClick={() => show({ kind: "remove", whole: false, entries: [item], label: item.name })}>删除</button>
            </div>)}
          </div>;
        })}
      </div>
    </div>
    {panel.kind !== "list" && createPortal(
    <Sheet key={panel.kind} title={title} close={back} busy={busy} error={error}>
    {review && <DuplicateReview warning={review.warning} day={view.day} meal={review.action.meal}
      close={() => setReview(undefined)}
      confirm={() => {
        setReview(undefined);
        void commit({...review.action, duplicateCheck: review.warning.token}, review.message, review.id);
      }} />}
    <div className="today-meals">
      {panel.kind === "move" && <>
        <label>移到
          <select value={panel.target} onChange={e => setPanel({...panel,target:e.target.value as Entry["meal"]})}>
            {meals.filter(m => m.id !== panel.entries[0].meal).map(m => <option key={m.id} value={m.id}>{m.label}</option>)}
          </select>
        </label>
        {panel.entries.map(item => <label className="row" key={item.id}>
          <input type="checkbox" style={{width:22,height:22,flex:"none"}} checked={panel.ids.includes(item.id)}
            onChange={e=>setPanel({...panel,ids:e.target.checked ? [...panel.ids,item.id] : panel.ids.filter(id=>id!==item.id)})} />
          {item.name} {item.amount != null && item.amount + item.unit} · {total([item])} kcal
        </label>)}
        {move?.change && <p>{move.reply}</p>}
        <button className="primary" disabled={busy || !move?.change}
          onClick={() => move?.change && commit(move.change,"已移动 " + panel.ids.length + " 项，全天摄入量不变")}>确认移动 {panel.ids.length} 项</button>
      </>}
      {panel.kind === "edit" && <>
        <FoodEditor initial={panel.entry} buttonText="保存修改" submit={food => commit({
          kind: "save", duplicateCheck: "", day: view.day, meal: panel.entry.meal, status: "recorded",
          changes: [{ entryId: panel.entry.id, food }],
        }, "已修改「" + food.name + "」")} />
        <button className="today-cancel" onClick={back}>取消</button>
      </>}
      {panel.kind === "remove" && <>
        <h3>确认删除{panel.whole ? "今天的" + panel.label + "全部 " + panel.entries.length + " 项" : "「" + panel.label + "」"}？</h3>
        <p>{panel.entries.map(e => e.name).join("、")} · 共 {total(panel.entries)} kcal</p>
        <div className="row equal">
          <button className="secondary" onClick={back}>取消</button>
          <button className="danger" onClick={() => commit(panel.whole ? {
            kind: "deleteMeal", day: view.day, meal: panel.entries[0].meal, entryIds: panel.entries.map(e => e.id),
          } : { kind: "delete", entryId: panel.entries[0].id }, "已删除「" + panel.label + "」")}>确认删除</button>
        </div>
      </>}
    </div>
  </Sheet>, document.body)}
  </>;
}
