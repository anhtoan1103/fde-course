// Run with node --test test_carbon_returns.cjs when Playwright and Chromium are installed.
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const test = require("node:test");
const { chromium } = require("playwright");

test("recruiter tracks branch and risk returns from a separate page", async (t) => {
  const server = spawn("python", ["-u", "-c", [
    "from server import Demo, create_server",
    "http = create_server(0, Demo())",
    "print(http.server_port)",
    "http.serve_forever()",
  ].join("\n")], { cwd: __dirname });
  t.after(() => server.kill());
  const [port] = await once(server.stdout, "data");
  const base = "http://127.0.0.1:" + port.toString().trim();
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const recruiter = await browser.newPage();
  const reviewer = await browser.newPage();
  await recruiter.goto(base + "/?view=returns&actor=carbon-recruiter");
  await recruiter.getByText("No requests need your attention.").waitFor();
  await reviewer.goto(base + "/?view=carbon&actor=carbon-recruiter");
  await reviewer.getByRole("button", { name: "Submit requisition", exact: true }).click();

  for (const [actor, reason] of [["branch", "Confirm the backfill budget."], ["risk", "Attach the clearance record."]]) {
    await reviewer.goto(base + "/?view=carbon&actor=carbon-" + actor);
    await reviewer.locator("#carbon-reject").click();
    await reviewer.getByLabel("Reason for rejection").fill(reason);
    await reviewer.locator('#carbon-reject-form button[type="submit"]').click();
    await recruiter.locator("#return-request").getByText(reason).waitFor();
    for (const width of [390, 1366]) {
      await recruiter.setViewportSize({ width, height: 768 });
      assert.ok(await recruiter.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
      assert.ok(await recruiter.locator("#return-resubmit").isVisible());
    }
    assert.equal(await reviewer.locator("#returns-nav").isVisible(), false);
    await recruiter.locator("#return-resubmit").click();
    await recruiter.getByText("No requests need your attention.").waitFor();
    await recruiter.locator("#returns-list").getByText(reason, { exact: false }).waitFor();
    if (actor === "branch") {
      await reviewer.getByRole("button", { name: "Approve requisition", exact: true }).click();
      await reviewer.goto(base + "/?view=carbon&actor=carbon-recruiter");
      await reviewer.getByRole("button", { name: "Record issued offer", exact: true }).click();
    }
  }
  await recruiter.reload();
  await recruiter.locator("#returns-list li").nth(1).waitFor();
  assert.match(await recruiter.locator("#returns-list li").first().innerText(), /clearance record/);
});
