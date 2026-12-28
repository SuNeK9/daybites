import { useEffect, useRef, useState } from "react";
import { ImagePlus, X } from "lucide-react";
import { Sheet } from "@/components/ui";
import { compressImage } from "@/client/photos";
import { submitFeedback } from "@/client/api";
import { requestId } from "@/client/request-id";
import { levels, recommendedEstimates, type EstimateSettings } from "@/lib/estimate-settings";

export function EstimateOptions({ value, save }: {
  value: EstimateSettings;
  save: (settings: EstimateSettings) => void;
}) {
  const [draft, setDraft] = useState(value);
  const changed = draft.kcal !== value.kcal || draft.protein !== value.protein;
  return <section className="account-options stack">
    <p>在估算范围内选取数值。推荐热量选 75%，蛋白质选 25%。</p>
    {(["kcal", "protein"] as const).map(key => {
      const label = key === "kcal" ? "热量" : "蛋白质";
      return <div className="level-row" key={key} role="group" aria-label={label}>
        <strong>{label}</strong>
        {levels.map(n => <button type="button" key={n} aria-pressed={draft[key] === n}
          onClick={() => setDraft({ ...draft, [key]: n })}>{n}%</button>)}
      </div>;
    })}
    <p className="level-example">例如热量估计为 400–600 kcal，选 25% 记 450 kcal，50% 记 500 kcal，75% 记 550 kcal。</p>
    <small>只影响之后有估算范围的记餐。确定的数值和历史记录保持不变。</small>
    <div className="option-actions">
      <button type="button" className="secondary" onClick={() => setDraft(recommendedEstimates)}>使用推荐值</button>
      <button type="button" className="primary" disabled={!changed} onClick={() => save(draft)}>保存温度</button>
    </div>
  </section>;
}

function Preview({ image, remove }: { image: File; remove: () => void }) {
  const ref = useRef<HTMLImageElement>(null);
  useEffect(() => {
    const url = URL.createObjectURL(image);
    if (ref.current) ref.current.src = url;
    return () => URL.revokeObjectURL(url);
  }, [image]);
  return <button type="button" aria-label="移除图片" onClick={remove}>
    <img ref={ref} alt="反馈图片预览" width="68" height="68" /><X size={18} />
  </button>;
}

export function Feedback({initialText="", initialImages=[], onBusy, onSent}: {
  initialText?:string; initialImages?:File[]; onBusy?:(busy:boolean)=>void; onSent?:()=>void;
}) {
  const [text, setText] = useState(initialText);
  const [images, setImages] = useState<File[]>(initialImages);
  const [busy, setBusy] = useState(false);
  const [compressing, setCompressing] = useState(false);
  const [message, setMessage] = useState("");
  const picker = useRef<HTMLInputElement>(null);
  const retry = useRef("");
  function edited() {
    retry.current = "";
    setMessage("");
  }
  async function add(files: File[]) {
    if (busy || compressing || !files.length) return;
    if (files.length + images.length > 3) return setMessage("最多添加 3 张图片。");
    setCompressing(true);
    try {
      const next = [...images];
      for (const file of files) next.push(await compressImage(file));
      setImages(next);
      edited();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "图片读取失败，请重新选择。");
    } finally { setCompressing(false); }
  }
  async function submit() {
    if (busy || compressing || (!text.trim() && !images.length)) return;
    setBusy(true);
    onBusy?.(true);
    setMessage("正在提交…");
    try {
      const body = new FormData();
      retry.current ||= requestId();
      body.set("id", retry.current);
      body.set("text", text.trim());
      images.forEach(file => body.append("photo", file));
      await submitFeedback(body);
      edited();
      setImages([]);
      setText("");
      setMessage("反馈已收到，谢谢你！");
      onSent?.();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "提交失败，请重试。");
    } finally { setBusy(false); onBusy?.(false); }
  }
  return <fieldset className="account-options stack" disabled={busy}>
    <textarea aria-label="反馈内容" placeholder="哪里不好用？也可以只发截图。" rows={3} maxLength={2000}
      value={text} onChange={e => { edited(); setText(e.target.value); }} />
    <fieldset disabled={compressing} className="stack">
    {!!images.length && <div className="feedback-images">
      {images.map((image, i) => <Preview key={i} image={image}
        remove={() => { edited(); setImages(images.filter((_, n) => n !== i)); }} />)}
    </div>}
    <small>最多 3 张图，请遮挡个人信息。反馈随账号提交给维护人员，不扣识别额度。</small>
    <input hidden style={{ display: "none" }} type="file" accept="image/*" multiple ref={picker}
      onChange={e => { void add(Array.from(e.target.files ?? [])); e.target.value = ""; }} />
    <div className="option-actions">
      <button type="button" className="secondary" disabled={images.length >= 3} onClick={() => picker.current?.click()}><ImagePlus size={18} />添加图片</button>
      <button type="button" className="primary" disabled={!text.trim() && !images.length} onClick={submit}>提交反馈</button>
    </div>
    </fieldset>
    {compressing ? <p role="status">正在压缩图片，可继续输入</p> : message && <p role="status">{message}</p>}
  </fieldset>;
}

export function Contribution({ enabled, wording }: { enabled:boolean; wording:boolean }) {
  const [confirming, setConfirming] = useState(false);
  const [words,setWords]=useState(wording);
  const [on,setOn]=useState(enabled);
  const [busy,setBusy]=useState(false);
  const [message,setMessage]=useState("");
  async function toggle(enable:boolean) {
    if (busy || (!enable && !confirming)) return;
    setBusy(true);
    setMessage("");
    try {
      const res=await fetch("/api/contribution",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({enabled:enable,wording:enable})});
      if(!res.ok) throw Error();
      setOn(enable);
      setWords(enable);
      setMessage(!enable?"已关闭并删除共享样本，账本不变。":"已开启，从下一份新草稿开始。");
    } catch { setMessage("未能确认操作完成，请重试。"); }
    finally { setBusy(false); setConfirming(false); }
  }
  return <details className="account-panel">
    <summary>记餐样本共享 · {on?(words?"已开启":"已开启 · 原话未共享"):"已关闭"}</summary>
    <section className="account-options stack">
      <p>自愿共享新确认的记餐照片、记餐原话、后续修正和最终营养标签，用于食迹内部评测和后续模型训练。默认关闭，不影响记餐。</p>
      <p>样本以随机代号单独保存至删除。请避开人脸和私人信息。详见本页隐私协议。</p>
      {on && !words && <p>当前沿用旧版共享设置。只有再次同意，才会从下一份新草稿开始保留记餐原话和后续修正。</p>}
      {!words && <button type="button" className="secondary" disabled={busy} onClick={()=>toggle(true)}>{on?"同意共享记餐原话和修正":"同意并开启共享"}</button>}
      {on && <button type="button" className="secondary" disabled={busy} aria-haspopup="dialog"
        onClick={() => setConfirming(true)}>关闭并删除我的共享样本</button>}
      {on && confirming && (
        <Sheet title="关闭共享并删除样本？" busy={busy} error="" close={() => setConfirming(false)}>
          <div className="stack">
            <p>将停止共享，并从数据集中删除你已共享的全部样本，包括照片、记餐原话、修正和营养标签。你的账本会保留。</p>
            <p>重新开启共享也不会恢复这些样本。</p>
            <div className="row equal">
              <button type="button" className="secondary" onClick={() => setConfirming(false)}>取消</button>
              <button type="button" className="danger" onClick={() => toggle(false)}>
                {busy ? "正在删除…" : "确认删除"}
              </button>
            </div>
          </div>
        </Sheet>
      )}
      {message && <p role="status">{message}</p>}
    </section>
  </details>;
}
