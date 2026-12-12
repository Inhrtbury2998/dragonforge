import { chromium } from 'playwright';

const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const errors = [];
page.on('pageerror', (err) => errors.push(err.message));
page.on('console', (msg) => {
  if (msg.type() === 'error') errors.push(msg.text());
});

await page.goto('http://localhost:5173/?viewer=0', { waitUntil: 'networkidle' });
await page.waitForFunction(
  () => document.querySelector('#skinName')?.textContent?.includes('海龙'),
  null,
  { timeout: 30000 }
);
console.log('PASS default skin loaded:', await page.locator('#skinName').textContent());

// skin presets: ice must be gone
const presetLabels = await page.$$eval('#skinPresets .chip', (nodes) =>
  nodes.map((n) => n.textContent.trim())
);
if (presetLabels.some((label) => label.includes('冰'))) {
  throw new Error(`ice preset still present: ${presetLabels.join(',')}`);
}
console.log('PASS presets:', presetLabels.join(' | '));

for (const label of ['森林龙', '洞穴龙', '海龙']) {
  await page.click(`#skinPresets .chip:has-text("${label}")`);
  await page.waitForFunction(
    (text) => document.querySelector('#skinName')?.textContent?.includes(text),
    label,
    { timeout: 15000 }
  );
  console.log('PASS skin preset', label);
}

// palette loaded
await page.waitForFunction(
  () => document.querySelectorAll('#paletteList .palette-row').length > 100,
  null,
  { timeout: 30000 }
);
const paletteRows = await page.locator('#paletteList .palette-row').count();
const selectedText = await page.locator('#paletteSelected').textContent();
console.log('PASS palette rows:', paletteRows, 'selected:', selectedText);

// search + select none/all
await page.fill('#paletteSearch', 'wool');
const woolRows = await page.locator('#paletteList .palette-row').count();
await page.click('#paletteNone');
const afterNone = await page.locator('#paletteSelected').textContent();
await page.click('#paletteAll');
const afterAll = await page.locator('#paletteSelected').textContent();
console.log('PASS palette search wool:', woolRows, 'none:', afterNone, 'all:', afterAll);
await page.fill('#paletteSearch', '');

// mod jar upload
await page.setInputFiles('#modInput', 'test-assets/testmod.jar');
await page.waitForFunction(
  () => document.querySelector('#modStatus')?.textContent?.includes('已加入'),
  null,
  { timeout: 60000 }
);
const modStatus = await page.locator('#modStatus').textContent();
const rowsAfterMod = await page.locator('#paletteList .palette-row').count();
console.log('PASS mod parsed:', modStatus.trim(), 'rows:', rowsAfterMod);

const modLabels = await page.$$eval('#paletteList .palette-row.mod .pname', (nodes) =>
  nodes.map((n) => n.textContent.trim())
);
console.log('PASS mod labels:', modLabels.join(' | '));
if (modLabels.length !== 3) throw new Error(`expected 3 mod blocks, got ${modLabels.length}`);

// clear mod
await page.click('#clearMod');
await page.waitForFunction(
  () => document.querySelectorAll('#paletteList .palette-row.mod').length === 0,
  null,
  { timeout: 15000 }
);
console.log('PASS clear mod');

// body types
const bodyExpect = {
  east: '东向',
  west: '西向',
  north: '北向',
  south: '南向',
  center: '完整',
};
for (const [body, hint] of Object.entries(bodyExpect)) {
  await page.click(`#bodySelect button[data-value="${body}"]`);
  const active = await page.locator('#bodySelect button.active').getAttribute('data-value');
  const bodyHint = await page.locator('#bodyHint').textContent();
  if (active !== body || !bodyHint.includes(hint)) {
    throw new Error(`body ${body} failed: active=${active} hint=${bodyHint}`);
  }
  console.log('PASS body', body);
}

// statue pose
await page.selectOption('#poseSelect', 'statue');
await page.waitForFunction(
  () => document.querySelectorAll('#statueSelect option').length > 0,
  null,
  { timeout: 30000 }
);
const statues = await page.$$eval('#statueSelect option', (nodes) =>
  nodes.map((n) => n.value)
);
console.log('PASS statue options:', statues.join(','), 'selected:', await page.inputValue('#statueSelect'));

// animation pose
await page.selectOption('#poseSelect', 'anim');
await page.waitForFunction(
  () => document.querySelectorAll('#animSelect option').length > 1,
  null,
  { timeout: 30000 }
);
const animCount = await page.locator('#animSelect option').count();
const max = await page.locator('#animTime').getAttribute('max');
await page.locator('#animTime').evaluate((input) => {
  input.value = String(Number(input.max) * 0.5);
  input.dispatchEvent(new Event('input', { bubbles: true }));
});
const timeOut = await page.locator('#animTimeOut').textContent();
console.log('PASS anim options:', animCount, 'max:', max, 'time:', timeOut);

// custom animation upload
await page.locator('.advanced summary').click();
await page.setInputFiles('#animInput', 'public/assets/anim/dragon_east.json');
await page.waitForFunction(
  () => document.querySelector('#animFileName')?.textContent?.includes('.json'),
  null,
  { timeout: 15000 }
);
const poseAfterUpload = await page.inputValue('#poseSelect');
const customOpts = await page.locator('#animSelect option').count();
console.log('PASS custom animation:', await page.locator('#animFileName').textContent(), 'pose:', poseAfterUpload, 'options:', customOpts);

// clear custom animation
await page.click('#clearAnim');
await page.waitForFunction(
  () => document.querySelector('#animFileName')?.textContent?.includes('内置'),
  null,
  { timeout: 15000 }
);
console.log('PASS clear custom animation');

// custom model upload
await page.setInputFiles('#modelInput', 'public/assets/model/dragon_model.geo.json');
await page.waitForFunction(
  () => document.querySelector('#modelName')?.textContent?.includes('.json'),
  null,
  { timeout: 15000 }
);
console.log('PASS custom model:', await page.locator('#modelName').textContent());
await page.click('#clearModel');
const modelName = await page.locator('#modelName').textContent();
if (!modelName.includes('内置')) throw new Error('clear model failed');
console.log('PASS clear custom model');

console.log('page errors:', errors.length ? errors.join(' | ') : 'none');
await page.screenshot({ path: 'shot_ui.png', fullPage: false });
await browser.close();
