// Run from backend. No root env files, real accounts or Next API in this fixture.
import { webkit, expect } from "@playwright/test";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { cpSync, mkdtempSync, rmSync, symlinkSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { createInterface } from "node:readline";

const dir = mkdtempSync(join(tmpdir(), "daybites-web-"));
const env = { PATH: process.env.PATH, HOME: dir, NEXT_TELEMETRY_DISABLED: "1", DAYBITES_CHAT: "1" };
const children = [];
function start(cmd, args, cwd) {
  const child = spawn(cmd, args, { cwd, env, stdio: ["ignore", "pipe", "inherit"] });
  children.push(child);
  return createInterface({ input: child.stdout });
}
let browser;
try {
  for (const file of ["src", "public", "tsconfig.json", "package.json", "next.config.ts"]) {
    cpSync("../" + file, join(dir, file), { recursive: true });
  }
  symlinkSync(resolve("../node_modules"), join(dir, "node_modules"));
  const api = start(".venv/bin/python", ["smoke.py"], ".");
  const { code, port } = JSON.parse((await once(api, "line"))[0]);
  env.DAYBITES_API_PORT = String(port);
  const next = start(process.execPath, ["node_modules/next/dist/bin/next", "dev", "--webpack", "-H", "127.0.0.1", "-p", "0"], dir);
  let origin;
  for await (const line of next) {
    const match = line.match(/http:\/\/127\.0\.0\.1:\d+/);
    if (match) origin = match[0];
    if (line.includes("Ready")) break;
  }
  if (!origin) throw Error("Next did not start");
  browser = await webkit.launch();
  const page = await browser.newPage({viewport:{width:390,height:844},isMobile:true});
  // Use a synthetic stream. Never request the host microphone or an external ASR.
  await page.addInitScript(() => {
    MediaDevices.prototype.getUserMedia = async () => {
      if (window.denyVoice) throw new DOMException("denied", "NotAllowedError");
      const ctx = new AudioContext();
      const dest = ctx.createMediaStreamDestination();
      const source = ctx.createOscillator();
      const volume = ctx.createGain();
      volume.gain.value = 0.02;
      source.connect(volume).connect(dest);
      source.start();
      window.voiceTrack = dest.stream.getAudioTracks()[0];
      window.stopTone = () => ctx.close();
      return dest.stream;
    };
  });
  let uploads = 0, meals = 0;
  await page.route("**/*", async route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== origin) return route.abort();
    if (!url.pathname.startsWith("/api/")) return route.continue();
    if (url.pathname === "/api/lab") meals++;
    if (url.pathname === "/api/voice/transcribe") {
      uploads++;
      const audio = req.postDataBuffer();
      if (audio.readUInt32LE(24)!==16000 || audio.readUInt16LE(22)!==1 || audio.length<16044)
        throw Error("unexpected WAV");
      if (uploads === 3) return route.abort();
      return route.fulfill({ json: { text: "苹果100克。" } });
    }
    const base = "http://127.0.0.1:" + port;
    const response = await route.fetch({url: base + url.pathname + url.search, headers:{...req.headers(),origin:base}});
    await route.fulfill({response});
  });
  await page.goto(origin);
  await page.locator("input").first().fill(code);
  await page.locator("input").first().press("Enter");
  const input = page.getByLabel("记餐输入框");
  const button = name => page.getByRole("button", {name, exact:true});
  await input.fill("午餐");
  await page.getByLabel("选择图片").setInputFiles("../public/icon-512.png");
  await page.locator("img[alt=待发送]").waitFor();
  for (const [i, expected] of ["午餐","午餐，苹果100克。","午餐，苹果100克。苹果100克。","午餐，苹果100克。苹果100克。"].entries()) {
    await button("语音输入").click();
    await expect(page.locator(".voice-row time")).toHaveText(/0:0[1-9]/);
    await expect.poll(() => page.locator(".voice-levels i").evaluateAll(nodes =>
      nodes.some(n => n.getBoundingClientRect().height > 4))).toBe(true);
    await button(i === 0 ? "取消语音输入" : "结束录音并转写").click();
    await button("语音输入").waitFor();
    await expect(input).toHaveValue(expected);
    if (await page.evaluate(() => window.voiceTrack.readyState) !== "ended")
      throw Error("recording still active");
    await page.evaluate(() => window.stopTone());
  }
  await page.evaluate(() => { window.denyVoice = true; });
  await button("语音输入").click();
  await expect(page.locator("p[role=alert]")).toContainText("权限");
  if (meals !== 0 || uploads !== 3) throw Error("unexpected auto-send");
  await button("移除照片").click();
  await input.fill("午餐苹果100g");
  await page.getByRole("button",{name:"发送",exact:true}).click();
  const mealSelect = page.getByLabel("草稿餐次");
  await expect(mealSelect).toHaveValue("lunch");
  await page.setViewportSize({width:320,height:680});
  await expect.poll(() => page.locator(".draft-actions").evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  await mealSelect.selectOption("dinner");
  await expect(page.getByText("确认记入晚餐")).toBeVisible();
  await input.fill("刚刚这个是午餐");
  await button("发送").click();
  await expect(mealSelect).toHaveValue("lunch");
  await page.setViewportSize({width:390,height:844});
  await page.getByText("确认记入午餐").click();
  const body = page.locator("body");
  await expect(body).toContainText(/已记入.*午餐.*苹果.*53 kcal/);
  for (const [tab, expected] of [["账本",/苹果\s*100 g/],["食品库","添加食品"],["我的","剩余 19 次"]]) {
    await page.getByText(tab,{exact:true}).last().click();
    await expect(body).toContainText(expected);
  }
  console.log("WebKit mobile smoke passed");
} finally {
  await browser?.close();
  for (const child of children.reverse()) {
    if (child.exitCode === null && child.signalCode === null) {
      const done = once(child,"exit");
      child.kill();
      await done;
    }
  }
  rmSync(dir,{recursive:true,force:true});
}
