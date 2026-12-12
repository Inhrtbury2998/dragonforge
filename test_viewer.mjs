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
  ],
});
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
page.on('console', (msg) => {
  const text = msg.text();
  if (
    /schematic|renderer|atlas|pack|WebGL|error|fail|timeout|✓|🚀|📦/i.test(text) ||
    msg.type() === 'error'
  ) {
    console.log(`[${new Date().toISOString().slice(11, 19)}][${msg.type()}] ${text}`);
  }
});
page.on('pageerror', (err) => console.log('[pageerror]', err.message));
page.on('crash', () => console.log('PAGE CRASHED'));
page.on('requestfailed', (req) =>
  console.log('[requestfailed]', req.url(), req.failure()?.errorText)
);

const baseUrl = process.env.BASE_URL || 'http://localhost:5173/';
await page.goto(`${baseUrl}?debug=1`, { waitUntil: 'networkidle' });
await page.waitForFunction(() => window.__dragonforge, null, { timeout: 30000 });
console.log('debug hook ready');

await page.evaluate(async () => {
  const buffer = await fetch('assets/demo/dragon_center_spread.litematic').then((r) =>
    r.arrayBuffer()
  );
  window.__demoState = { status: 'pending' };
  window.__dragonforge
    .handleResult(
      {
        summary: {
          size: [347, 119, 195],
          blocks: 61680,
          types: 125,
          pose: 'spread',
        },
        litematic: buffer,
        nbt: buffer,
      },
      'demo_center_spread'
    )
    .then(() => {
      window.__demoState = { status: 'done' };
    })
    .catch((error) => {
      window.__demoState = { status: 'error', message: String(error?.message || error) };
    });
});
console.log('handleResult invoked');

const started = Date.now();
let state = null;
for (let i = 0; i < 40; i += 1) {
  await page.waitForTimeout(15000);
  state = await page.evaluate(() => ({
    demo: window.__demoState,
    loadingHidden: document.querySelector('#viewerLoading').hidden,
    loadingText: document.querySelector('#viewerLoadingText').textContent,
    badgeHidden: document.querySelector('#viewerBadge').hidden,
    canvas: {
      width: document.querySelector('#viewer').width,
      height: document.querySelector('#viewer').height,
    },
  }));
  console.log(
    `t=${Math.round((Date.now() - started) / 1000)}s`,
    JSON.stringify(state)
  );
  if (state.demo?.status === 'error') break;
  if (state.demo?.status === 'done' && state.loadingHidden) break;
}
console.log('final demo state:', JSON.stringify(state));

if (state?.demo?.status === 'done') {
  await page.waitForTimeout(5000);
  try {
    await page.screenshot({ path: 'shot_viewer.png', timeout: 120000 });
    console.log('screenshot saved');
  } catch (error) {
    console.log('screenshot failed:', error.message);
  }
}

await browser.close();
