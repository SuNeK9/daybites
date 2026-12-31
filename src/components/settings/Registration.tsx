import { useEffect, useState } from "react";
import { ArrowUpRight } from "lucide-react";
import { Sheet } from "../ui";
import styles from "./Registration.module.css";

async function request<T>(path: string, body?: object): Promise<T> {
  const response = await fetch("/api/" + path, {
    cache: "no-store",
    ...(body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}),
  }).catch(() => null);
  const data = await response?.json().catch(() => null);
  if (!response?.ok || !data) throw new Error(data?.error || "网络连接失败，请稍后重试");
  return data;
}

export function Registration() {
  const [mode, setMode] = useState<"loading" | "error" | "closed" | "approval">("loading");
  const [attempt, setAttempt] = useState(0);
  const [officialUrl, setOfficialUrl] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [code, setCode] = useState("");
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/registration", { cache: "no-store", signal: controller.signal })
      .then(async response => {
        if (!response.ok) return null;
        return (await response.json().catch(() => null)) as {
          registrationMode?: string;
          officialUrl?: string | null;
        } | null;
      })
      .then(data => {
        if (controller.signal.aborted) return;
        const nextMode = data?.registrationMode;
        if (nextMode !== "approval" && nextMode !== "closed") throw new Error();
        setMode(nextMode);
        const url = typeof data?.officialUrl === "string" && data.officialUrl.startsWith("https://")
          ? data.officialUrl
          : null;
        setOfficialUrl(url);
        // The link opens the form once, after the destination has accepted applications.
        const arrival = new URL(window.location.href);
        if (arrival.searchParams.get("apply") === "1") {
          arrival.searchParams.delete("apply");
          window.history.replaceState(null, "", arrival);
          if (nextMode === "approval") setOpen(true);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setMode("error");
          setOfficialUrl(null);
        }
      });
    return () => controller.abort();
  }, [attempt]);
  function close() {
    if (code && !confirm("登录码只显示这一次，已妥善保存吗？")) return;
    setOpen(false); setCode(""); setError(""); setCopied(false);
  }
  if (mode === "loading") return null;
  if (mode === "error") return <button type="button" className="secondary" onClick={() => { setMode("loading"); setAttempt(n => n+1); }}>注册状态读取失败，点击重试</button>;
  const applyLabel = officialUrl ? "申请本站账号" : "申请注册";
  return <>
    {mode === "approval" ?
      <button type="button" className="secondary" onClick={() => setOpen(true)}>{applyLabel}</button> :
      <small className="muted">本站未开放申请，请使用已有登录码或邀请码。</small>}
    {officialUrl && <div className={styles.alternative}>
      <a className={`secondary ${styles.official}`} href={officialUrl} target="_blank" rel="noopener noreferrer">
        申请使用食迹官方版 <ArrowUpRight size={18} aria-hidden />
      </a>
      <small>官方站与本站独立，<span>登录码和账本不互通。</span></small>
    </div>}
    {open && <Sheet title={code ? "申请已提交" : applyLabel} close={close} busy={busy} error={error}>
      {code ? <div className="stack">
        <p>请保存下方登录码。审批通过后，用它登录食迹。等待期间也可以用它查询进度。</p>
        <code className={styles.code}>{code}</code>
        <small>登录码只显示一次，请勿转发给他人。管理员也无法查看。</small>
        <button className="primary" type="button" onClick={async () => {
          try { await navigator.clipboard.writeText(code); setCopied(true); setError(""); }
          catch { setError("请长按登录码手动复制"); }
        }}>{copied ? "已复制" : "复制登录码"}</button>
        <button className="secondary" type="button" onClick={close}>返回登录</button>
      </div> : <form className="stack" onSubmit={async event => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        setBusy(true); setError("");
        try {
          const result = await request<{code:string}>("applications", {name:form.get("name"),note:form.get("note")});
          setCode(result.code);
        } catch (e) { setError((e as Error).message); }
        finally { setBusy(false); }
      }}>
        <label>昵称<input name="name" required maxLength={24} placeholder="希望大家怎么称呼你" /></label>
        <label>申请说明<textarea name="note" required maxLength={160} rows={3} placeholder="请简单介绍一下使用需求" /></label>
        <small>昵称和说明仅供管理员审批，请勿填写敏感信息。提交后请保存登录码。</small>
        <button className="primary">提交申请</button>
      </form>}
    </Sheet>}
  </>;
}

type Entry = {id:string; name:string};
type Applicant = Entry & {note:string; created:number};
type Member = Entry & {original:string; active:number; revision:number};
type Roster = {pending:Applicant[]; members:Member[]};

export function Members() {
  const [open,setOpen] = useState(false);
  const [data,setData] = useState<Roster>();
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(false);
  const [filter,setFilter] = useState("");
  async function update(body?: object) {
    setError(""); setBusy(true);
    try { setData(await request<Roster>("members", body)); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  const list = data?.members.filter(m => (m.name + " " + m.original).toLowerCase().includes(filter.trim().toLowerCase()));
  return <>
    <button type="button" className="secondary" onClick={() => {
      setOpen(true); setFilter(""); setData(undefined); void update();
    }}>注册审批与成员名单</button>
    {open && <Sheet title="注册审批与成员名单" busy={busy} error={error} close={() => setOpen(false)}>
      <div className="stack">
        <div className={styles.line}>
          <h3>待审批 · {data?.pending.length ?? "…"}</h3>
          <button type="button" className="secondary" onClick={() => update()}>{busy ? "处理中…" : "刷新"}</button>
        </div>
        {data?.pending.length===0 && <p className="muted">暂无待处理申请</p>}
        {data?.pending.map(p => <form key={p.id} className={styles.entry} onSubmit={event => {
          event.preventDefault();
          void update({id:p.id,action:"approve",name:new FormData(event.currentTarget).get("name")});
        }}>
          <small>{new Date(p.created*1000).toLocaleString("zh-CN")} · {p.name}</small>
          <p>{p.note}</p>
          <label>批准昵称<input name="name" defaultValue={p.name} required maxLength={24} /></label>
          <div className={styles.line}>
            <button className="secondary" type="button" onClick={() => {
              if (confirm("拒绝「"+p.name+"」的申请？")) void update({id:p.id,action:"reject"});
            }}>拒绝</button>
            <button className="primary">通过申请</button>
          </div>
        </form>)}
        <h3>成员名单 · {data?.members.length ?? "…"}</h3>
        <small>修改昵称不影响登录码。停用后会撤销登录，保留账本。</small>
        <input type="search" aria-label="筛选成员" placeholder="搜索昵称或原名" value={filter} onChange={e => setFilter(e.target.value)} />
        {list?.length===0 && <p>没有匹配的成员</p>}
        {list?.map(m => <form className={styles.entry} key={m.id+":"+m.revision} onSubmit={event => {
          event.preventDefault();
          void update({id:m.id,revision:m.revision,action:"rename",name:new FormData(event.currentTarget).get("name")});
        }}>
          <div className={styles.line}>
            <strong>{m.name}</strong>
            <small>{m.active ? "使用中" : "已停用"}</small>
          </div>
          {m.original!==m.name && <small>原名 · {m.original}</small>}
          <input aria-label="显示昵称" name="name" defaultValue={m.name} required maxLength={24}/>
          <div className={styles.line}>
            <button type="button" className="secondary" onClick={() => {
              if (!m.active || confirm("停用「"+m.name+"」并退出其所有设备？"))
                void update({id:m.id,revision:m.revision,action:m.active?"disable":"enable"});
            }}>{m.active ? "停用" : "恢复"}</button>
            <button className="primary">保存昵称</button>
          </div>
        </form>)}
      </div>
    </Sheet>}
  </>;
}
