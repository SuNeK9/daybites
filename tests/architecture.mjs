// Standalone diagram acceptance. Run from the project root. No application server.
import assert from "node:assert/strict";
import {existsSync} from "node:fs";
import path from "node:path";
import {pathToFileURL} from "node:url";
import {chromium, webkit} from "@playwright/test";

const engine = process.env.DAYBITES_TEST_BROWSER ?? "chromium";
assert(["chromium","msedge","webkit"].includes(engine));
const browser = await (engine === "webkit" ? webkit : chromium).launch({
  ...(engine === "msedge" ? {channel:"msedge"} : {}), headless:true
});
const capture = process.env.DAYBITES_DIAGRAM_SCREENSHOTS === "1";
const url = pathToFileURL(path.resolve("docs/refactor/architecture.html")).href;
const requests = [], errors = [];
try {
  const page = await browser.newPage({reducedMotion:"reduce", viewport:{width:1440,height:990}});
  page.setDefaultTimeout(5500);
  page.on("pageerror", e => errors.push(e.message));
  page.on("request", r => requests.push(r.url()));
  const shot = async (name, fullPage = false) => {
    if (capture) await page.screenshot({path:name + ".png", fullPage});
  };
  const fits = async label => {
    const overflow = await page.evaluate(() => [
      document.documentElement, ...document.querySelectorAll(".board,.map,.tabs,.infra,.detail,.machine,button.n")
    ].filter(el => el.scrollWidth > el.clientWidth + 1).map(el => el.className || el.tagName));
    assert.deepEqual(overflow, [], label);
  };
  await page.goto(url);
  await page.waitForSelector(".route", {state:"attached"});
  await shot("desktop", true);
  const nodes = page.locator("[data-id]");
  assert.equal(await nodes.count(),16);
  for (const node of await nodes.all()){
    await node.hover();
    assert.equal(await page.innerText("h2"), await node.getAttribute("data-id")==="core" ?
      "智能体运行框架" : await node.locator("strong").innerText());
    assert((await page.innerText("#explain")).length > 30);
    assert((await page.innerText("#sample")).length > 15);
    const refs = (await page.innerText(".status code")).split(" · ");
    for (const source of refs) {
      const target = source.includes("/") ? source : path.join(path.dirname(refs[0]),source);
      assert.ok(existsSync(target),target);
    }
  }
  await page.click("[data-id=task]");
  await page.hover("[data-id=model]");
  assert.equal(await page.innerText("h2"),"任务状态");
  await page.keyboard.press("Escape");
  await page.hover("[data-id=ui]");
  assert.equal(await page.innerText("h2"),"用户端");
  await page.keyboard.press("Tab");
  assert.equal(await page.innerText("h2"),"上下文");
  await page.click("[data-tab=edit]");
  await page.keyboard.press("ArrowRight");
  assert.match(await page.innerText("#label"),/^第 2 步/);
  await page.keyboard.press("ArrowLeft");
  assert.match(await page.innerText("#label"),/^第 1 步/);
  for(const [w,h] of [[1440,900],[1280,720],[1160,820],[900,920],[861,900],[860,900],[768,1024],[390,844],[320,640]]){
    await page.setViewportSize({width:w,height:h});
    await page.click("[data-tab=home]");
    const hidden=w<=860?".desktopOnly":".mobileOnly";
    assert.equal(await page.locator(hidden+":visible").count(),0,"unexpected hint "+w);
    if(w===1280)await shot("laptop");
    if(w===390)await shot("mobile",true);
    await page.click("#hostButton");
    assert.equal(await page.locator("#hosting").getAttribute("open"),"");
    assert.equal(await page.locator("[data-host]").count(),6);
    for (const host of await page.locator("[data-host]").all()){
      if(w>860)await host.hover();else await host.click();
      assert.equal(await host.getAttribute("aria-pressed"),"true");
      assert((await page.innerText("#hostDetail")).length > 25);
      await fits("hosting "+w);
    }
    await page.click("[data-host=service]");
    if (w===1440||w===320) await shot("host-"+w);
    await page.click("#hosting summary");
    await page.click("#gloss");
    assert.equal(await page.locator("#terms [data-link]").count(),12);
    await fits("glossary "+w);
    await page.click("#terms [data-link=commit]");
    assert.equal(await page.innerText("h2"),"写入服务");
    if(w<=860) await page.click(".close");
    await page.click("#terms summary");
    for (const name of ["meal","edit","read","recover"]){
      await page.click("[data-tab="+name+"]");
      const len=await page.locator("[data-index]").count();
      assert(len>=6);
      for(let i=0;i<len;i++){
        assert((await page.innerText("#label")).startsWith("第 "+(i+1)+" 步"),name+i);
        assert.equal(await page.innerText("#sample"),await page.innerText("#story"));
        if(w===390&&name==="edit"&&i===5)await shot("mob-step");
        await fits(name+" "+w);
        await page.locator(w<=860?".mobileNav .next":".walk .next").click();
      }
      assert.equal(await page.getAttribute("[data-tab=home]","aria-pressed"),"true");
    }
    console.log(engine,w,"OK");
  }
  await page.emulateMedia({media:"print"});
  assert.equal(await page.locator("aside").isVisible(), true);
  assert.equal(await page.locator(".tools").isVisible(), false);
  assert.deepEqual(requests.filter(u=>u!==url),[]);
  assert.deepEqual(errors,[]);
} finally {
  await browser.close();
}
