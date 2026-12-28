// Same-origin enhancements only. No native JS bridge, form submission or invite access.
(() => {
  if (location.origin !== "https://daybites.rzhou.dpdns.org" || window.__dayBitesAndroid) return;
  window.__dayBitesAndroid = true;
  const selector = 'textarea[aria-label="记餐输入框"]';
  const prefix = "daybites.android.unsent.v1";
  let editor, key, previous, loading = false;
  function save() {
    if (!editor?.isConnected || !key || editor.value === previous) return;
    previous = editor.value;
    try {
      if (!previous.trim()) localStorage.removeItem(key);
      else localStorage.setItem(key, JSON.stringify({ text:previous, until:Date.now()+86400000 }));
    } catch { /* Draft storage is optional. */ }
  }
  async function bind(field) {
    loading = true;
    try {
      const response = await fetch("/api/session", { cache:"no-store" });
      if (!response.ok) return;
      const id = (await response.json()).account?.id;
      if (!id || !field.isConnected) return;
      editor = field;
      key = prefix + ":" + id;
      previous = null;
      const stored = JSON.parse(localStorage.getItem(key) || "null");
      if (stored?.until > Date.now() && typeof stored.text === "string" && !editor.value) {
        const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,"value").set;
        setter.call(editor, stored.text.slice(0,800));
        editor.dispatchEvent(new Event("input", { bubbles:true }));
        previous = editor.value;
      }
      save();
    } catch { /* A temporary failure should never block recording. */ }
    finally { loading = false; }
  }
  function observe() {
    const current = document.querySelector(selector);
    if (editor && !editor.isConnected) {
      if (!current && key) localStorage.removeItem(key);
      key = editor = null;
    }
    if (current && current !== editor && !loading && navigator.onLine) bind(current);
    save();
    const account = document.querySelector('.lab-shell[data-tab="account"] .lab-settings');
    if (account && !account.querySelector("#android-version")) {
      const update = document.createElement("button");
      update.className = "secondary";
      update.type = "button";
      const version = navigator.userAgent.match(/DayBitesAndroid\/([\w.-]+)/)?.[1] || "";
      update.textContent = "安卓版 " + version + "　检查应用更新";
      update.onclick = () => location.assign("/api/android?check=1");
      account.appendChild(update);
      const button = document.createElement("button");
      button.id = "android-version";
      button.className = "secondary";
      button.type = "button";
      button.textContent = "检查页面更新";
      button.onclick = async () => {
        button.disabled = true;
        try {
          const build = html => html.replaceAll('\\\\', '').replaceAll('\\', '').match(/"b":"([\w-]{12,})"/)?.[1];
          const here = build(document.documentElement.innerHTML);
          const res = await fetch("/", {cache:"no-store"});
          const latest = build(await res.text());
          if (!res.ok || !here || !latest) throw new Error();
          if (here === latest) button.textContent = "页面已是最新";
          else {
            button.textContent = "页面有更新，点此刷新";
            button.onclick = () => {
              if (confirm("刷新将丢弃未发送照片和待确认餐次，确定继续？")) location.reload();
            };
          }
        } catch { button.textContent = "检查失败，点此重试"; }
        finally { button.disabled = false; }
      };
      account.appendChild(button);
    }
  }
  document.addEventListener("input", save, true);
  document.addEventListener("visibilitychange", save);
  window.addEventListener("pagehide", save);
  window.addEventListener("online", observe);
  new MutationObserver(observe).observe(document.body, {subtree:true,childList:true});
  observe();
})();
