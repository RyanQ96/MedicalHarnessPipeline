// Optional offline smoke test. Uses an existing Puppeteer/Chromium installation.
// No reviewer files are read or written. Capture the download before it hits disk.
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const puppeteer = require("puppeteer-core");
const chromium = require("@sparticuz/chromium");

async function test() {
  const get = id => document.getElementById(id);
  const check = (ok, what) => { if (!ok) throw new Error(what); };
  const click = selector => document.querySelector(selector).click();
  const jump = number => click("#steps button:nth-child(" + number + ")");
  const imported = async data => {
    const files = new DataTransfer();
    files.items.add(new File([data], "test.jsonl"));
    get("file").files = files.files;
    await get("file").onchange({target: get("file")});
  };
  let captured;
  URL.createObjectURL = file => { captured = file.text(); return "blob:test"; };
  HTMLAnchorElement.prototype.click = function () {
    check(/^evidence-review-r[0-9a-f]{16}\.jsonl$/.test(this.download), "file name");
  };
  window.confirm = () => true;
  check(get("save").disabled, "empty export");
  const count = get("steps").childElementCount;
  check(count === 12, "missing items");
  for (let i = 1; i <= count; i++) {
    jump(i);
    for (const detail of get("materials").querySelectorAll("details")) detail.open = true;
    check(document.documentElement.scrollWidth <= innerWidth, "overflow on item " + i);
    check(!document.querySelector("input:checked"), "default label");
    check(get("reading").innerText.includes("PMID"), "missing sources");
  }
  jump(1);
  click("input[value=unsure]");
  get("comment").value = "Test Ω\n<script>";
  get("comment").dispatchEvent(new Event("input"));
  get("flag").click();
  jump(3);
  click("input[value=skip]");
  get("save").click();
  const partial = await captured;
  const rows = partial.trim().split("\n").map(JSON.parse);
  check(rows.length === 2 && rows[0].flagged && rows[1].label === "skip", "partial export");
  jump(2);
  click("input[value=none]");
  await imported(partial);
  check(get("steps").children[1].hasAttribute("aria-current"), "resume");
  jump(1);
  check(get("comment").value === "Test Ω\n<script>" && get("flag").checked, "comment and flag");
  for (const bad of [partial + partial, "{}", partial.replace("unsure", "bogus"),
                     partial.replace(rows[0].case_hash, "bad"), partial.replace(rows[0].packet_id, "bad"),
                     partial.replace(rows[0].reviewer_id, "r0000000000000000")]) {
    await imported(bad);
    check(get("status").textContent.includes("Could not import"), "accepted invalid file");
    get("save").click();
    check((await captured) === partial, "invalid import mutated state");
  }
  for (let i = 1; i <= count; i++) {
    jump(i);
    if (i !== 1 && i !== 3) click("#choices input");
  }
  click("input[value=both_poor]");
  get("next").click();
  const full = await captured;
  check(full.trim().split("\n").length === count, "complete export");
  await imported(full);
  get("save").click();
  check((await captured) === full, "round trip");
  return full;
}

(async () => {
  const browser = await puppeteer.launch({args: chromium.args, executablePath: await chromium.executablePath(),
                                         headless: true});
  try {
    const page = await browser.newPage();
    const html = pathToFileURL(path.resolve(process.argv[2] || "data/w15/review.html")).href;
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("request", request => { if (request.url() !== html) errors.push(request.url()); });
    for (const width of [1360, 900, 390, 320]) {
      await page.setViewport({width, height: 880});
      await page.goto(html);
      const lines = await page.evaluate(test);
      if (errors.length) throw new Error(errors.join("\n"));
      if (process.env.PRINT_FIXTURE && width === 320) process.stdout.write(lines);
      console.error(width + "px passed");
    }
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
