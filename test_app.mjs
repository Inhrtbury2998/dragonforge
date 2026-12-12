import { chromium } from 'playwright';

const browser = await chromium.launch({
  headless: true,
  args: [
    '--use-gl=angle',
    '--use-angle=swiftshader',
    '--enable-unsafe-swiftshader',
    '--ignore-gpu-blocklist',
    '--disable-gpu-sandbox',
  ],
});
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const logs = [];
page.on('console', (msg) => logs.push(`[${msg.type()}] ${msg.text()}`));
page.on('pageerror', (err) => logs.push(`[pageerror] ${err.message}`));
await page.goto('http://localhost:5173/', { waitUntil: 'networkidle' });
await page.waitForTimeout(12000);
console.log('viewerLoading visible:', await page.locator('#viewerLoading').isVisible());
console.log('viewerBadge visible:', await page.locator('#viewerBadge').isVisible());
console.log('pack notice:', await page.locator('text=No resource pack loaded').count());
console.log('--- console ---');
console.log(logs.slice(-30).join('\n'));
await page.screenshot({ path: 'shot_initial.png', fullPage: false });
await browser.close();
