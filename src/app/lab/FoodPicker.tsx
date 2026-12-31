import { useEffect, useState } from "react";
import { ChevronRight, Search } from "lucide-react";
import { calculatePortion, searchFoods, type Reference } from "@/client/food-catalog";
import { ingredients, portionFor } from "@/lib/draft-food";
import { normalized, useReference } from "@/lib/food-library";
import { weightLabels, type CatalogPortion, type Food, type Product } from "@/lib/journal";

type Props = {
  food: Food;
  products: Product[];
  choose: (food: Food) => void;
  manual: (name: string) => void;
};

export function FoodPicker({ food, products, choose, manual }: Props) {
  const [query, setQuery] = useState(food.name);
  const term = query.trim();
  const [list, setList] = useState<Reference[]>([]);
  const [selected, select] = useState<Reference>();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const personal = products.filter(p => !term ||
    [p.name, ...p.aliases].some(n => normalized(n).includes(normalized(term)))).slice(0, 5);

  useEffect(() => {
    setError("");
    setList([]);
    setLoading(!!term);
    if (!term) return;
    const controller = new AbortController();
    const { signal } = controller;
    const timer = setTimeout(async () => {
      try {
        const result = await searchFoods(term, signal);
        if (!signal.aborted) setList(result.items);
      } catch {
        if (!signal.aborted) setError("暂时无法查询。可以重新搜索，或手动填写。");
      } finally {
        if (!signal.aborted) setLoading(false);
      }
    }, 170);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [term]);

  function choosePersonal(p: Product) {
    const same = food.unit === p.basis.unit && !!food.amount;
    const result = useReference(p, same ? food.amount : p.basis.amount, p.basis.unit, true);
    if ("kind" in result) { setError(result.question); return; }
    choose({ ...result, fromLibrary: true });
  }

  if (selected) return <PortionEditor item={selected} food={food}
    back={() => select(undefined)} choose={choose} />;
  return <div className="food-picker">
    <label className="food-search"><Search size={18} />
      <input type="search" aria-label="搜索食物和做法" maxLength={100} value={query}
        onChange={e => setQuery(e.target.value)} placeholder="如烤鸡腿、牛奶、apple" />
    </label>
    <div className="food-examples">
      {["烤鸡腿", "米饭", "番茄炒蛋"].map(name =>
        <button key={name} type="button" onClick={() => setQuery(name)}>{name}</button>)}
    </div>
    {!!personal.length && <>
      <h3>我的食品与固定做法</h3>
      {personal.map(p => <button className="food-hit" type="button" key={p.id} onClick={() => choosePersonal(p)}>
        <span><b>{p.name}</b><small>{p.id.startsWith("dish:") ? "固定做法" : "个人食品库"} · 每 {p.basis.amount} {p.basis.unit}</small></span>
        <strong>{p.basis.nutrition.kcal ?? "—"} kcal</strong><ChevronRight size={16} />
      </button>)}
    </>}
    {term && <h3>本地食物库 <small>每 100 克可食部分</small></h3>}
    {loading && <p role="status">正在查询…</p>}
    {error && <p role="alert">{error}</p>}
    {term && !loading && !error && !list.length &&
      <p>没有合适的做法。试试主要食材，或手动填这份的营养。</p>}
    {!loading && list.map(row =>
      <button key={row.id} type="button" className="food-hit" onClick={() => select(row)}>
        <span><b>{row.name}</b><small>{row.source}{row.state !== "unknown" && " · " + weightLabels[row.state]}</small></span>
        <strong>{row.per100.kcal ?? "—"} kcal</strong><ChevronRight size={16} />
      </button>)}
    <button className="food-secondary" type="button" onClick={() => manual(term)}>
      {food.name ? "返回编辑" : "手动填写"}
    </button>
    <details className="catalog-credit">
      <summary>数据来源与许可</summary>
      <p><a href="https://data.gov.tw/dataset/8543" target="_blank" rel="noreferrer">衛生福利部食品藥物管理署 · 食品營養成分資料集</a>
        （2026-10-05，已整理）。数据依据
        <a href="https://data.gov.tw/license" target="_blank" rel="noreferrer">政府資料開放授權條款第 1 版</a>公开，使用须遵守条款。</p>
      <p>USDA Agricultural Research Service · <a href="https://fdc.nal.usda.gov/download-datasets/" target="_blank" rel="noreferrer">
        FoodData Central, SR Legacy</a>（2018-04，CC0）。部分英文名称经翻译。</p>
      <p>食迹的米饭参考和家常示例按站点规则计算。示例配比只供估算，实际以你的做法为准。</p>
    </details>
  </div>;
}

type PortionProps = Pick<Props, "food" | "choose"> & { item: Reference; back: () => void };

function PortionEditor({ item, food, choose, back }: PortionProps) {
  const [portion, setPortion] = useState(() => portionFor(food, item.id));
  const [result, setResult] = useState<Food>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const missingBone = food.weight === "bone_in" && !portion.discard;
  const invalid = !portion.gross || portion.gross <= (portion.discard ?? 0) || missingBone;
  useEffect(() => {
    setError("");
    setResult(undefined);
    setLoading(!invalid);
    if (invalid) return;
    const controller = new AbortController();
    const { signal } = controller;
    const timer = setTimeout(async () => {
      try {
        const value = await calculatePortion(portion, signal);
        if (!signal.aborted) setResult(value.food);
      } catch {
        if (!signal.aborted) setError("无法换算，请核对配料克重和总量。");
      } finally {
        if (!signal.aborted) setLoading(false);
      }
    }, 110);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [portion, invalid]);

  function field(key: Exclude<keyof CatalogPortion, "code">, title: string) {
    return <label key={key}>{title}
      <input type="number" inputMode="decimal" min={key === "gross" ? 0.001 : 0} max="50000"
        step="any" placeholder="0" value={portion[key] || ""}
        onChange={e => {
          const value = Number(e.target.value);
          setResult(undefined);
          setPortion(current => ({ ...current, [key]: value }));
        }} />
    </label>;
  }

  return <div className="food-portion">
    <button className="food-back" type="button" onClick={back}>‹ 换个条目</button>
    <h3>{item.name}</h3>
    <p>每 100 克可食部分约 {item.per100.kcal} 千卡 · {item.source} {item.id.split(":")[1]}</p>
    {item.detail && <p className="catalog-detail">{item.detail}</p>}
    <div className="food-grid two">
      {field("gross", "食物总重 (g)")}{field("discard", "骨头或剩余 (g)")}
    </div>
    <p>按实际吃下的净重计算，已去骨可将扣除项留空。{item.waste != null && item.waste > 0 &&
      "原样品废弃率约 " + item.waste + "%，此处未自动扣除。"}</p>
    {item.additions ? <details open={!!food.catalog && ingredients.some(([k]) => food.catalog?.[k])}>
      <summary>额外吃下的油和调料</summary>
      <p>只填这份额外摄入的克数，不含上面的重量和做法里已有的部分。</p>
      <div className="food-grid">
        {ingredients.map(([k, title]) => field(k, title + " (g)"))}
      </div>
    </details> : <p>参考值包含该做法原有的配料，不再另加油和调料。</p>}
    <p role="status" className="food-result">
      {invalid ? (missingBone ? "这项是带骨重，请先填骨头重量。" : "可食重量必须大于零。") :
        error || (loading || !result ? "正在换算…" :
          "这份约 " + result.amount + " g · " + result.nutrition.kcal + " kcal")}
    </p>
    <button type="button" className="primary food-apply" disabled={!result || loading || invalid}
      onClick={() => result && choose(result)}>使用这份营养</button>
  </div>;
}
