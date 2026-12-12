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
page.on('console', (msg) => {
  const text = msg.text();
  logs.push(`[${msg.type()}] ${text}`);
  if (msg.type() === 'error') console.log('[console error]', text);
});
page.on('pageerror', (err) => {
  logs.push(`[pageerror] ${err.message}`);
  console.log('[pageerror]', err.message);
});
page.on('crash', () => console.log('PAGE CRASHED'));

await page.goto(`${process.env.BASE_URL || 'http://localhost:5173/'}?debug=1`, {
  waitUntil: 'networkidle',
});
await page.waitForFunction(
  () => document.querySelector('#skinName')?.textContent?.includes('海龙'),
  null,
  { timeout: 30000 }
);
await page.waitForFunction(
  () => document.querySelectorAll('#paletteList .palette-row').length > 100,
  null,
  { timeout: 30000 }
);

// upload mod
await page.setInputFiles('#modInput', 'test-assets/testmod.jar');
await page.waitForFunction(
  () => document.querySelector('#modStatus')?.textContent?.includes('已加入 3 个方块'),
  null,
  { timeout: 60000 }
);
console.log('mod parsed');

// select only the 3 mod blocks
await page.click('#paletteNone');
await page.fill('#paletteSearch', '测试');
await page.click('#paletteAll');
await page.fill('#paletteSearch', '');
const selected = await page.locator('#paletteSelected').textContent();
console.log('selected:', selected);

await page.click('#generateBtn');
console.log('generate clicked', new Date().toISOString());
try {
  await page.waitForSelector('#downloadLitematic:not([disabled])', {
    timeout: 300000,
  });
} catch (error) {
  console.log('GENERATION FAILED');
  try {
    console.log(await page.locator('#progressLog').textContent({ timeout: 3000 }));
  } catch {}
  console.log(logs.slice(-100).join('\n'));
  await browser.close();
  process.exit(1);
}
console.log('generation done', new Date().toISOString());

const result = await page.evaluate(() => {
  const s = window.__dragonforge.state;
  return {
    stats: s.result?.summary,
    paletteUsed: document.querySelector('#paletteUsed')?.textContent,
    usedRows: document.querySelectorAll('#paletteList .palette-row.used').length,
  };
});
const materials = result.stats?.materials || {};
const ids = Object.keys(materials);
const total = ids.reduce((sum, id) => sum + materials[id], 0);
console.log('stats:', JSON.stringify({ size: result.stats?.size, blocks: result.stats?.blocks, types: result.stats?.types }));
console.log('materials:', JSON.stringify(materials));
console.log('palette used text:', result.paletteUsed);
console.log('used rows:', result.usedRows);
if (!ids.length || ids.some((id) => !id.startsWith('testmod:'))) {
  throw new Error(`non-mod blocks used: ${ids.join(',')}`);
}
if (total !== result.stats.blocks) {
  throw new Error(`material sum ${total} != blocks ${result.stats.blocks}`);
}

// wait for viewer render (mod pack + schematic)
try {
  await page.waitForSelector('#viewerBadge:not([hidden])', { timeout: 300000 });
  console.log('viewer badge visible');
} catch {
  console.log('viewer badge NOT visible');
}
console.log(
  'viewerLoading visible:',
  await page.locator('#viewerLoading').isVisible()
);
await page.waitForTimeout(6000);
await page.screenshot({ path: 'shot_mod.png', timeout: 120000 });
console.log('screenshot saved');

const packInfo = await page.evaluate(() => {
  const v = window.__dragonforge.state.viewer;
  return {
    hasRenderer: !!v?.renderer,
    modPackKey: v?.modPackKey,
  };
});
console.log('viewer pack:', JSON.stringify(packInfo));

console.log('--- relevant console ---');
console.log(
  logs
    .filter((line) => /schematic|pack|texture|error|mod|atlas/i.test(line))
    .slice(-40)
    .join('\n')
);

await browser.close();
