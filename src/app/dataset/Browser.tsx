"use client";
import {useEffect,useState,useRef} from "react";
import {ArrowLeft,RefreshCw,Layers,Images,Users,Utensils,ChevronLeft,ChevronRight,Search,Check,Flag,Ban,Undo2,FileText,Maximize2,X,ShieldCheck,ImageIcon,ClipboardList} from "lucide-react";
import {states,roles,type Collection,type State,type SampleView} from "@/lib/dataset-browser";
import {meals,sourceLabels,trackedFields} from "@/lib/journal";
import "./browser.css";

const meal=(x:SampleView)=>[...new Set(x.items.map(i=>meals.find(m=>m.id===i.meal)?.label))].join("、");
const title=(x:SampleView)=>x.items.map(i=>i.name).join("、");
const kcal=(x:SampleView)=>x.items.some(i=>i.nutrition.kcal==null)?"—":Math.round(x.items.reduce((n,i)=>n+(i.nutrition.kcal??0),0));
const img=(x:SampleView,n:number)=>"/api/dataset?id="+x.id+"&version="+x.version+"&index="+n;
const initial={q:"",day:"",kind:"all",state:"all",page:1};
const tabs=["all",...Object.keys(states)] as const;
const stats=[["样本组",Layers],["图片",Images],["食物标注",Utensils],["贡献人数",Users]] as const;
async function request(body:object,signal?:AbortSignal){
  const r=await fetch("/api/dataset",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),cache:"no-store",signal});
  if(r.status===401)throw Error("login");
  const res=await r.json();
  if(!r.ok)throw Error(res.error);
  return res;
}
function Photo({item,index}:{item:SampleView;index:number}){
  const [broken,setBroken]=useState(false);
  return broken?<span>图片不可用</span>:<img src={img(item,index)} loading="lazy" alt={roles[item.images[index].role]??"餐食照片"} onError={()=>setBroken(true)}/>;
}
function Inspector({item,back,mark,saving}:{item:SampleView;back:()=>void;mark:(s:State)=>void;saving:boolean}){
  const [photo,setPhoto]=useState(0);
  const modal=useRef<HTMLDialogElement>(null);
  const status=item.state;
  const actions=[["approved",Check,"通过"],["flagged",Flag,"需复核"],["excluded",Ban,"排除"],["pending",Undo2,"重置"]] as const;
  return <section className="inspector">
    <div className="detail-head"><button className="return" onClick={back}><ChevronLeft size={18}/>列表</button>
      <span>{item.day}　{meal(item)}</span><code>#{item.id.slice(0,8)}</code><span className={"badge "+status}>{states[status]}</span></div>
    <h2>{title(item)}</h2>
    {!!item.images.length&&<div className="shots">{item.images.map((i,n)=><button key={n} onClick={()=>{setPhoto(n);modal.current?.showModal()}}>
      <Photo item={item} index={n}/><b>{roles[i.role]??"照片"}</b><Maximize2 size={19}/></button>)}</div>}
    <dialog ref={modal} aria-label="查看原图" onClick={e=>{if(e.currentTarget===e.target)modal.current?.close()}}>
      <button aria-label="关闭图片" onClick={()=>modal.current?.close()}><X/></button>
      {item.images[photo]&&<Photo key={photo} item={item} index={photo}/>}
      <div>{item.images.map((i,n)=><button key={n} aria-pressed={photo===n} onClick={()=>setPhoto(n)}>{roles[i.role]??"图"} {n+1}</button>)}</div>
    </dialog>
    <section className="wording"><h3>原始输入 {item.corrected&&<em>有修正</em>}</h3>
      <p>{item.original || (item.schema===1?"旧版未保留原话":"没有文字输入")}</p>
      {item.corrections.map((c,i)=><p key={i}>对话修正 · {c??"已隐藏敏感信息"}</p>)}
      {item.manual.map((c,i)=><p key={i}>手动调整 · {c}</p>)}
      {item.corrected&&!item.manual.length&&!item.corrections.length&&<small>已更新标注，未保留具体修正内容。</small>}
    </section>
    <div className="label-heading"><h3>最终标注</h3><strong>{kcal(item)} <small>kcal</small></strong></div>
    <div className="scroll-table"><table><thead><tr><th>食物 / 来源</th><th>份量</th>{trackedFields.map(f=><th key={f.key}>{f.label}<small>{f.unit}</small></th>)}</tr></thead>
    <tbody>{item.items.map((i,n)=><tr key={n}><td>{i.name}<small>{meals.find(m=>m.id===i.meal)?.label} · {i.source==="library"?"食品库":sourceLabels[i.source as keyof typeof sourceLabels]??i.source}</small></td>
      <td>{i.amount??"—"} {i.unit}{i.explicitAmount&&<small>明确份量</small>}</td>
      {trackedFields.map(f=><td key={f.key} data-field={f.label+" · "+f.unit}>{i.nutrition[f.key]==null?"—":Number(i.nutrition[f.key]!.toFixed(f.key==="kcal"?0:1))}</td>)}</tr>)}</tbody></table></div>
    <details><summary>标注说明与版本</summary><p>{item.final}</p>{item.items.map((i,n)=>i.note&&<p key={n}>{i.name} · {i.note}</p>)}<p>{item.model??"本地匹配"} · Schema {item.schema}</p>
      <small>记录来自用户确认，估算值未经称量验证。</small></details>
    <div className="decisions">{actions.filter(([s])=>s!==status).map(([s,Icon,label])=><button key={s} disabled={saving} className={s} onClick={()=>mark(s)}><Icon size={17}/>{label}</button>)}</div>
    <small>审核仅标记样本。排除后仍可查看并恢复，不影响原账本。</small>
  </section>;
}
export default function Browser(){
  const [filters,set]=useState(initial),[search,setSearch]=useState("");
  const [data,show]=useState<Collection>(),[selected,choose]=useState(""),[mobile,open]=useState(false);
  const [error,fail]=useState(""),[tick,reload]=useState(0),[busy,wait]=useState(true),[saving,save]=useState(false);
  const update=(patch:Partial<typeof initial>)=>{set(v=>({...v,page:1,...patch}));open(false)};
  const refresh=()=>reload(v=>v+1);
  const current=data?.rows.find(x=>x.id===selected)??data?.rows[0];
  useEffect(()=>{const t=setTimeout(()=>set(v=>v.q===search?v:{...v,q:search,page:1}),240);return ()=>clearTimeout(t)},[search]);
  useEffect(()=>{
    const sync=()=>{if(document.hidden){show(undefined);wait(true)}else refresh()};
    const timer=setInterval(()=>{if(!document.hidden)refresh()},60000);
    window.addEventListener("pageshow",sync);document.addEventListener("visibilitychange",sync);
    return ()=>{window.removeEventListener("pageshow",sync);document.removeEventListener("visibilitychange",sync);clearInterval(timer)};
  },[]);
  useEffect(()=>{
    const abort=new AbortController();
    wait(true);fail("");
    request(filters,abort.signal).then((d:Collection)=>{
      if(abort.signal.aborted||document.hidden)return;
      if(d.page>d.pages){set(v=>({...v,page:d.pages}));return}
      show(d);
    }).catch(e=>{if(!abort.signal.aborted){show(undefined);fail(e.message)}})
      .finally(()=>{if(!abort.signal.aborted)wait(false)});
    return ()=>abort.abort();
  },[filters,tick]);
  async function mark(state:State){
    if(!current||saving||busy)return;
    save(true);
    try{
      await request({op:"review",id:current.id,version:current.version,state,previous:current.state});
      if(filters.state!=="all")open(false);
      refresh();
    }catch(e){show(undefined);fail((e as Error).message)}
    finally{save(false)}
  }
  function reset(){setSearch("");update(initial)}
  return <main className={"dbx"+(mobile&&current?" inspecting":"")}>
    <header><div><a href="/"><img src="/art/mark.svg" alt=""/>食迹 <span>DayBites</span></a><span className="slash">/</span>数据集管理
      <a className="home-link" href="/#account"><ArrowLeft size={15}/>返回食迹</a></div></header>
    {!data?<div className="gate"><ShieldCheck size={38}/><h2>{busy?"正在读取数据集":error==="login"?"请使用管理员账号登录":error||"暂无数据"}</h2>
      {error==="login"?<><p>在食迹首页登录后，从「我的」进入数据集管理。</p><a href="/#account">前往食迹登录</a></>:!busy&&<button onClick={refresh}>重新加载</button>}</div>:
    <div className="workspace">
      <div className="headline"><h1>记餐样本</h1><span><ShieldCheck size={15}/>仅管理员</span><button disabled={busy} onClick={refresh}><RefreshCw size={16}/>刷新</button></div>
      <section className="metrics">{stats.map(([name,Icon],n)=><div key={name}><i><Icon size={21}/></i><div><small>{name}</small><b>{[data.total,data.imageCount,data.foodCount,data.contributors][n]}{n===3&&<small> / {data.grants} 人授权</small>}</b></div></div>)}</section>
      <div className="columns">
        <section className="sample-list">
          <nav>{tabs.map(k=><button key={k} aria-pressed={filters.state===k} onClick={()=>update({state:k})}>{k==="all"?"全部":states[k as State]} <span>{k==="all"?data.total:data.counts[k as State]}</span></button>)}</nav>
          <div className="filters"><label><Search size={17}/><input type="search" maxLength={100} aria-label="搜索样本" value={search} placeholder="搜索菜名、原话或编号" onChange={e=>setSearch(e.target.value)}/></label>
            <select aria-label="样本类型" value={filters.kind} onChange={e=>update({kind:e.target.value})}>
             <option value="all">全部类型</option><option value="images">含图片</option><option value="pair">餐前后对照</option><option value="text">纯文字</option><option value="corrected">有修正</option>
            </select>
            <input aria-label="记餐日期" type="date" value={filters.day} onChange={e=>update({day:e.target.value})}/>
          </div>
          <div className="result-count">共 {data.matching} 组 · 按记餐日期倒序<button onClick={reset}>清空筛选</button></div>
          {data.rows.map(x=><button className="sample" key={x.id} aria-pressed={current?.id===x.id} onClick={()=>{choose(x.id);open(true);if(matchMedia("(max-width:900px)").matches)scrollTo(0,0)}}>
            <span className="thumb">{x.images.length?<Photo key={x.version} item={x} index={0}/>:<FileText size={23}/>}</span>
            <span className="description"><strong>{title(x)}</strong><small>{x.day.slice(5)} · {meal(x)}　{x.images.length?<><ImageIcon size={13}/>{x.images.length} 张</>:"纯文字"}{x.corrected?" · 已修正":""}</small></span>
            <span className={"badge "+x.state}>{states[x.state]}</span><ChevronRight size={16}/></button>)}
          {!data.rows.length&&<div className="empty">没有匹配的样本</div>}
          {data.pages>1&&<footer><button disabled={data.page<=1} onClick={()=>update({page:data.page-1})}><ChevronLeft size={18}/>上一页</button>{data.page} / {data.pages}<button disabled={data.page>=data.pages} onClick={()=>update({page:data.page+1})}>下一页<ChevronRight size={18}/></button></footer>}
        </section>
        {current?<Inspector key={current.version} item={current} saving={saving||busy} mark={mark} back={()=>open(false)}/>:<div className="empty"><ClipboardList/>选择一组样本查看标注</div>}
      </div>
    </div>}
  </main>
}
