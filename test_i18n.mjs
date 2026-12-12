import { chromium } from "playwright";

const base = process.env.BASE_URL || "http://localhost:4173/";
const browser = await chromium.launch({
  headless: true,
  args: [
    "--use-gl=angle",
    "--use-angle=swiftshader",
    "--enable-unsafe-swiftshader",
    "--ignore-gpu-blocklist",
    "--disable-gpu-sandbox",
    "--disable-dev-shm-usage",
  ],
});
const page = await browser.newPage({ locale: "en-US", viewport: { width: 1600, height: 1000 } });
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
page.on("console", (msg) => {
  if (msg.type() === "error") errors.push(msg.text());
});

const expect = (condition, message) => {
  if (!condition) throw new Error(message);
};

try {
  await page.goto(`${base}?lang=en&viewer=0`, { waitUntil: "networkidle" });
  await page.waitForFunction(
    () => document.querySelectorAll("#paletteList .palette-row").length > 100,
    null,
    { timeout: 30000 }
  );
  await page.waitForFunction(
    () => document.querySelector("#skinName")?.textContent === "Sea Dragon",
    null,
    { timeout: 30000 }
  );

  expect((await page.title()).includes("Dragon Statue Workshop"), "english title");
  expect(
    (await page.locator("h2[data-i18n='skin.title']").textContent()) === "Skin texture",
    "english skin title"
  );
  expect(
    (await page.locator("#bodyHint").textContent()).includes("both wings"),
    "english body hint"
  );
  expect(
    (await page.locator("#paletteSelected").textContent()).includes("selected"),
    "english selected count"
  );
  expect(
    (await page.locator(".palette-group").first().textContent()).includes("Full blocks"),
    "english group label"
  );
  expect(
    (await page.locator(".generate-label").textContent()) === "Generate statue",
    "english generate label"
  );

  await page.setInputFiles("#modInput", "test-assets/testmod.jar");
  await page.waitForFunction(
    () => document.querySelector("#modStatus")?.textContent?.includes("Added 3 blocks"),
    null,
    { timeout: 60000 }
  );
  expect(
    (await page.locator(".palette-row.mod .pname").first().textContent()) === "Test Block",
    "english mod label"
  );
  console.log("EN:", await page.locator("#modStatus").textContent());

  await page.click("#langToggle");
  await page.waitForFunction(
    () => document.querySelector("#skinName")?.textContent === "海龙",
    null,
    { timeout: 10000 }
  );
  expect((await page.title()).includes("龙雕像工坊"), "chinese title");
  expect(
    (await page.locator("#paletteSelected").textContent()).includes("已选"),
    "chinese selected count"
  );
  expect(
    (await page.locator(".palette-group").first().textContent()).includes("完整方块"),
    "chinese group label"
  );
  expect(
    (await page.locator("#modStatus").textContent()).includes("已加入 3 个方块"),
    "chinese mod status"
  );
  const zhMod = await page.locator(".palette-row.mod .pname").first().textContent();
  expect(zhMod === "测试方块", `chinese mod label, got ${zhMod}`);
  console.log("ZH:", await page.locator("#modStatus").textContent());
  expect(errors.length === 0, `page errors: ${errors.join(" | ")}`);
  console.log("PASS i18n");
} catch (error) {
  console.log("FAIL:", error.message);
  console.log(errors.join("\n"));
  process.exitCode = 1;
} finally {
  await browser.close();
}
