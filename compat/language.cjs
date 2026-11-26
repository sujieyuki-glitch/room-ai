const assert = require("node:assert/strict");
const path = require("node:path");
const { createRequire } = require("node:module");

const original = process.env.ROOMIE_ORIGINAL_ROOT ?? path.resolve(__dirname, "../../roomie-ai");
const load = createRequire(path.join(original, "package.json"));
const { chromium } = load("playwright");
const sharp = load("sharp");
const base = process.env.ROOM_AI_TEST_URL ?? "http://127.0.0.1:3012";

(async () => {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  const page = await browser.newPage({ locale: "en-CA" });
  let project;
  try {
    await page.goto(base);
    await page.getByRole("heading", { name: "Your projects" }).waitFor();
    await page.getByRole("button", { name: "Switch to Simplified Chinese" }).click();
    await page.getByRole("heading", { name: "你的项目" }).waitFor();
    assert.equal(await page.locator("html").getAttribute("lang"), "zh-CN");
    await page.getByRole("button", { name: "开始新项目" }).click();
    await page.waitForURL(/\/projects\/prj_/);
    project = page.url();
    await page.getByLabel("选择房间照片").setInputFiles({
      name: "room.jpg", mimeType: "image/jpeg",
      buffer: await sharp({ create: { width: 90, height: 100, channels: 3, background: "#f1e4c9" } }).jpeg().toBuffer(),
    });
    await page.getByRole("heading", { name: "告诉 Roomie 你想要什么" }).waitFor();
    await page.getByLabel("预算（人民币）").waitFor();
    await page.getByRole("radio", { name: "卧室", exact: true }).click();
    await page.getByRole("button", { name: "温馨", exact: true }).click();
    await page.getByText("不限预算", { exact: true }).click();
    const sent = page.waitForRequest(request => request.url().endsWith("/messages") && request.method() === "POST");
    await page.getByRole("button", { name: "开始设计" }).click();
    assert.equal((await sent).headers()["x-room-ai-locale"], "zh-CN");
    await page.getByRole("button", { name: "普通窗台" }).click();
    await page.getByRole("button", { name: "暖调木色" }).click();
    await page.getByText("方案已完成", { exact: true }).waitFor();
    await page.getByRole("tab", { name: "设计工作室" }).click();
    await page.getByRole("slider", { name: "比较改造前后" }).waitFor();
    await page.getByRole("tab", { name: "购物清单" }).click();
    await page.getByRole("heading", { name: "预算" }).waitFor();
    const purchase = page.locator('a[href^="https://www.ikea.cn/cn/zh/p/"]').first();
    await purchase.waitFor();
    await page.getByRole("tab", { name: "工作区" }).click();
    await page.getByText(/2\.59 × 3\.2 米/).waitFor();
    await page.getByRole("tab", { name: "执行计划" }).click();
    await page.getByRole("heading", { name: "改造计划" }).waitFor();
    await page.reload();
    await page.getByRole("button", { name: "切换到英文" }).click();
    await page.getByRole("tab", { name: "Design Studio" }).waitFor();
    assert.equal(await page.locator("html").getAttribute("lang"), "en");
    console.log("Passed: Chinese UI and Agent, IKEA China links, RMB budget, metric room dimensions, persisted language, and switch back to English");
  } finally {
    if (project) await page.request.delete(new URL("/api/projects/" + project.split("/").at(-1), project).href).catch(() => {});
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
