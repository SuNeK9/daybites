import { test } from "node:test";
import assert from "node:assert/strict";
import { workspaceApi } from "../src/client/workspace-api";
import type { JournalApi } from "../src/lib/contracts";

test("切换标签复用请求，写入后读取新结果，退出后清除", async () => {
  let reads = 0,
    sessions = 0;
  const source = {
    async session() {
      sessions++;
      return { id: "1", name: "A", local: false };
    },
    async read(day: string) {
      reads++;
      return { day };
    },
    async write(day: string) {
      return { day, undoToken: "saved" };
    },
    async logout() {},
  } as unknown as JournalApi;
  const api = workspaceApi(source);
  const day = "2026-12-16";
  await Promise.all([
    api.session(),
    api.session(),
    api.read(day),
    api.read(day),
  ]);
  assert.equal(sessions, 1);
  assert.equal(reads, 1);
  await api.write(day, { kind: "undo", token: "test", requestId: "test" });
  assert.equal((await api.read(day)).undoToken, "saved");
  assert.equal(reads, 1);
  await api.logout();
  await api.read(day);
  assert.equal(reads, 2);
});
