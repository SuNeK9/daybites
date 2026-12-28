import type { RuntimeTask, TaskDisplay } from "@/client/task-api";

export function ProposalCard({display,pending,ready,onConfirm,onCancel,onResume,busy,interrupted}:{
  display?:TaskDisplay; pending:RuntimeTask[]; ready:boolean; busy:boolean;
  interrupted?:boolean; onConfirm:()=>void;onCancel:()=>void;onResume:(task:RuntimeTask)=>void;
}){
  const deleting=!!display?.rows?.some(r=>!r.after);
  return <>
    {display && <aside className="library-question day-change" aria-label="修改预览">
      <b>待确认 · {deleting?"包含删除":display.rows?.length===1?"修改账本":"批量修改账本"}</b>
      <p>{display.reply}</p>
      <div className="row">
        <button disabled={busy} className="secondary compact" onClick={onCancel}>取消</button>
        <button disabled={busy||!ready} className={deleting?"danger compact":"primary compact"}
          onClick={onConfirm}>{deleting?"确认删除":"确认修改"}</button>
      </div>
    </aside>}
    {interrupted && <aside className="library-question" aria-label="中断的任务">
      <p>上次操作未完成，账本没有因此更改。</p>
      <button disabled={busy} className="secondary compact" onClick={onCancel}>关闭这项任务</button>
    </aside>}
    {pending.length>0 && <details className="waiting-tasks">
      <summary>另有 {pending.length} 项待处理</summary>
      {pending.map(t=><button key={t.taskId} className="secondary compact" disabled={busy}
        onClick={()=>onResume(t)}>
        {t.result.display?.operation==="save"
          ? (t.result.display.day||"待选日期")+" · "+t.result.display.foods?.map(f=>f.name).join("、")
          : t.result.display?.reply||"上次中断的任务"}
      </button>)}
    </details>}
  </>;
}
