"use client";

import { useEffect, useState, type FormEvent } from "react";

export default function Upgrade({ version }: { version: 1 | 2 | 3 | null }) {
  const [state, setState] = useState<"checking" | "login" | "ready" | "failed">(
    "checking",
  );
  const [note, setNote] = useState("");
  const [address, setAddress] = useState("");

  async function check(code?: string) {
    setState("checking");
    setNote("");
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 12000);
    try {
      const response = await fetch("/api/session", {
        cache: "no-store",
        signal: controller.signal,
        ...(code
          ? {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ code }),
            }
          : {}),
      });
      const data = await response.json();
      if (response.status === 401 || response.status === 429) {
        setState("login");
        setNote(data.error || "请核对邀请码。");
      } else if (!response.ok) setState("failed");
      else setState(data.account && !data.account.local ? "ready" : "login");
    } catch {
      setState("failed");
    } finally {
      clearTimeout(timer);
    }
  }
  useEffect(() => {
    setAddress(new URL("/android", window.location.origin).href);
    if (version !== 1) void check();
  }, [version]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(address);
      setNote("已复制，请粘贴到手机浏览器打开。");
    } catch {
      setNote("请长按上方地址，选择复制。");
    }
  }
  function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const code = String(
      new FormData(event.currentTarget).get("code") ?? "",
    ).trim();
    if (code) void check(code);
  }
  return (
    <main
      style={{ maxWidth: 440, margin: "0 auto", padding: "12vh 20px 40px" }}
    >
      <div
        className="stack"
        style={{
          padding: 22,
          borderRadius: 24,
          background: "#fff",
          border: "1px solid var(--line)",
          boxShadow: "0 8px 30px #49361410",
        }}
      >
        <div className="row">
          <img src="/art/mark.svg" width="42" height="42" alt="" />
          <strong>食迹 · DayBites</strong>
        </div>
        <h1 style={{ fontSize: 24 }}>
          {version ? "请升级到 Beta 4" : "下载食迹安卓版"}
        </h1>
        <p>
          {version
            ? "当前为 Beta " + version + "，更新后才能继续使用。"
            : "Beta 4 支持语音输入，说完可修改文字再发送。"}
          请直接覆盖安装，无需卸载。
        </p>
        {version !== 1 && (
          <>
            {state === "checking" && <p role="status">正在检查登录状态…</p>}
            {state === "failed" && (
              <button className="secondary" onClick={() => void check()}>
                连接失败，重新检查
              </button>
            )}
            {state === "login" && (
              <form className="stack" onSubmit={login}>
                <p>请用原来的邀请码登录后更新。</p>
                <input
                  aria-label="邀请码"
                  autoComplete="off"
                  name="code"
                  type="password"
                  maxLength={128}
                  required
                  placeholder="输入邀请码"
                />
                <button className="primary">登录</button>
              </form>
            )}
            {state === "ready" && (
              <a
                className="primary"
                style={{
                  textDecoration: "none",
                  textAlign: "center",
                  color: "inherit",
                }}
                href={
                  version === 2 || version === 3
                    ? "/api/android?check=1"
                    : "/api/android?download=latest"
                }
              >
                {version === 2 || version === 3 ? "立即更新并安装" : "下载安卓安装包"}
              </a>
            )}
          </>
        )}
        {version && (
          <>
            <p>
              {version === 1
                ? "此版本需用手机浏览器更新。"
                : "如果没有弹出安装提示，可以改用手机浏览器。"}
              复制下方地址，在浏览器中打开，用原邀请码登录并下载。
            </p>
            <div
              style={{
                userSelect: "all",
                overflowWrap: "anywhere",
                fontSize: 15,
              }}
            >
              {address}
            </div>
            <button
              className={version === 1 ? "primary" : "secondary"}
              disabled={!address}
              onClick={copy}
            >
              复制下载地址
            </button>
          </>
        )}
        {note && <p role="status">{note}</p>}
        <small>安装时请核对应用名称为「食迹」，按系统提示确认安装。</small>
      </div>
    </main>
  );
}
