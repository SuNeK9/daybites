import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ChevronLeft, ChevronRight, X, ZoomIn, ZoomOut } from "lucide-react";
import type { Turn } from "@/lib/chat-window";

export function ChatPhotos({turn, local, active}: {turn: Turn; local?: string[]; active: boolean}) {
  const [index, setIndex] = useState<number>();
  const urls = local ?? Array.from({length: turn.photoCount ?? 0}, (_, i) =>
    "/api/chat-day/photo?day=" + turn.day + "&id=" + turn.id + "&index=" + i);
  useEffect(() => { if (!active) setIndex(undefined); }, [active]);
  if (!urls.length) return null;
  return <span className="chat-photos">
    {urls.map((url,i) => <button key={url} type="button" aria-label={`查看第 ${i+1} 张照片`}
      aria-haspopup="dialog" onClick={() => setIndex(i)}>
      <img src={url} loading="lazy" alt={`照片 ${i+1}`} />
    </button>)}
    {active && index !== undefined && createPortal(
      <Viewer urls={urls} index={index} select={setIndex} close={() => setIndex(undefined)} />,
      document.body)}
  </span>;
}

function Viewer({urls,index,select,close}:{
  urls:string[]; index:number; select:(i:number)=>void; close:()=>void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const start = useRef<{x:number;y:number} | null>(null);
  const [zoom,setZoom] = useState(false);
  const [failed,setFailed] = useState(false);
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  function move(delta:number) {
    if (urls.length < 2) return;
    setZoom(false);
    setFailed(false);
    select((index + delta + urls.length) % urls.length);
  }
  return <dialog ref={dialog} className="chat-viewer" aria-label="聊天照片" onCancel={close}
    onKeyDown={e => {
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        e.preventDefault();
        move(e.key === "ArrowLeft" ? -1 : 1);
      }
    }}>
    <div className="viewer-top">
      <button type="button" aria-label="关闭大图" onClick={close}><X /></button>
      <span aria-live="polite">{index + 1} / {urls.length}</span>
      <button type="button" aria-label={zoom ? "还原照片" : "放大照片"} disabled={failed}
        onClick={() => setZoom(!zoom)}>{zoom ? <ZoomOut/> : <ZoomIn/>}</button>
    </div>
    <div key={index} className={zoom ? "viewer-image zoomed" : "viewer-image"}
      onClick={e => {if (e.target === e.currentTarget) close();}}
      onTouchStart={e => {
        const t = e.touches[0];
        start.current = !zoom && e.touches.length === 1 ? {x:t.clientX,y:t.clientY} : null;
      }}
      onTouchEnd={e => {
        if (!start.current) return;
        const t = e.changedTouches[0], dx = t.clientX - start.current.x;
        if (Math.abs(dx) > 48 && Math.abs(dx) > Math.abs(t.clientY-start.current.y)) move(dx < 0 ? 1 : -1);
        start.current = null;
      }}>
      {failed ? <span>照片加载失败或已过期</span> :
        <img src={urls[index]} alt={`第 ${index+1} 张大图`} onError={()=>setFailed(true)}
          onDoubleClick={() => setZoom(!zoom)} />}
    </div>
    {urls.length > 1 && <div className="viewer-nav">
      <button type="button" aria-label="上一张" onClick={() => move(-1)}><ChevronLeft /></button>
      <button type="button" aria-label="下一张" onClick={() => move(1)}><ChevronRight /></button>
    </div>}
  </dialog>;
}
