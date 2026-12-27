// Take the figures of docs/src/content/docs/web-app.md with Playwright, and check the page on
// the way: any error in the console, or a step that does not finish, ends the script.
//   uv run street-sweeper serve --port 8766 &
//   node scripts/web_screenshots.js [track files...]
// The track files are for the tracks figure, e.g. from scripts/fetch_traces.py.
const { chromium } = require("playwright");
const { execFileSync } = require("child_process");
const out = "docs/public/";
const tracks = process.argv.slice(2);

(async () => {
  const proxy = process.env.HTTPS_PROXY;
  const browser = await chromium.launch(
    proxy ? { proxy: { server: proxy, bypass: "127.0.0.1" } } : {},
  );
  const open = async (options) => {
    const context = await browser.newContext({ deviceScaleFactor: 2, ...options });
    const page = await context.newPage();
    page.on("pageerror", (error) => fail(error.message));
    await page.goto("http://127.0.0.1:8766");
    await idle(page);
    return page;
  };
  const fail = (text) => {
    console.error(text);
    process.exit(1);
  };
  const idle = async (page) => {
    await page.waitForFunction(() => !document.body.classList.contains("busy"), null, {
      timeout: 60000,
    });
    if (await page.locator("#message.error").count()) {
      fail(await page.textContent("#message"));
    }
    await page.waitForTimeout(2000); // the map images
  };
  const plan = async (page) => {
    await page.click("#plan");
    await idle(page);
    console.log(await page.textContent("#message"));
  };
  const shot = async (page, name, options = {}) => {
    const png = `${out}${name}.png`;
    await page.screenshot({ path: png, ...options });
    execFileSync("python3", [
      "-c",
      `import os, sys
from PIL import Image
png = sys.argv[1]
im = Image.open(png).convert("RGB")
im.thumbnail((1600, 1700))
im.save(png[:-3] + "jpg", quality=80)
os.remove(png)`,
      png,
    ]);
  };

  // loops from home, over made-up earlier runs
  let page = await open({ viewport: { width: 1280, height: 800 } });
  await page.click("#history");
  await idle(page);
  await plan(page);
  await shot(page, "web-app-loops");
  await page.click(".card:nth-child(1) .select");
  await page.click(".card:nth-child(1) summary");
  await page.waitForTimeout(500);
  await shot(page, "web-app-directions");

  // from A to B
  await page.click("[data-mode=route]");
  await page.mouse.click(250, 650);
  await plan(page);

  // every street of another map
  await page.selectOption("#maps", "manhattan");
  await idle(page);
  await page.click("[data-mode=everything]");
  await page.fill("#budget", "8");
  await plan(page);
  await shot(page, "web-app-everything");

  // recorded tracks
  if (tracks.length) {
    page = await open({ viewport: { width: 1280, height: 800 } });
    await page.setInputFiles("#files", tracks);
    await idle(page);
    console.log(await page.textContent("#message"));
    await page.evaluate(() => (document.getElementById("streets").open = true));
    await page.locator("#streets").scrollIntoViewIfNeeded();
    await page.waitForTimeout(300);
    await shot(page, "web-app-tracks");
  }

  // on a phone
  page = await open({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
  });
  await page.click("#history");
  await idle(page);
  await plan(page);
  await shot(page, "web-app-phone", { fullPage: true });
  await browser.close();
})();
