"use client";
import {useState} from "react";
import type { Action } from "@/lib/contracts";
import {countUnitSchema, trackedFields, emptyNutrition, type Nutrition} from "@/lib/journal";
import type { DishView, Serving } from "@/lib/dishes";
import {normalized} from "@/lib/food-library";

type Commit=(a:Action)=>void;
function Editor({dish,commit}:{dish:DishView;commit:Commit}){
  const {name,sample,fixed,serving}=dish;
  const [active,setActive]=useState(!!fixed);
  const [unit,setUnit]=useState<Serving["unit"]>(serving?.unit??"g");
  const [error,setError]=useState("");
  const values=fixed??sample?.nutrition??emptyNutrition;
  return <form className="stack dish-editor" onSubmit={e=>{
    e.preventDefault();
    const data=new FormData(e.currentTarget);
    const read=(key:string)=>String(data.get(key)??"").trim();
    const amount=Number(read("amount")), grams=unit==="g"?1:Number(read("grams"));
    if(active && amount*grams>50000)return setError("默认份量不能超过 50000 克。");
    const nutrition: Nutrition={...emptyNutrition};
    for(const {key} of trackedFields)nutrition[key]=read(key)===""?null:Number(read(key));
    setError("");
    commit({kind:"dish",op:"edit",name,newName:read("name"),recipe:read("recipe"),
      fixed:active?nutrition:null,serving:active&&amount?{amount,unit,grams}:undefined});
  }}>
    <label>菜名<input name="name" required maxLength={100} defaultValue={name}/></label>
    <label>做法说明<input name="recipe" maxLength={120} defaultValue={dish.recipe} placeholder="例如，去皮、少油煎"/></label>
    <label className="fix-dish"><input type="checkbox" checked={active} onChange={e=>setActive(e.target.checked)}/>固定做法和营养</label>
    <fieldset className="stack" hidden={!active} disabled={!active}>
      <strong>每 100 克营养</strong>
      <small>{!fixed&&sample?"已按 "+sample.day+" 的记录预填，可修改。":""}未知项留空。</small>
      <div className="dish-fields">
        {trackedFields.map(({key,label,unit})=><label key={key}>{label} · {unit}
          <input type="number" inputMode="decimal" step="any" min="0" max={key==="kcal"?950:key==="sodiumMg"?100000:100}
            required={key==="kcal"} name={key} defaultValue={values[key]??""}/>
        </label>)}
      </div>
      <strong>默认份量</strong>
      <div className="dish-fields">
        <label>数量<input type="number" name="amount" inputMode="decimal" min="0.001" max="50000" step="any" required={unit!=="g"} placeholder="可留空" defaultValue={serving?.amount}/></label>
        <label>计量单位<select value={unit} onChange={e=>setUnit(e.target.value as Serving["unit"])}>
          <option value="g">克</option>{countUnitSchema.options.map(u=><option key={u}>{u}</option>)}
        </select></label>
        {unit!=="g"&&<label key={unit}>每{unit}多少克<input name="grams" type="number" required min="0.001" step="any" max="50000" inputMode="decimal" defaultValue={serving?.unit===unit?serving.grams:undefined}/></label>}
      </div>
      <small>只报菜名时用默认份量，另报数量时按实际数量换算。</small>
    </fieldset>
    {!active&&<small>仅保留菜名和说明，保存后不再沿用固定营养与份量。</small>}
    {error&&<p role="alert">{error}</p>}
    <div className="spread">
      <button type="button" className="danger compact" onClick={()=>{if(confirm("移除「"+name+"」及其固定做法？历史餐次会保留。"))commit({kind:"dish",name,op:"forget"})}}>移除菜名</button>
      <button type="submit" className="primary compact">保存修改</button>
    </div>
  </form>;
}

export function DishLibrary({dishes,commit}:{dishes:DishView[];commit:Commit}){
  const [query,setQuery]=useState("");
  const [open,setOpen]=useState("");
  const results=dishes.filter(d=>normalized(d.name).includes(normalized(query)));
  return <section className="stack dish-list">
    <p className="muted">修改只用于以后记餐，历史账本不变。固定做法后按克重换算营养。</p>
    {!!dishes.length && <input type="search" aria-label="搜索菜名" placeholder="搜索菜名" value={query} onChange={e=>setQuery(e.target.value)}/>}
    {!results.length && <p>{query?"没有匹配的菜名。":"还没有菜名，在草稿里选「加入词表」即可。"}</p>}
    {results.map(d=><article key={d.name}>
      <div className="spread"><strong>{d.name}</strong>
        <button type="button" className="secondary compact" aria-expanded={open===d.name} onClick={()=>setOpen(open===d.name?"":d.name)}>
          {open===d.name?"收起":"修改"}</button></div>
      {d.recipe&&<p>{d.recipe}</p>}
      {d.fixed&&<p className="muted">每 100 克 · {trackedFields.map(({key,label,unit})=>d.fixed?.[key]==null?null:label+" "+d.fixed[key]+unit).filter(Boolean).join(" · ")}</p>}
      {d.serving&&<small>默认 {d.serving.amount}{d.serving.unit}{d.serving.unit!=="g"?" · 每"+d.serving.unit+" "+d.serving.grams+" 克":""}</small>}
      {open===d.name&&<Editor key={JSON.stringify(d)} dish={d} commit={commit}/>}
    </article>)}
  </section>;
}
