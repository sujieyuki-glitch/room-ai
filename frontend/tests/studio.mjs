import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.ROOM_AI_PLAYWRIGHT ?? "playwright");
const base = process.env.ROOM_AI_TEST_URL ?? "http://127.0.0.1:3000";
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  const page = await browser.newPage({ locale: "en-CA" });
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto(base);
  await page.getByRole("button", { name: "Switch to Chinese" }).click();
  await page.getByRole("heading", { name: "项目", exact: true }).waitFor();
  await page.getByRole("textbox", { name: "房间名称" }).fill("测试客厅");
  await page.getByRole("button", { name: "新建项目" }).click();
  await page.getByRole("heading", { name: "测试客厅" }).waitFor();
  const photo = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a8f0AAAAASUVORK5CYII=", "base64");
  await page.locator('input[type="file"][aria-label="房间照片"]').setInputFiles({
    name: "room.png", mimeType: "image/png", buffer: photo,
  });
  await page.getByRole("img", { name: "房间照片" }).waitFor();
  await page.getByRole("radio", { name: "客厅", exact: true }).click();
  await page.getByRole("button", { name: "舒适", exact: true }).click();
  await page.getByLabel("预算（人民币）").fill("60");
  await page.getByRole("button", { name: "开始设计" }).click();
  await page.getByRole("button", { name: "暖调木色" }).click();
  await page.getByText("方案已完成", { exact: true }).waitFor();
  await page.getByRole("tab", { name: "设计方案" }).click();
  await page.getByRole("img", { name: "效果图" }).waitFor();
  const slider = page.getByRole("slider", { name: "比较改造前后" });
  await slider.press("Home");
  await slider.press("ArrowRight");
  assert.equal(await slider.inputValue(), "1");
  await page.getByRole("radio", { name: "商品效果图", exact: true }).click();
  await page.getByRole("button", { name: /商品效果图 · v1/ }).waitFor();
  await page.getByRole("radio", { name: "灵感图", exact: true }).click();
  await page.getByRole("button", { name: "让灯光更暖" }).click();
  await page.getByRole("button", { name: /修订 · v2/ }).waitFor();
  await page.getByRole("tab", { name: "购物清单" }).click();
  await page.getByLabel("预算使用情况").waitFor();
  await page.getByRole("heading", { name: "测试针织毯" }).waitFor();
  await page.getByRole("tab", { name: "执行计划" }).click();
  await page.getByRole("checkbox", { name: "布置针织毯" }).click();
  await page.getByText(/1 \/ \d+ 项已完成/).waitFor();
  await page.reload();
  await page.getByRole("tab", { name: "执行计划" }).click();
  assert.equal(await page.getByRole("checkbox", { name: "布置针织毯" }).isChecked(), true);
  const url = page.url();
  await page.getByRole("tab", { name: "工作区" }).click();
  await page.getByRole("heading", { name: "房间档案" }).waitFor();
  await page.getByRole("heading", { name: "改造进度" }).waitFor();
  await page.getByRole("button", { name: "切换主题" }).click();
  assert.equal(await page.locator("html").getAttribute("data-theme"), "dark");
  await page.reload();
  await page.waitForFunction(() => document.documentElement.dataset.theme === "dark");
  const stranger = await browser.newPage();
  await stranger.goto(url);
  await stranger.locator(".error-message").waitFor();
  assert.match(await stranger.locator(".error-message").innerText(), /isn't yours|找不到项目/);
  await page.getByRole("button", { name: "切换到英文" }).click();
  await page.getByRole("tab", { name: "Plan" }).waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "AI designer" }).click();
  assert.equal(await page.getByRole("dialog", { name: "AI designer" }).isVisible(), true);
  await page.keyboard.press("Escape");
  await page.getByRole("dialog", { name: "AI designer" }).waitFor({ state: "hidden" });
  assert.deepEqual(errors, []);
  await page.goto(base);
  const deleteCard = page.getByRole("button", { name: "Delete project 测试客厅" });
  page.once("dialog", dialog => void dialog.dismiss());
  await deleteCard.click();
  assert(await page.getByRole("link", { name: /测试客厅/ }).isVisible());
  page.once("dialog", dialog => void dialog.accept());
  await deleteCard.click();
  await page.getByRole("link", { name: /测试客厅/ }).waitFor({ state: "detached" });

  const mixed = await browser.newPage({ locale: "en-CA" });
  await mixed.goto(base);
  await mixed.getByRole("textbox", { name: "Room name" }).fill("Open plan");
  await mixed.getByRole("button", { name: "New project" }).click();
  await mixed.getByRole("heading", { name: "Open plan" }).waitFor();
  await mixed.locator('input[type="file"][aria-label="Room photos"]').setInputFiles({
    name: "room.png", mimeType: "image/png", buffer: photo,
  });
  await mixed.getByRole("img", { name: "Room photos" }).waitFor();
  await mixed.getByRole("button", { name: "Cozy", exact: true }).click();
  await mixed.getByRole("checkbox", { name: "No budget limit" }).check();
  await mixed.getByRole("button", { name: "Start design" }).click();
  await mixed.getByRole("button", { name: "Living + dining", exact: true }).waitFor();
  await mixed.getByRole("switch", { name: "Autopilot" }).click();
  await mixed.getByText(/Assumptions I made/).waitFor();
  await mixed.getByRole("tab", { name: "Shopping list" }).click();
  await mixed.getByRole("heading", { name: "Mock compact sofa" }).waitFor();
  await mixed.getByRole("heading", { name: "Mock dining table" }).waitFor();
  await mixed.request.delete(new URL("/api/projects/" + mixed.url().split("/").at(-1), base).href);
  const bedroom = await browser.newPage({ locale: "en-CA" });
  await bedroom.goto(base);
  await bedroom.getByRole("textbox", { name: "Room name" }).fill("Bedroom check");
  await bedroom.getByRole("button", { name: "New project" }).click();
  await bedroom.getByRole("heading", { name: "Bedroom check" }).waitFor();
  await bedroom.locator('input[type="file"][aria-label="Room photos"]').setInputFiles({
    name: "room.png", mimeType: "image/png", buffer: photo,
  });
  await bedroom.getByRole("img", { name: "Room photos" }).waitFor();
  await bedroom.getByRole("radio", { name: "Bedroom", exact: true }).click();
  await bedroom.getByRole("button", { name: "Cozy", exact: true }).click();
  await bedroom.getByRole("checkbox", { name: "No budget limit" }).check();
  await bedroom.getByRole("button", { name: "Start design" }).click();
  await bedroom.getByRole("button", { name: "Just a ledge", exact: true }).click();
  await bedroom.getByRole("button", { name: "Window Cocoon", exact: true }).click();
  await bedroom.getByRole("banner").getByText("Plan ready", { exact: true }).waitFor();
  await bedroom.request.delete(new URL("/api/projects/" + bedroom.url().split("/").at(-1), base).href);
  console.log("Passed: bilingual UI, upload, design choice, comparison, two render kinds, revision history, budget, task persistence, theme, privacy, mobile drawer, open-plan autopilot, and bedroom clarification");
} finally {
  await browser.close();
}
