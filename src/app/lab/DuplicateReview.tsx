import { Sheet } from "@/components/ui";
import { meals, type Meal } from "@/lib/journal";
import type { DuplicateWarning, DuplicatePair } from "@/lib/meal-duplicates";

function describe(item: DuplicatePair["incoming"]) {
  return [item.name, item.amount != null && item.amount + item.unit,
    item.kcal != null && Math.round(item.kcal) + " kcal"].filter(Boolean).join(" · ");
}

export function DuplicateReview({ warning, day, meal, close, confirm, remove }: {
  warning: DuplicateWarning;
  day: string;
  meal: Meal;
  close: () => void;
  confirm: () => void;
  remove?: () => void;
}) {
  return <Sheet title="可能重复计入" busy={false} error="" close={close}>
    <div className="stack duplicate-review">
      <p>{day} 同一餐有相似菜品，本次还没保存。</p>
      {warning.pairs.map(pair => <div className="duplicate-pair" key={pair.index}>
        <p>{meals.find(m => m.id === (pair.meal ?? meal))?.label} · {pair.recorded ? "已记" : "草稿中"}　{describe(pair.previous)}</p>
        <p>本次　{describe(pair.incoming)}</p>
      </div>)}
      {remove && <button className="primary" onClick={remove}>从草稿移除疑似重复项</button>}
      <button className="secondary" onClick={close}>返回修改</button>
      <button className="link" onClick={confirm}>确实吃了两份，仍然计入</button>
    </div>
  </Sheet>;
}
