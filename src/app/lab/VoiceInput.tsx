"use client";

import { Check, LoaderCircle, Mic, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { audioIssue, seconds, wav } from "@/lib/voice";

type Session = {
  controller: AbortController;
  context: AudioContext;
  stream?: MediaStream;
  node?: AudioWorkletNode | ScriptProcessorNode;
  timer?: number;
  chunks: Float32Array[];
  frames: number;
  stopped: boolean;
  finishing?: boolean;
  flushed?: () => void;
};

function release(s: Session) {
  window.clearTimeout(s.timer);
  s.stopped = true;
  if (s.node) {
    if ("port" in s.node) s.node.port.close();
    else s.node.onaudioprocess = null;
    s.node.disconnect();
  }
  s.stream?.getTracks().forEach((t) => t.stop());
  if (s.context.state !== "closed") void s.context.close().catch(() => {});
}

export function VoiceInput({
  enabled,
  hint,
  onActive,
  onText,
  onError,
}: {
  enabled: boolean;
  hint?: string;
  onActive: (value: boolean) => void;
  onText: (value: string) => void;
  onError: (value: string) => void;
}) {
  const [phase, setPhase] = useState<
    "idle" | "asking" | "recording" | "waiting"
  >("idle");
  const [elapsed, setElapsed] = useState(0);
  const bars = useRef<HTMLDivElement>(null);
  const current = useRef<Session | null>(null);
  const cancel = useCallback(() => {
    const s = current.current;
    if (!s) return;
    current.current = null;
    s.controller.abort();
    release(s);
    setPhase("idle");
    onActive(false);
  }, [onActive]);

  useEffect(() => {
    if (!enabled) cancel();
    const background = () => {
      if (document.hidden) cancel();
    };
    document.addEventListener("visibilitychange", background);
    window.addEventListener("pagehide", cancel);
    window.addEventListener("daybites-pause", cancel);
    return () => {
      document.removeEventListener("visibilitychange", background);
      window.removeEventListener("pagehide", cancel);
      window.removeEventListener("daybites-pause", cancel);
      cancel();
    };
  }, [enabled, cancel]);

  async function finish(s: Session) {
    if (current.current !== s || s.stopped) return;
    if (document.hidden) {
      cancel();
      return;
    }
    if (s.finishing) return;
    s.finishing = true;
    if (s.node && "port" in s.node && s.frames < s.context.sampleRate * seconds) {
      const port = s.node.port;
      await new Promise<void>((resolve) => {
        const timer = window.setTimeout(resolve, 120);
        s.flushed = () => { window.clearTimeout(timer); resolve(); };
        port.postMessage("flush");
      });
      if (current.current !== s || s.stopped) return;
      if (document.hidden) return cancel();
    }
    const sampleRate = s.context.sampleRate;
    release(s);
    setPhase("waiting");
    const samples = new Float32Array(s.frames);
    let offset = 0;
    for (const chunk of s.chunks) {
      samples.set(chunk, offset);
      offset += chunk.length;
    }
    s.chunks = [];
    const body = wav(samples, sampleRate);
    const issue = audioIssue(body);
    if (issue) {
      cancel();
      onError(issue);
      return;
    }
    s.timer = window.setTimeout(() => s.controller.abort(), 30000);
    try {
      const response = await fetch("/api/voice/transcribe", {
        method: "POST",
        body,
        headers: { "Content-Type": "audio/wav" },
        signal: s.controller.signal,
        redirect: "error",
        cache: "no-store",
      });
      const data = await response.json();
      if (current.current !== s || document.hidden) return;
      if (response.ok && typeof data.text === "string" && data.text.trim())
        onText(data.text.trim());
      else onError(data.error || "没有听清，请再说一次");
    } catch {
      if (current.current === s) onError("语音识别未完成，请检查网络后重试");
    } finally {
      if (current.current === s) cancel();
    }
  }

  async function start() {
    if (!enabled || current.current) return;
    onError("");
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext) {
      onError("此环境无法录音，请用系统浏览器打开 HTTPS 网页");
      return;
    }
    let context: AudioContext;
    try {
      context = new AudioContext();
    } catch {
      onError("无法启动录音，请关闭其他录音应用后重试");
      return;
    }
    const s: Session = {
      context,
      controller: new AbortController(),
      frames: 0,
      chunks: [],
      stopped: false,
    };
    current.current = s;
    setPhase("asking");
    setElapsed(0);
    onActive(true);
    const fail = (message: string) => {
      if (current.current === s && !s.stopped) {
        cancel();
        onError(message);
      }
    };
    s.timer = window.setTimeout(
      () => fail("麦克风启动超时，请检查权限"),
      25000,
    );
    try {
      // Resume inside the tap handler before Safari consumes user activation.
      const ready = context.resume().catch(() => false);
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
        },
      });
      if (current.current !== s || document.hidden) {
        stream.getTracks().forEach((t) => t.stop());
        if (current.current === s) cancel();
        return;
      }
      s.stream = stream;
      stream.getAudioTracks()[0].onended = () => fail("麦克风已断开，请重试");
      if ((await ready) === false) throw Error();
      if (current.current !== s) return;
      const source = context.createMediaStreamSource(stream);
      const levels = Array<number>(40).fill(0.1);
      const limit = context.sampleRate * seconds;
      const receive = (chunk: Float32Array) => {
        if (s.stopped || !chunk.length) return;
        const data = chunk.subarray(0, limit - s.frames);
        s.chunks.push(data);
        s.frames += data.length;
        let power = 0;
        for (const x of data) power += x * x;
        levels.shift();
        // Compress louder speech so the meter still shows changes near the mic.
        const rms = Math.sqrt(power / data.length);
        levels.push(0.1 + (0.9 * rms) / (rms + 0.12));
        const nodes = bars.current?.children;
        if (nodes)
          for (let i = 0; i < nodes.length; i++)
            (nodes[i] as HTMLElement).style.transform =
              "scaleY(" + levels[i] + ")";
        setElapsed(Math.floor(s.frames / context.sampleRate));
        if (s.frames >= limit) void finish(s);
      };
      if (context.audioWorklet) {
        try {
          await context.audioWorklet.addModule("/voice-pcm.js?v=2");
          if (current.current !== s) return;
          const node = new AudioWorkletNode(context, "voice-pcm", {
            channelCount: 1,
            channelCountMode: "explicit",
          });
          node.port.onmessage = (e) => e.data === "done" ? s.flushed?.() : receive(e.data);
          s.node = node;
        } catch {
          /* Older WebViews may expose audioWorklet without loading modules. */
        }
      }
      if (current.current !== s) return;
      if (!s.node) {
        const node = context.createScriptProcessor(2048, 1, 1);
        node.onaudioprocess = (e) =>
          receive(e.inputBuffer.getChannelData(0).slice());
        s.node = node;
      }
      // Both nodes output silence. Never loop the microphone back to speakers.
      source.connect(s.node).connect(context.destination);
      window.clearTimeout(s.timer);
      s.timer = window.setTimeout(() => void finish(s), seconds * 1000);
      setPhase("recording");
    } catch (e) {
      fail(
        e instanceof DOMException && e.name === "NotAllowedError"
          ? "麦克风权限未开启，请在系统或浏览器设置中允许录音。旧版安卓客户端请更新或用浏览器打开。"
          : "无法使用麦克风，请检查设备后重试",
      );
    }
  }

  if (phase === "idle")
    return (
      <button
        className="voice-mic"
        type="button"
        aria-label={hint || "语音输入"}
        title={hint}
        disabled={!enabled}
        onClick={start}
      >
        <Mic size={22} />
      </button>
    );
  return (
    <div className="voice-row">
      <button type="button" aria-label="取消语音输入" onClick={cancel}>
        <X size={21} />
      </button>
      {phase === "recording" ? (
        <>
          <time>0:{String(elapsed).padStart(2, "0")}</time>
          <div className="voice-levels" ref={bars} aria-hidden="true">
            {Array.from({ length: 40 }, (_, i) => (
              <i key={i} />
            ))}
          </div>
          <button
            type="button"
            className="voice-done"
            aria-label="结束录音并转写"
            onClick={() => {
              if (current.current) void finish(current.current);
            }}
          >
            <Check size={22} />
          </button>
        </>
      ) : (
        <span role="status">
          <LoaderCircle size={16} />
          {phase === "asking" ? "正在开启麦克风…" : "正在转写…"}
        </span>
      )}
    </div>
  );
}
