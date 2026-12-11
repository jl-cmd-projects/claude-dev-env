"use strict";

const { readFileSync } = require("node:fs");
const path = require("node:path");

const address = "https://reply-report.invalid/";
const csp = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; base-uri 'none'; form-action 'none'";

function loadPlaywright() {
  const globalRoot = process.platform === "win32" && process.env.APPDATA
    ? path.join(process.env.APPDATA, "npm", "node_modules")
    : path.resolve(path.dirname(process.execPath), "..", "lib", "node_modules");
  return require(require.resolve("playwright", { paths: [__dirname, globalRoot, path.dirname(globalRoot)] }));
}

async function main() {
  const html = readFileSync(0);
  const { chromium } = loadPlaywright();
  const browser = await chromium.launch({ timeout: 5000 });
  try {
    const page = await browser.newPage({
      viewport: { width: 1280, height: 900 },
      javaScriptEnabled: false,
      serviceWorkers: "block",
    });
    await page.route("**/*", route => route.request().url() === address && route.request().isNavigationRequest()
      ? route.fulfill({ headers: { "content-type": "text/html; charset=utf-8", "content-security-policy": csp }, body: html })
      : route.abort());
    await page.goto(address, { waitUntil: "load", timeout: 3000 });
    const visible = await page.locator("body").innerText({ timeout: 3000 });
    if (!visible.trim()) throw new Error("the page has no visible text");
    process.stdout.write(visible);
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  process.stderr.write(`${error.message.split("\n")[0]}\n`);
  process.exitCode = 1;
});
