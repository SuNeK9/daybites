import { foodSource } from "@/lib/meal-analysis";
import { nutritionFields, shortDate, type Entry, type LedgerView } from "@/lib/journal";
import { amountText, dailyRecords, mealName, nutritionText, summary } from "@/lib/presentation";
import { Fragment } from "react";

function Values({ items }: { items: Entry[] }) {
  const { value } = summary(items);
  return nutritionFields.map(({ key }) => <td key={key}>{items.length ? value(key) : "—"}</td>);
}

function FoodRow({ item }: { item: Entry }) {
  return <tr>
    <td>{mealName(item.meal)}</td>
    <td>{item.name} <small>{amountText(item)} · {foodSource(item)}</small></td><Values items={[item]} />
  </tr>;
}

export function Settlement({ view, today }: { view: LedgerView; today: string }) {
  const { recorded, groups } = dailyRecords(view);
  const { missing, estimated, value } = summary(recorded);
  return <div className="stack">
    <p className="muted">{view.day} · 北京时间 · 已入账 {recorded.length} 笔</p>
    <div className="table-scroll" tabIndex={0}>
      <table>
        <thead><tr><th>时段</th><th>食物与份量</th>
          {nutritionFields.map(field => <th key={field.key}>{field.label}<small>{field.unit}</small></th>)}
        </tr></thead>
        <tbody>
          {groups.map(({ id, label, items, skipped }) => {
            const foods = items.filter(item => item.category === "food" && id !== "snack");
            const extras = items.filter(item => !foods.includes(item));
            return <Fragment key={id}>
              {id !== "snack" && <tr className="subtotal">
                <td>{label}</td><td>{foods.length ? "餐食小计" : skipped ? "未吃" : extras.length ? "单列如下" : "未记录"}</td>
                <Values items={foods} />
              </tr>}
              {items.map(item => <FoodRow key={item.id} item={item} />)}
            </Fragment>;
          })}
        </tbody>
        <tfoot>
          <tr><th colSpan={2}>{view.day === today ? "今日" : shortDate(view.day)}累计</th>
            {nutritionFields.map(({ key }) => <td key={key}>{value(key)}</td>)}</tr>
          <tr><th colSpan={2}>每日目标</th>
            {nutritionFields.map(({ key }) => <td key={key}>{nutritionText(key, view.goals[key], "未设置")}</td>)}</tr>
        </tfoot>
      </table>
    </div>
    {estimated && <p className="muted">含估算值，实际摄入可能有差异。</p>}
    {missing.length > 0 && <p className="muted">部分数据缺失，* 仅含已知小计。未知项未按 0 计算。</p>}
  </div>;
}
