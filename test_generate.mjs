import { chromium } from 'playwright';

const browser = await chromium.launch({
  headless: true,
  args: [
    '--use-gl=angle',
    '--use-angle=swiftshader',
    '--enable-unsafe-swiftshader',
    '--ignore-gpu-blocklist',
    '--disable-gpu-sandbox',
    '--disable-dev-shm-usage',
    '--js-flags=--max-old-space-size=4096',
  ],
});
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const logs = [];
page.on('console', (msg) => logs.push(`[${msg.type()}] ${msg.text()}`));
page.on('pageerror', (err) => logs.push(`[pageerror] ${err.message}`));
page.on('crash', () => {
  console.log('PAGE CRASHED');
  console.log(logs.slice(-120).join('\n'));
});
page.on('requestfailed', (req) =>
  logs.push(`[requestfailed] ${req.url()} ${req.failure()?.errorText}`)
);

const viewerParam = process.env.VIEWER === '0' ? '0' : '1';
const baseUrl = process.env.BASE_URL || 'http://localhost:5173/';
await page.goto(`${baseUrl}?viewer=${viewerParam}&lang=zh`, {
  waitUntil: 'networkidle',
});
await page.waitForFunction(
  () => document.querySelector('#skinName')?.textContent?.includes('海龙'),
  null,
  { timeout: 30000 }
);
console.log('skin loaded:', await page.locator('#skinName').textContent());
console.log('skin meta:', await page.locator('#skinMeta').textContent());

await page.click('#generateBtn');
console.log('generate clicked at', new Date().toISOString());

const progress = await page.locator('#progress');
await progress.waitFor({ state: 'visible', timeout: 15000 });
console.log('progress visible');

try {
  await page.waitForSelector('#downloadLitematic:not([disabled])', {
    timeout: 300000,
  });
  console.log('litematic ready at', new Date().toISOString());
} catch (error) {
  console.log('GENERATION TIMEOUT/FAIL');
  try {
    console.log('progress title:', await page.locator('#progressTitle').textContent({ timeout: 3000 }));
    console.log('progress log:\n' + (await page.locator('#progressLog').textContent({ timeout: 3000 })));
    await page.screenshot({ path: 'shot_gen_fail.png', timeout: 5000 });
  } catch (inner) {
    console.log('diagnostics failed:', inner.message);
  }
  console.log('--- console tail ---\n' + logs.slice(-120).join('\n'));
  await browser.close();
  process.exit(1);
}

const stats = await page.$$eval('#stats .stat', (nodes) =>
  nodes.map((n) => ({
    label: n.querySelector('span')?.textContent,
    value: n.querySelector('strong')?.textContent,
  }))
);
console.log('stats:', JSON.stringify(stats));

// wait for 3D viewer
if (process.env.SKIP_VIEWER === '1') {
  console.log('viewer skipped (SKIP_VIEWER=1)');
} else {
  try {
    await page.waitForSelector('#viewerBadge:not([hidden])', { timeout: 300000 });
    console.log('viewer badge visible');
  } catch {
    console.log('viewer badge NOT visible');
  }
  console.log('viewerLoading visible:', await page.locator('#viewerLoading').isVisible());
}

await page.waitForTimeout(6000);
await page.screenshot({ path: 'shot_generated.png', timeout: 120000 });

// check canvas has non-trivial pixels
const canvasInfo = await page.evaluate(() => {
  const canvas = document.querySelector('#viewer');
  return { width: canvas.width, height: canvas.height };
});
console.log('canvas:', JSON.stringify(canvasInfo));

// test download link blob size
const downloadInfo = await page.evaluate(() => {
  const btn = document.querySelector('#downloadLitematic');
  return { disabled: btn.disabled, text: btn.textContent.trim() };
});
console.log('download:', JSON.stringify(downloadInfo));

console.log('--- console tail ---');
console.log(logs.slice(-60).join('\n'));

await browser.close();
