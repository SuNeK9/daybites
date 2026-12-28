import { test } from "node:test";
import assert from "node:assert/strict";
import { recognitionResponse, recognitionError } from "../src/client/recognition-response";

test("识别网关返回网页、空响应或无效 JSON 时保留中文错误", async () => {
  for (const res of [new Response("<html>Bad Gateway</html>", { status:502 }), new Response(""), new Response("{")])
    await assert.rejects(recognitionResponse(res), /暂时不可用/);
  assert.match(recognitionError(new SyntaxError("The string did not match the expected pattern.")), /未能收到/);
  await assert.rejects(recognitionResponse(Response.json({error:"今日额度已用完"}, {status:429})), /今日额度已用完/);
  assert.deepEqual(await recognitionResponse(Response.json({foods:[]})), {foods:[]});
});

import { requestRecognition } from "../src/client/recognition-response";
import { withDeadline } from "../src/client/request-deadline";

test("旧 WebView 不支持流式解码时只上传一次，普通 JSON 仍能返回结果", async () => {
  const decoder = globalThis.TextDecoderStream;
  const fetcher = globalThis.fetch;
  let sent = 0;
  try {
    Reflect.set(globalThis, "TextDecoderStream", undefined);
    globalThis.fetch = async (_url, init) => {
      sent++;
      assert.equal(new Headers(init?.headers).has("X-Meal-Progress"), false);
      return new Response('{"foods":["小汤圆"]}');
    };
    const result = await requestRecognition("/api/lab", new FormData(), new AbortController().signal, 500, () => {});
    assert.equal(sent,1);
    assert.deepEqual(result.foods,["小汤圆"]);
  } finally {
    globalThis.TextDecoderStream = decoder;
    globalThis.fetch = fetcher;
  }
});

test("兼容超时与主动停止互不混淆", async () => {
  const wait = (signal: AbortSignal) => new Promise((_, reject) => {
    signal.addEventListener("abort", () => reject(new DOMException("Stopped","AbortError")));
  });
  const stop = new AbortController();
  const pending = withDeadline(500, wait, stop.signal);
  stop.abort();
  await assert.rejects(pending, {name:"AbortError"});
  await assert.rejects(withDeadline(5, wait), {name:"TimeoutError"});
});
