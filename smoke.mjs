import { chromium } from "playwright-core";
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import assert from "node:assert/strict";
const pwd = randomBytes(20).toString("hex");
const addr = "http://127.0.0.1:18765";
const server = spawn(
  process.platform === "win32" ? ".venv/Scripts/python.exe" : "python",
  ["-m", "uvicorn", "main:app", "--port", "18765"],
  {
    windowsHide: true,
    stdio: "inherit",
    env: {
      ...process.env,
      ADMIN_PASSWORD: pwd,
      DATA_MODE: "demo",
      HOSXP_DB_HOST: "example.invalid",
      HOSXP_DB_PASSWORD: randomBytes(20).toString("hex"),
      DB_PASSWORD: "",
      ALLOW_LIVE: "no",
      LOCAL_DB: "smoke-" + randomBytes(6).toString("hex") + ".db",
      SECURE_COOKIE: "no",
    },
  },
);
let browser;
try {
  for (let i = 0; i < 60; i++) {
    if (server.exitCode != null) throw Error("test service failed");
    if (
      await fetch(addr + "/health")
        .then((r) => r.ok)
        .catch(() => false)
    )
      break;
    await new Promise((r) => setTimeout(r, 250));
  }
  browser = await chromium.launch({ channel: "msedge", headless: true });
  const page = await browser.newPage({
    viewport: { width: 1440, height: 960 },
  });
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(addr + "/flow");
  await page.getByText(/ทั้งหมด 459 ครั้ง/).waitFor();
  await page.screenshot({ path: "dist/flow-check.png" });
  const bar = page.getByRole("slider", { name: "เลือกชั่วโมง" });
  const bounds = await bar.boundingBox();
  const trackEnd = bounds.x + bounds.width - 8,
    trackY = bounds.y + 14;
  await page.mouse.move(trackEnd, trackY);
  await page.mouse.down();
  await page.mouse.move(bounds.x + 8, trackY, { steps: 10 });
  await page.mouse.up();
  assert.equal(await bar.inputValue(), "0");
  await page.getByText("ไม่มีข้อมูลที่บันทึกไว้ในชั่วโมงนี้").waitFor();
  assert.match(await page.locator(".hourTip").innerText(), /25\d\d/);
  await page.mouse.click(trackEnd, trackY);
  await page.getByText(/รอบแรกที่สำเร็จ/).waitFor();
  await page.getByText(/ทั้งหมด 459 ครั้ง/).waitFor();
  await page.getByLabel("เลือกวันที่ผัง").selectOption({ index: 1 });
  await page.waitForFunction(
    () => document.querySelector(".timeTrack input")?.max === "23",
  );
  assert.equal(await page.locator(".timeTrack button").count(), 24);
  await page.getByText("ล่าสุด", { exact: true }).click();
  await page.getByText(/วันนี้ .+ 25[0-9]{2} · ทั้งหมด 459/).waitFor();
  await page.getByRole("button", { name: "ฉุกเฉิน", exact: true }).click();
  await page.getByText(/วันนี้ .+ 25[0-9]{2} · ฉุกเฉิน/).waitFor();
  const inactive = page.locator('g[aria-label="จุดคัดกรอง"]');
  assert.equal(await inactive.getAttribute("aria-disabled"), "true");
  assert.equal(
    await inactive.evaluate((el) => getComputedStyle(el).filter),
    "grayscale(1)",
  );
  assert.equal(
    await page
      .locator('g[aria-label="ฉุกเฉิน ER"]')
      .getAttribute("aria-disabled"),
    "false",
  );
  await page.getByRole("button", { name: "ทั้งหมด", exact: true }).click();
  assert.equal(await inactive.getAttribute("aria-disabled"), "false");
  await page.getByText("จัดผัง", { exact: true }).click();
  const reg = page.locator('g[aria-label="เวชระเบียน"]');
  const start = await reg.getAttribute("transform"),
    box = await reg.boundingBox();
  await page.mouse.move(box.x + 20, box.y + 20);
  await page.mouse.down();
  await page.mouse.move(box.x + 20, box.y + 80, { steps: 5 });
  await page.mouse.up();
  const moved = await reg.getAttribute("transform");
  assert.notEqual(start, moved);
  await page.getByText("บันทึกผัง").click();
  await page.reload();
  await page.getByText(/ทั้งหมด 459 ครั้ง/).waitFor();
  await reg.waitFor();
  assert.equal(await reg.getAttribute("transform"), moved);
  await page.setViewportSize({ width: 390, height: 844 });
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto(addr);
  await page.getByText("ข้อมูลจำลอง").waitFor();
  await page.getByText("เวลารวมเฉลี่ยตั้งแต่ลงทะเบียน").waitFor();
  const yesterday = new Date(Date.now() - 17 * 3600000)
    .toISOString()
    .slice(0, 10);
  const loaded = page.waitForResponse(
    (r) =>
      r.url().includes("dashboard?start=" + yesterday + "&end=" + yesterday) &&
      r.ok(),
  );
  await page.getByRole("button", { name: "เมื่อวาน", exact: true }).click();
  await loaded;
  await page.getByRole("button", { name: "วันนี้", exact: true }).click();
  const targets = await page
    .locator(".metrics small:last-child")
    .allTextContents();
  assert.deepEqual(
    targets.slice(1).map((x) => x.split("≤ ").pop()),
    ["15", "45", "20"],
  );
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: "preview.png" });
  await page.getByText("7 วัน", { exact: true }).click();
  await page.locator("canvas").first().waitFor();
  await page.getByLabel("กลุ่ม", { exact: true }).selectOption("A1");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForFunction(
    () => document.querySelector("canvas").getBoundingClientRect().width < 390,
  );
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  // Test public Heat Map page on desktop and mobile + assert topNav stays pixel-locked across pages
  await page.setViewportSize({ width: 1440, height: 960 });
  const navXDashboard = (await page.locator(".topNav").boundingBox()).x;
  await page.getByRole("link", { name: "Heat Map", exact: true }).click();
  await page.getByText("Heat Map จำนวนผู้รับบริการรายชั่วโมงแยกตามแผนก").waitFor();
  await page.locator(".heatmapCanvas canvas").first().waitFor();
  const navXHeatmap = (await page.locator(".topNav").boundingBox()).x;
  assert(
    Math.abs(navXHeatmap - navXDashboard) < 1,
    `topNav shifted between / (${navXDashboard}) and /heatmap (${navXHeatmap})`,
  );
  const kskLoaded = page.waitForResponse(
    (r) => r.url().includes("/api/heatmap?by=kskdepartment") && r.ok(),
  );
  await page.getByRole("button", { name: "kskdepartment (ห้องตรวจ/จุดบริการ)", exact: true }).click();
  await kskLoaded;
  await page.getByRole("button", { name: "เฉลี่ย/วัน", exact: true }).click();
  await page.getByRole("button", { name: "วันนี้", exact: true }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.getByText("ผู้ดูแลระบบ", { exact: true }).click();
  assert.equal(await page.locator("[type=password]").inputValue(), "");
  await page.locator("[type=password]").fill(pwd);
  await page.getByText("เข้าสู่ระบบ", { exact: true }).click();
  await page.getByText("ส่งข้อมูลอุปกรณ์ผู้สูงอายุและผู้พิการเข้า สสจ.").waitFor();
  assert.equal(new URL(page.url()).pathname, "/admin/instrument");
  await page.setViewportSize({ width: 1440, height: 960 });
  const navXAdmin = (await page.locator(".topNav").boundingBox()).x;
  assert(
    Math.abs(navXAdmin - navXDashboard) < 1,
    `topNav shifted between / (${navXDashboard}) and /admin (${navXAdmin})`,
  );
  // Verify brand & topNav stay on the exact same top row at medium/split-pane width (820px)
  await page.setViewportSize({ width: 820, height: 900 });
  const brandBox820 = await page.locator(".brand").boundingBox();
  const navBox820 = await page.locator(".topNav").boundingBox();
  assert(
    Math.abs(brandBox820.y - navBox820.y) < 20 &&
      navBox820.x >= brandBox820.x + brandBox820.width,
    `topNav wrapped below brand at 820px: brand=${JSON.stringify(brandBox820)} nav=${JSON.stringify(navBox820)}`,
  );
  await page.setViewportSize({ width: 1440, height: 960 });
  const side = page.locator(".adminSide");
  const sideX = (await side.boundingBox()).x;
  const checkSideStable = async () => {
    const x = (await side.boundingBox()).x;
    assert(Math.abs(x - sideX) < 1, `sidebar shifted from ${sideX} to ${x}`);
  };
  await page.getByRole("link", { name: "7 วันอันตราย", exact: true }).click();
  await page.getByPlaceholder("กรอก Token").waitFor();
  await checkSideStable();
  await page.getByRole("link", { name: "ส่ง HIS-Connect", exact: true }).click();
  await page.getByText("ส่ง HIS-Connect · เวลารอคอยราย Visit (แบบ A)").waitFor();
  await page.getByLabel("API Key", { exact: true }).fill("fake-hc-key");
  await page.getByLabel("Secret Key", { exact: true }).fill("fake-hc-sec");
  await page.getByLabel("เวลาส่ง HIS-Connect", { exact: true }).fill("04:00");
  await page.getByRole("button", { name: "บันทึกการตั้งค่า", exact: true }).click();
  await page.getByText("บันทึกการตั้งค่า HIS-Connect แล้ว").waitFor();
  assert.equal(await page.getByLabel("API Key", { exact: true }).getAttribute("placeholder"), "****");
  assert.equal(await page.getByLabel("Secret Key", { exact: true }).getAttribute("placeholder"), "****");
  await page.getByRole("button", { name: "SQL", exact: true }).click();
  assert((await page.getByLabel("SQL HIS-Connect", { exact: true }).inputValue()).includes(":visit_date"));
  await page.getByRole("button", { name: "2. Timestamps", exact: true }).click();
  assert((await page.getByLabel("SQL HIS-Connect", { exact: true }).inputValue()).includes("opdscreen_bp"));
  await page.getByRole("button", { name: "3. Diagnosis", exact: true }).click();
  assert((await page.getByLabel("SQL HIS-Connect", { exact: true }).inputValue()).includes("ovstdiag"));
  await page.getByRole("button", { name: "บันทึก SQL ทั้ง 3 ชุด", exact: true }).click();
  await page.getByText(/บันทึก SQL HIS-Connect ทั้ง 3 ชุดแล้ว/).waitFor();
  assert(await page.getByRole("button", { name: "ส่งเข้า HIS-Connect", exact: true }).isDisabled());
  await page.getByText("ประวัติการส่ง 10 ครั้งล่าสุด").waitFor();
  await checkSideStable();
  const settingsBtn = page.getByRole("button", { name: /ตั้งค่าระบบ/ });
  assert.equal(await settingsBtn.getAttribute("aria-expanded"), "false");
  await settingsBtn.click();
  assert.equal(await settingsBtn.getAttribute("aria-expanded"), "true");
  await page.getByRole("link", { name: "แก้ไข SQL", exact: true }).click();
  await page.getByText("ประมวลผลย้อนหลังและสถานะซิงค์ (Dashboard)").waitFor();
  await checkSideStable();
  await page.getByRole("link", { name: "ฐานข้อมูล HOSxP", exact: true }).click();
  await page.getByText("ทดสอบการเชื่อมต่อ", { exact: true }).waitFor();
  await checkSideStable();
  await page.getByRole("link", { name: "ข้อมูลทั่วไปและแผนก", exact: true }).click();
  await page.getByLabel("เวลารวมตั้งแต่ลงทะเบียน").waitFor();
  await checkSideStable();
  await page.goto(addr + "/flow");
  await page.getByRole("link", { name: "จับคู่แผนก", exact: true }).click();
  await page.getByPlaceholder("ชื่อกล่องใหม่").fill("ห้องทดสอบ");
  await page.getByText("เพิ่มกล่อง", { exact: true }).click();
  await page.getByText("ลากเส้น", { exact: true }).click();
  const sourceNode = page.locator('g[aria-label="ห้องทดสอบ"]');
  const destNode = page.locator('g[aria-label="ห้องยา"]');
  await sourceNode.scrollIntoViewIfNeeded();
  const src = await sourceNode.boundingBox(),
    dest = await destNode.boundingBox();
  await page.mouse.move(src.x + 25, src.y + 25);
  await page.mouse.down();
  await page.mouse.move(dest.x + 25, dest.y + 25, { steps: 12 });
  await page.mouse.up();
  await page.getByPlaceholder("ชื่อเส้น").fill("รับบัตร");
  await page
    .getByLabel("จับคู่ 008", { exact: true })
    .selectOption({ label: "ห้องทดสอบ" });
  await page.getByLabel(/ใช้ ovst.cur_dep/).check();
  await page.getByText("บันทึกผังทุกเครื่อง", { exact: true }).last().click();
  await page.waitForURL(addr + "/flow");
  const other = await browser.newPage();
  other.setDefaultTimeout(6000);
  await other.goto(addr + "/flow");
  await other.getByText("รับบัตร", { exact: true }).waitFor();
  await other
    .getByText(/ตาม cur_dep/)
    .first()
    .waitFor();
  assert(await other.locator('g[aria-label="ห้องทดสอบ"]').isVisible());
  await other.close();
  // Retired routes redirect to /admin/instrument; deep settings route auto-expands settings group
  await page.goto(addr + "/admin/submissions");
  await page.getByText("ส่งข้อมูลอุปกรณ์ผู้สูงอายุและผู้พิการเข้า สสจ.").waitFor();
  assert.equal(new URL(page.url()).pathname, "/admin/instrument");
  await page.goto(addr + "/admin/database");
  await page.getByText("ทดสอบการเชื่อมต่อ", { exact: true }).waitFor();
  assert.equal(
    await page.getByRole("button", { name: /ตั้งค่าระบบ/ }).getAttribute("aria-expanded"),
    "true",
  );
  // Mobile drawer checks
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(addr + "/admin");
  await page.getByText("ส่งข้อมูลอุปกรณ์ผู้สูงอายุและผู้พิการเข้า สสจ.").waitFor();
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  const openDrawer = async () => {
    await page.locator(".adminDrawerToggle").click();
  };
  await openDrawer();
  await page.getByRole("link", { name: "7 วันอันตราย", exact: true }).click();
  await page.getByPlaceholder("กรอก Token").fill("fake-ui-only");
  await page.getByText("บันทึกการตั้งค่า", { exact: true }).click();
  await page.getByPlaceholder("****", { exact: true }).waitFor();
  await page.getByRole("button", { name: "SQL", exact: true }).click();
  await page.getByLabel("SQL อุบัติเหตุ").waitFor();
  await openDrawer();
  await page.getByRole("link", { name: "ส่งอุปกรณ์ สสจ.", exact: true }).click();
  await page.getByRole("button", { name: "SQL", exact: true }).click();
  assert((await page.getByLabel("SQL อุปกรณ์").inputValue()).includes("nhso_adp_code"));
  await page.getByRole("button", { name: "ปิด SQL", exact: true }).click();
  await page.getByLabel("ปีงบอุปกรณ์").selectOption("2569");
  await page.getByText(/ตั้งเวลาส่งอุปกรณ์ · ปีงบ 2569/).waitFor();
  await page.getByLabel("ความถี่ส่งอุปกรณ์").selectOption("monthly");
  await page.getByLabel("วันที่ส่งอุปกรณ์").selectOption("31");
  await page.getByText("บันทึกเวลาส่งอุปกรณ์", { exact: true }).click();
  await page.getByText(/บันทึกตารางส่งอุปกรณ์ปีงบ 2569/).waitFor();
  await page.getByText("ดู SQL สำหรับปีงบ 2569").click();
  await page
    .locator(".instrument pre")
    .filter({ hasText: "n.nhso_adp_code" })
    .waitFor();
  assert(await page.getByText("ส่งอุปกรณ์เข้า สสจ.", { exact: true }).isDisabled());
  await openDrawer();
  const mobileSettingsBtn = page.getByRole("button", { name: /ตั้งค่าระบบ/ });
  if ((await mobileSettingsBtn.getAttribute("aria-expanded")) !== "true") {
    await mobileSettingsBtn.click();
  }
  await page.getByRole("link", { name: "แก้ไข SQL", exact: true }).click();
  await page.getByText("SQL สำหรับ HOSxP XE4").waitFor();
  const sql = page.getByLabel("SQL", { exact: true });
  assert((await sql.inputValue()).includes("opdscreen_bp"));
  await sql.fill("changed");
  await page.getByText("ยกเลิกการแก้ไข").click();
  assert((await sql.inputValue()).includes("opdscreen_bp"));
  await openDrawer();
  await page.getByRole("link", { name: "ฐานข้อมูล HOSxP", exact: true }).click();
  await page.getByText("ทดสอบการเชื่อมต่อ", { exact: true }).waitFor();
  for (const k of ["host", "password"]) {
    const input = page.locator('input[name="' + k + '"]');
    assert.equal(await input.getAttribute("placeholder"), "****");
    assert.equal(await input.inputValue(), "");
  }
  await openDrawer();
  await page.getByRole("link", { name: "ข้อมูลทั่วไปและแผนก", exact: true }).click();
  await page.getByLabel("เวลารวมตั้งแต่ลงทะเบียน").fill("150");
  await page.getByText("บันทึกการตั้งค่า").click();
  await page.getByText("บันทึกแล้ว").waitFor();
  await page.getByRole("button", { name: "ปิดการแจ้งเตือน" }).click();
  assert.equal(await page.locator(".adminToast").count(), 0);
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  const next = randomBytes(20).toString("hex");
  for (const [field, value] of Object.entries({
    current: pwd,
    new: next,
    confirm: next,
  }))
    await page.locator('input[name="' + field + '"]').fill(value);
  await page.getByRole("button", { name: "เปลี่ยนรหัสผ่าน" }).click();
  await page.getByText(/เปลี่ยนรหัสผ่านแล้ว/).waitFor();
  await page.locator("[type=password]").fill(next);
  await page.getByText("เข้าสู่ระบบ", { exact: true }).click();
  await page.getByText("ส่งข้อมูลอุปกรณ์ผู้สูงอายุและผู้พิการเข้า สสจ.").waitFor();
  await page.goto(addr);
  await page.getByText("เป้าหมายรวม ≤ 150 นาที").waitFor();
  assert.deepEqual(errors, []);
  console.log("Browser checks passed");
} finally {
  await browser?.close();
  server.kill();
}
