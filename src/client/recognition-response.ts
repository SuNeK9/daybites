import { withDeadline } from "./request-deadline";

// Gateways can send HTML or an empty body while the app is restarting.
export async function recognitionResponse(res: Response) {
  const data = await res.json().catch(() => null);
  return checkedResult(res.status, data);
}

function checkedResult(status: number, data: any) {
  const ok = status >= 200 && status < 300;
  if (
    !ok &&
    typeof data?.error === "string" &&
    /[一-鿿]/.test(data.error)
  ) {
    throw new Error(data.error);
  }
  if (status === 413) throw new Error("图片过大，请减少图片数量");
  if (status === 401) throw new Error("登录已过期，请重新登录");
  if (!ok || !data || typeof data !== "object" || Array.isArray(data)) {
    throw new Error("识别服务暂时不可用，请稍后重试");
  }
  return data;
}

export function recognitionError(error: unknown) {
  if (error instanceof Error) {
    if (error.name === "TimeoutError") return "识别超时，请稍后重试";
    if (error.name === "Error" && /[一-鿿]/.test(error.message))
      return error.message.replace(/[。]+$/, "");
  }
  return "未能收到识别结果，请检查网络后重试";
}

export async function progressResponse(
  res: Response,
  progress: (stage: string) => void,
) {
  if (
    !res.body ||
    !res.headers.get("content-type")?.includes("application/x-ndjson")
  )
    return recognitionResponse(res);
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += value;
    const lines = buffer.split("\n");
    buffer = lines.pop()!;
    for (const line of lines) {
      const event = JSON.parse(line);
      if (event.stage) progress(event.stage);
      else if (event.status)
        return checkedResult(event.status, event.data);
    }
  }
  throw Error("连接中断，请重试");
}

export function requestRecognition(
  path: "/api/lab" | "/api/lab/import",
  form: FormData,
  cancel: AbortSignal,
  timeout: number,
  progress?: (stage: string) => void,
) {
  // Choose one response format before posting. Never retry a billable upload.
  const stream = progress && typeof TextDecoderStream === "function" &&
    typeof ReadableStream !== "undefined" && typeof ReadableStream.prototype.pipeThrough === "function" &&
    "body" in Response.prototype;
  return withDeadline(timeout, async signal => {
    const res = await fetch(path, {
      method: "POST",
      headers: stream ? { "X-Meal-Progress": "1" } : undefined,
      body: form,
      signal,
    });
    return stream && progress ? progressResponse(res, progress) : recognitionResponse(res);
  }, cancel);
}
