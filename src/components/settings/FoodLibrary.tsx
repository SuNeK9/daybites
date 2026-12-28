import { useState } from "react";
import { BookOpen, Pencil, Plus, Trash2 } from "lucide-react";
import { countUnitSchema, categoryLabels, emptyNutrition, nutritionFields, productSchema, sourceLabels,
  type Product, type ProductDraft } from "@/lib/journal";
import { normalized, referenceText, standardBasis } from "@/lib/food-library";
import { numberText } from "@/lib/presentation";
import type { Action } from "@/lib/contracts";
import { NutritionFields } from "../record/FoodEditor";
import { LabelImport, type ImportOptions } from "./LabelImport";

type ImporterOption = { Importer?: React.ComponentType<{fill:(draft:ProductDraft)=>void; pending:(busy:boolean)=>void}> };
type Commit = (action: Action) => void;

function labelFields(product?: ProductDraft) {
  const portion = product?.basis.portion;
  return {
    amount: String(product?.basis.amount ?? 100), unit: String(product && !["g","mL"].includes(product.basis.unit) ? "份" : product?.basis.unit ?? "g"),
    nutrition: product?.basis.nutrition ?? emptyNutrition, source: String(product?.source ?? "label"),
    countUnit: portion?.unit ?? "份", size: String(portion?.size ?? ""), estimated: portion?.estimated ?? false,
  };
}

function ProductEditor({ initial, commit, cancel, Importer, ...options }: ImportOptions & ImporterOption & {
  initial?: Product; commit: Commit; cancel: () => void;
}) {
  const [reading,setReading]=useState(false);
  const [name, setName] = useState(initial?.name);
  const [category, setCategory] = useState<string | undefined>(initial?.category);
  const [recognized, setRecognized] = useState<ProductDraft>();
  const [fields, setFields] = useState(() => labelFields(initial));
  const { unit, nutrition } = fields;
  function update(change: Partial<typeof fields>) { setFields(previous => ({ ...previous, ...change })); }
  const [error, setError] = useState("");
  const metric = unit === "g" || unit === "mL";
  function fill(draft: ProductDraft) {
    setError("");
    setRecognized(draft);
    if (Importer) { if (draft.name) setName(draft.name); setCategory(draft.category); }
    setFields(labelFields(draft));
  }
  function submit(data: FormData) {
    if(reading)return;
    const draft = productSchema.safeParse({
      name: data.get("name"), category: data.get("category"), source: data.get("source"),
      aliases: String(data.get("aliases")).split(/[,，、]/).map(s => s.trim()).filter(Boolean),
      basis: { amount: Number(data.get("amount")), unit, nutrition,
        portion: metric && data.get("size") ? {
          size: Number(data.get("size")), unit: fields.countUnit, estimated: data.has("estimated"),
        } : undefined },
    });
    if (!draft.success) return setError("请核对名称、基准和份量，至少填一项营养值，别名最多 10 个。");
    commit({ kind: "remember", productId: initial?.id, products: [draft.data] });
  }
  return <div className="stack">
    <div className="spread"><h3>{initial ? "编辑食品" : "添加食品"}</h3><button type="button" className="link" onClick={cancel}>返回列表</button></div>
    {Importer ? <Importer fill={fill} pending={setReading}/> : <LabelImport {...options} fill={fill} />}
    <fieldset className="stack" disabled={reading}>
    <form className="stack" onSubmit={event => { event.preventDefault(); submit(new FormData(event.currentTarget)); }}>
      <div className="row">
        <label className="grow">食品名称<input required maxLength={100} name="name" value={name ?? recognized?.name ?? ""}
          onChange={e => setName(e.target.value)} placeholder={recognized ? "请补充食品名称" : "含品牌、口味"} /></label>
        <label>类别<select name="category" value={category ?? recognized?.category ?? "food"} onChange={e => setCategory(e.target.value)}>
          {Object.entries(categoryLabels).map(([id, label]) => <option value={id} key={id}>{label}</option>)}
        </select></label>
      </div>
      <label>常用叫法<input name="aliases" defaultValue={initial?.aliases.join("，")} placeholder="选填，用逗号分隔别名" /></label>
      <div className="row">
        <label className="grow">每<input type="number" name="amount" inputMode="decimal" min={0.001} max={50000} step="any" required value={fields.amount} onChange={e => update({ amount: e.target.value })} /></label>
        <label>单位<select value={unit} onChange={e => update({ unit: e.target.value })}>
          {["g","mL","份"].map(u => <option key={u}>{u}</option>)}</select></label>
        <label>数据来源<select name="source" value={fields.source} onChange={e => update({ source: e.target.value })}>
          <option value="label">营养标签</option><option value="estimate">估算</option></select></label>
      </div>
      <NutritionFields extended value={nutrition} onChange={nutrition => update({ nutrition })} placeholder="未知" />
      {metric && <>
        <div className="row">
          <label>计数单位<select value={fields.countUnit} onChange={e => update({ countUnit: countUnitSchema.parse(e.target.value) })}>
            {countUnitSchema.options.map(u => <option key={u}>{u}</option>)}
          </select></label>
          <label className="grow">每份含多少 {unit}<input name="size" type="number" min={0.001} max={50000} step="any"
            inputMode="decimal" value={fields.size} onChange={e => update({ size: e.target.value })} placeholder="不知道可留空" /></label>
        </div>
        <label className="check"><input name="estimated" type="checkbox" checked={fields.estimated} onChange={e => update({ estimated: e.target.checked })} />每份用量是估算值</label>
      </>}
      {error && <p className="question">{error}</p>}
      <button disabled={reading} className="primary">保存到食品库</button>
    </form>
    </fieldset>
  </div>;
}

function ProductValues({ product }: { product: ProductDraft }) {
  const basis = standardBasis(product.basis);
  return <>
    <p className="muted">{"official" in product && product.official ? "官网营养表" : sourceLabels[product.source]} · {referenceText(basis)}</p>
    <div className="nutrition-row">{nutritionFields.map(({ key, label, unit }) => <div key={key}>
      <span>{label}</span><b>{numberText(basis.nutrition[key], "—")}</b><span>{unit}</span>
    </div>)}</div>
    {product.aliases.length > 0 && <p className="muted">也可以说「{product.aliases.join("」「")}」</p>}
  </>;
}

export function FoodLibrary({ products, commit, Importer, ...options }: ImportOptions & ImporterOption & { products: Product[]; commit: Commit }) {
  const [editing, setEditing] = useState<Product | "new">();
  const [deleting, setDeleting] = useState<string>();
  const [search, setSearch] = useState("");
  if (editing) return <ProductEditor Importer={Importer} {...options} initial={editing === "new" ? undefined : editing} commit={commit}
    cancel={() => { options.resetError(); setEditing(undefined); }} />;
  const results = products.filter(p => [p.name, ...p.aliases].some(name => normalized(name).includes(normalized(search))));
  return <div className="stack">
    <div className="spread"><b className="row"><BookOpen size={17} />共 {products.length} 种食品</b>
      <button className="secondary compact" onClick={() => setEditing("new")}><Plus size={16} />添加食品</button></div>
    <p className="muted">{Importer ? "点「添加食品」粘贴整段文字或拍营养表，自动填入。": options.scanLabel ? "点「添加食品」拍摄营养表或手动填写。" : ""}保存后，记餐时直接说食品名称和份量就好。</p>
    {!!products.length && <input type="search" aria-label="搜索食品库" placeholder="搜索品名或常用叫法" value={search} onChange={e => setSearch(e.target.value)} />}
    {search && !results.length && <p>没有找到匹配的食品。</p>}
    {results.map(product => <article className="entry-detail stack" key={product.id}>
      <div className="spread">
        <h3>{product.name}</h3>
        <div className="row">
          <button className="icon-button" aria-label={"编辑" + product.name} onClick={() => setEditing(product)}><Pencil size={17} /></button>
          <button className="icon-button" aria-label={"移除" + product.name} onClick={() => setDeleting(product.id)}><Trash2 size={17} /></button>
        </div>
      </div>
      {product.id === deleting ? <>
        <p>从食品库移除这项？已记下的餐食会保留。</p>
        <div className="row equal"><button className="secondary" onClick={() => setDeleting(undefined)}>取消</button>
          <button className="danger" onClick={() => commit({ kind: "forget", productId: product.id })}>确认移除</button></div>
      </> : <ProductValues product={product} />}
    </article>)}
  </div>;
}
