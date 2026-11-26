const path = require("node:path");

const original = process.env.ROOMIE_ORIGINAL_ROOT ?? path.resolve(__dirname, "../../roomie-ai");

module.exports = {
  testDir: path.join(original, "tests-e2e"),
  outputDir: path.join(__dirname, "../.data/compat-results"),
  timeout: 90000,
  expect: { timeout: 12000 },
  fullyParallel: false,
  workers: 1,
  reporter: "list",
  use: {
    baseURL: process.env.ROOM_AI_TEST_URL ?? "http://127.0.0.1:3013",
    channel: "chrome",
    headless: true,
    viewport: { width: 1440, height: 1000 },
  },
};
