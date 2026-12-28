import { useCallback, useEffect, useRef, useState } from "react";
import { beijingDate, type LedgerView } from "@/lib/journal";
import { LedgerError } from "@/lib/errors";
import type { Account, Action, JournalApi } from "@/lib/contracts";
import { requestId } from "./request-id";
import { createPhotoCache } from "./photos";

export function useJournal(api: JournalApi) {
  const [account, setAccount] = useState<Account | null>();
  const [view, setView] = useState<LedgerView>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [cache] = useState(createPhotoCache);
  const lock = useRef(false);
  const retry = useRef<{ signature: string; id: string } | null>(null);

  const clear = useCallback(() => {
    setAccount(null);
    setView(undefined);
    cache.clear();
    retry.current = null;
  }, [cache]);

  const run = useCallback(async (operation: () => Promise<void>) => {
    if (lock.current) return;
    lock.current = true;
    setError("");
    setBusy(true);
    try {
      await operation();
    } catch (err) {
      if (err instanceof LedgerError && err.status === 401) clear();
      setError(err instanceof Error ? err.message : "操作失败，请重试。");
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }, [clear]);

  const initialize = useCallback((code?: string) => run(async () => {
    const user = code ? await api.login(code) : await api.session();
    setAccount(user);
    if (user) setView(await api.read(beijingDate()));
  }), [api, run]);

  useEffect(() => {
    void initialize();
    return () => cache.clear();
  }, [initialize, cache]);

  const read = useCallback(async (day: string) => { setView(await api.read(day)); }, [api]);

  // Keep the request id across a retry after a lost HTTP response.
  async function write(action: Action) {
    if (!view) throw new Error("账本还未加载完成。");
    const signature = JSON.stringify(action);
    if (retry.current?.signature !== signature) retry.current = { signature, id: requestId() };
    const next = await api.write(view.day, { ...action, requestId: retry.current.id });
    retry.current = null;
    if (action.kind === "undo") cache.clear();
    if (action.kind === "deleteMeal") cache.remove(action.day, action.meal);
    if (action.kind === "delete") {
      const removed = view.entries.find(entry => entry.id === action.entryId);
      if (removed) cache.remove(removed.day, removed.meal);
    }
    setView(next);
  }
  return {
    account, view, error, busy, run, initialize, read, write, cache,
    resetError: () => setError(""),
    logout: () => run(async () => { await api.logout(); clear(); }),
  };
}
