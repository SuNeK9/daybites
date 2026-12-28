import test from "node:test";
import assert from "node:assert/strict";
import { requestId } from "../src/client/request-id";


test("HTTP 私网预览没有 crypto.randomUUID 也能生成可去重的请求 ID", () => {
  const source = { getRandomValues: crypto.getRandomValues.bind(crypto) };
  const id = requestId(source);
  assert.match(id, /^[\da-f]{8}-[\da-f]{4}-4[\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/);
  assert.notEqual(id, requestId(source));
});
