// Take the figures of docs/src/content/docs/web-app.md with Playwright:
//   node scripts/web_screenshots.js   (needs `street-sweeper serve --port 8766` running;
//   set TRACKS_DIR to a folder of traces from scripts/fetch_traces.py for the tracks figure)
// Map tiles are OpenStreetMap, shown with their attribution.
const { chromium } = require("playwright");
const out = "docs/public/";
(async () => {
  const browser = await chromium.launch();
  const shot = async (page, name) => {
    await page.screenshot({ path: `${out}${name}.png` });
    require("child_process").execSync(
      `python3 -c "from PIL import Image; im=Image.open('${out}${name}.png').convert('RGB'); im.thumbnail((1400,1000)); im.save('${out}${name}.jpg',quality=80)" && rm ${out}${name}.png`,
    );
  };
  const open = async (viewport) => {
    const page = await browser.newPage({ viewport });
    await page.goto("http://127.0.0.1:8766");
    await page.waitForTimeout(1500);
    return page;
  };
  // A to B with example history
  let page = await open({ width: 1280, height: 800 });
  await page.mouse.click(400, 600);
  await page.mouse.click(800, 300);
  await page.click("#history");
  await page.click("#plan");
  await page.waitForFunction(() => document.getElementById("message").textContent.startsWith("Planned"));
  await shot(page, "web-app");
  // Options open, effort best
  await page.click("summary");
  await shot(page, "web-app-options");
  // Loops from home
  await page.selectOption("#effort", { index: 1 });
  await page.click("#mode-loops");
  await page.click("#plan");
  await page.waitForFunction(() => document.getElementById("message").textContent.startsWith("Planned"));
  await shot(page, "web-app-loops");
  // Loaded tracks (only with TRACKS_DIR: a folder of GPX files, e.g. from fetch_traces.py)
  if (process.env.TRACKS_DIR) {
    page = await open({ width: 1280, height: 800 });
    const dir = process.env.TRACKS_DIR;
    await page.setInputFiles("#files", [0, 1, 2].map((k) => `${dir}/trackpoints-${k}.gpx`));
    await page.waitForFunction(() => document.getElementById("message").textContent.startsWith("Loaded"));
    await page.mouse.click(400, 600);
    await page.mouse.click(800, 300);
    await page.click("#plan");
    await page.waitForFunction(() => document.getElementById("message").textContent.startsWith("Planned"));
    await shot(page, "web-app-tracks");
  }
  // Phone
  page = await open({ width: 390, height: 844 });
  await page.mouse.click(150, 400);
  await page.mouse.click(260, 250);
  await page.click("#history");
  await page.click("#plan");
  await page.waitForFunction(() => document.getElementById("message").textContent.startsWith("Planned"));
  await page.screenshot({ path: `${out}web-app-phone.png`, fullPage: true });
  require("child_process").execSync(
    `python3 -c "from PIL import Image; im=Image.open('${out}web-app-phone.png').convert('RGB'); im.thumbnail((600,1700)); im.save('${out}web-app-phone.jpg',quality=80)" && rm ${out}web-app-phone.png`,
  );
  await browser.close();
})();
