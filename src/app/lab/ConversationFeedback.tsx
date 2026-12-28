import { useRef, useState } from "react";
import { submitFeedback } from "@/client/api";
import { requestId } from "@/client/request-id";
import type { Turn } from "@/lib/chat-window";

export function ConversationFeedback({ day, turns, disabled }: {
  day: string;
  turns: Turn[];
  disabled: boolean;
}) {
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState("");
  const [failure, setFailure] = useState<{ ids: string; message: string }>();
  const attempt = useRef<{ ids: string; id: string } | null>(null);
  const pending = useRef(false);
  const ids = JSON.stringify(turns.map(turn => turn.id));
  const complete = turns.length > 0 && turns.every(turn => turn.day === day && turn.id);
  const submitted = sent === ids;
  const error = failure?.ids === ids ? failure.message : "";
  const blocked = disabled || !complete || sending || submitted;

  async function submit() {
    if (pending.current || blocked) return;
    pending.current = true;
    setSending(true);
    setFailure(undefined);
    try {
      if (attempt.current?.ids !== ids) attempt.current = { ids, id: requestId() };
      const body = new FormData();
      body.set("id", attempt.current.id);
      body.set("day", day);
      body.set("turnIds", ids);
      await submitFeedback(body);
      setSent(ids);
    } catch (e) {
      setFailure({ ids, message: e instanceof Error ? e.message : "提交失败，请重试。" });
    } finally {
      pending.current = false;
      setSending(false);
    }
  }

  return <div className="conversation-feedback">
    <button type="button" className="chat-feedback" disabled={blocked} onClick={submit}
      title={complete ? "直接提交今天全部问答、照片解析文字和当时明细给维护人员，不含原图" : "暂无可提交的对话"}>
      <strong aria-live="polite">{sending ? "提交中…" : submitted ? `已反馈 ${turns.length} 轮` : "反馈今日对话"}</strong>
    </button>
    {error && <p role="alert">{error}</p>}
  </div>;
}
