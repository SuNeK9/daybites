import type { Account, JournalApi } from "@/lib/contracts";
import type { LedgerView } from "@/lib/journal";

// One instance per open workspace. Never persist a signed-in account across reloads.
export function workspaceApi(source: JournalApi): JournalApi {
  const views = new Map<
    string,
    { until: number; value: Promise<LedgerView> }
  >();
  let user: Promise<Account | null> | undefined;
  let expires = 0;
  function clear() {
    views.clear();
    user = undefined;
  }
  return {
    ...source,
    session() {
      if (!user || Date.now() >= expires) {
        expires = Date.now() + 60000;
        const previous = user;
        user = source
          .session()
          .then(async (account) => {
            if (!account || (previous && (await previous)?.id !== account.id))
              views.clear();
            return account;
          })
          .catch((e) => {
            clear();
            throw e;
          });
      }
      return user;
    },
    async login(code) {
      clear();
      const account = await source.login(code);
      return account;
    },
    async logout() {
      clear();
      await source.logout();
    },
    read(day, fresh) {
      const hit = views.get(day);
      if (!fresh && hit && hit.until > Date.now()) return hit.value;
      const value = source.read(day).catch((e) => {
        if (views.get(day)?.value === value) views.delete(day);
        throw e;
      });
      if (views.size >= 7) views.delete(views.keys().next().value!);
      views.set(day, { until: Date.now() + 60000, value });
      return value;
    },
    invalidate(days) {
      for (const day of days) views.delete(day);
      user=undefined;
      source.invalidate?.(days);
    },
    async write(day, action) {
      const result = await source.write(day, action);
      views.clear();
      views.set(day, {
        until: Date.now() + 60000,
        value: Promise.resolve(result),
      });
      return result;
    },
  };
}
