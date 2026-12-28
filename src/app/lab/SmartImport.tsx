"use client";
import { requestRecognition, recognitionError } from "@/client/recognition-response";
import { useEffect, useRef, useState } from "react";
import { Camera, ImagePlus, Sparkles, X } from "lucide-react";
import { compressImage } from "@/client/photos";
import type { ProductDraft } from "@/lib/journal";

function Thumbnail({ file }: { file: File }) {
  const [url, setUrl] = useState<string>();
  useEffect(() => {
    const src = URL.createObjectURL(file);
    setUrl(src);
    return () => URL.revokeObjectURL(src);
  }, [file]);
  return <img src={url} width={46} height={46} alt="包装照片" />;
}

export default function SmartImport({
  fill,
  pending,
}: {
  fill: (draft: ProductDraft) => void;
  pending: (busy: boolean) => void;
}) {
  const [text, setText] = useState("");
  const latestText = useRef("");
  const [photos, setPhotos] = useState<File[]>([]);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const request = useRef<AbortController | null>(null);
  const timer = useRef<number | undefined>(undefined);
  function cancel() {
    window.clearTimeout(timer.current);
    request.current?.abort();
    request.current = null;
  }
  useEffect(() => () => cancel(), []);
  function reset() {
    cancel();
    setStatus("");
    setError("");
    pending(false);
  }
  async function read(value: string, images: File[], extra: File[] = []) {
    reset();
    if (!value.trim() && !images.length && !extra.length) return;
    const controller = new AbortController();
    request.current = controller;
    pending(true);
    setStatus(extra.length ? "正在压缩照片，可继续输入" : "正在识别…");
    try {
      if (extra.length + images.length > 3)
        throw Error("一次最多三张同款食品照片。");
      const next = [...images];
      for (const file of extra) {
        next.push(await compressImage(file));
        if (controller.signal.aborted) return;
      }
      if (controller.signal.aborted) return;
      setPhotos(next);
      if (extra.length && latestText.current !== value) {
        // Edits during compression belong to these images. Wait for the
        // same pause used for ordinary typing before making a single request.
        setStatus("等待输入完成…");
        timer.current = window.setTimeout(() => void read(latestText.current, next), 1000);
        return;
      }
      setStatus("正在识别…");
      const form = new FormData();
      form.set("text", value.trim());
      next.forEach((file) => form.append("photo", file));
      const data = await requestRecognition("/api/lab/import", form, controller.signal, 20000);
      if (controller.signal.aborted) return;
      fill(data);
      setStatus(
        data.name ? "已填入，请核对后保存" : "已填入营养数据，请补充品名",
      );
    } catch (e) {
      if (controller.signal.aborted) return;
      setStatus("");
      setError(recognitionError(e) + "。也可以手动填写。");
    } finally {
      if (!controller.signal.aborted) {
        pending(false);
        request.current = null;
      }
    }
  }
  function select(input: HTMLInputElement) {
    const files = Array.from(input.files ?? []);
    input.value = "";
    if (files.length) void read(text, photos, files);
  }
  const compressing = status === "正在压缩照片，可继续输入";
  const busy = compressing || status === "正在识别…";
  return (
    <section className="smart-import">
      <b>
        <Sparkles size={17} /> 智能填写
      </b>
      <textarea
        rows={3}
        maxLength={6000}
        aria-label="食品描述"
        placeholder="粘贴整段食品信息，例如：纯牛奶，每盒 250 毫升，每 100 毫升 260 千焦，蛋白质 3.2 克…"
        value={text}
        onPaste={(e) => {
          if (e.clipboardData.files.length) {
            e.preventDefault();
            if (!compressing) void read(text, photos, Array.from(e.clipboardData.files));
          }
        }}
        onChange={(e) => {
          const value = e.target.value;
          latestText.current = value;
          setText(value);
          if (compressing) return;
          reset();
          if (photos.length || value.trim().length >= 6)
            timer.current = window.setTimeout(
              () => void read(value, photos),
              1000,
            );
        }}
      />
      {!!photos.length && (
        <div className="row">
          {photos.map((file, i) => (
            <button
              type="button"
              key={i}
              disabled={compressing}
              aria-label={"移除照片" + (i + 1)}
              onClick={() => {
                reset();
                setPhotos(photos.filter((_, j) => j !== i));
              }}
            >
              <Thumbnail file={file} />
              <X size={15} />
            </button>
          ))}
        </div>
      )}
      <div className="spread">
        <label>
          <ImagePlus size={17} />
          图库
          <input
            hidden
            disabled={compressing}
            type="file"
            multiple
            accept="image/*"
            aria-label="从图库选择营养表"
            onChange={(e) => select(e.target)}
          />
        </label>
        <label>
          <Camera size={17} />
          拍照
          <input
            hidden
            disabled={compressing}
            type="file"
            accept="image/*"
            capture="environment"
            aria-label="拍摄营养表"
            onChange={(e) => select(e.target)}
          />
        </label>
        {busy ? (
          <button type="button" onClick={reset}>
            停止
          </button>
        ) : (
          <button
            type="button"
            disabled={!text.trim() && !photos.length}
            onClick={() => read(text, photos)}
          >
            识别填入
          </button>
        )}
      </div>
      <small role="status">
        {status ||
          "停顿 1 秒或选图后经 Paratera 交给 DeepSeek 识别，同款包装可传 3 张。"}
      </small>
      {error && <small role="alert">{error}</small>}
    </section>
  );
}
