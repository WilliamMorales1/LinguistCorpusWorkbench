// ui_smoke drives headless Chromium over CDP through Start, Files, Find, Run, Analysis, Models tabs; usage: node tests/ui_smoke.mjs [base] [outdir]
import { spawn } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const BASE = process.argv[2] || "http://localhost:8001";
const OUT = process.argv[3] || tmpdir();
const PORT = 9333;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const chrome = spawn(
  process.env.CHROMIUM || "chromium",
  [
    "--headless=new",
    "--disable-gpu",
    `--remote-debugging-port=${PORT}`,
    `--user-data-dir=${mkdtempSync(join(tmpdir(), "cw-"))}`,
    "--window-size=1280,1000",
    "about:blank",
  ],
  { stdio: "ignore" },
);
const failures = [],
  errors = [];
let ws,
  seq = 0;
const pending = new Map();

function send(method, params = {}) {
  const id = ++seq;
  ws.send(JSON.stringify({ id, method, params }));
  return new Promise((ok, bad) => pending.set(id, { ok, bad }));
}
async function js(expr) {
  const r = await send("Runtime.evaluate", {
    expression: expr,
    awaitPromise: true,
    returnByValue: true,
  });
  if (r.exceptionDetails)
    throw new Error(
      `${expr}: ${r.exceptionDetails.exception?.description || r.exceptionDetails.text}`,
    );
  return r.result.value;
}
async function until(expr, ms, what) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (await js(expr)) return true;
    await sleep(250);
  }
  failures.push(`timeout: ${what}`);
  return false;
}
function check(cond, what) {
  if (!cond) failures.push(what);
}
async function shot(name) {
  const { data } = await send("Page.captureScreenshot", {
    captureBeyondViewport: true,
  });
  writeFileSync(join(OUT, `ui_${name}.png`), Buffer.from(data, "base64"));
}
// drop fires a synthetic file drop on sel; DataTransfer built in page because CDP drag input needs real coordinates.
const drop = (sel, files) =>
  js(`(() => { const dt = new DataTransfer(); for (const [n, t] of ${JSON.stringify(files)}) dt.items.add(new File([t], n));
    document.querySelector(${JSON.stringify(sel)}).dispatchEvent(new DragEvent("drop", { dataTransfer: dt, bubbles: true, cancelable: true })); return true; })()`);
const visible = (sel) =>
  `(() => { const e = document.querySelector(${JSON.stringify(sel)}); return !!e && e.offsetParent !== null; })()`;
try {
  let target;
  for (let i = 0; i < 40 && !target; i++) {
    try {
      target = await (
        await fetch(`http://127.0.0.1:${PORT}/json/new?about:blank`, {
          method: "PUT",
        })
      ).json();
    } catch {
      await sleep(250);
    }
  }
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((r) => ws.addEventListener("open", r));
  ws.addEventListener("message", (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) {
      const p = pending.get(m.id);
      pending.delete(m.id);
      m.error ? p.bad(new Error(m.error.message)) : p.ok(m.result);
    }
    if (m.method === "Runtime.exceptionThrown")
      errors.push(
        m.params.exceptionDetails.exception?.description ||
          m.params.exceptionDetails.text,
      );
    if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error")
      errors.push(m.params.args.map((a) => a.value ?? a.description).join(" "));
  });
  await send("Runtime.enable");
  await send("Page.enable");
  await send("Page.navigate", { url: `${BASE}/` });
  const txt = (id) => `document.getElementById("${id}").textContent`;
  await until(
    `document.readyState === "complete" && !!document.getElementById("server-badge")`,
    30000,
    "page load",
  );
  await until(
    `/Server OK/.test(${txt("server-badge")})`,
    15000,
    "health badge",
  );
  await until(
    `document.querySelectorAll("#c-upos input").length > 10 && document.getElementById("c-model").options.length > 0`,
    10000,
    "settings form built",
  );
  await shot("start");
  check(
    (await js(visible("#demo-btn"))) && !(await js(visible("#drop"))),
    "start tab first, other steps hidden",
  );
  check(!(await js(visible("#a-run"))), "analysis hidden on start tab");
  await js(`location.hash = "#analysis"`);
  await until(visible("#an-empty"), 5000, "analysis asks for model run first");
  await js(`location.hash = "#files"`);
  await until(visible("#drop"), 5000, "files tab shows drop zone");

  // own files + word list
  check(
    await js(
      `!!document.getElementById("c-language").closest('[data-view="files"]')`,
    ),
    "language selector is in Files",
  );
  await drop("#drop", [
    ["a.txt", "Es muy bueno. Es realmente malo. Es grande."],
    ["b.txt", "Muy bonito y feo."],
    ["meta.csv", "id,sex\na,f\nb,m\n"],
  ]);
  await until(
    `/3 files saved\\. 2 documents/.test(${txt("files-status")})`,
    15000,
    "drop uploads 3 files",
  );
  check(
    await js(`document.getElementById("c-language").value === "es"`),
    "language detector selects Spanish",
  );
  check(
    await js(
      `[...document.getElementById("c-meta").options].some(o => o.value === "meta.csv")`,
    ),
    "metadata sheet offered",
  );
  await js(`(() => { const s = document.getElementById("c-language"); if (![...s.options].some(o => o.value === "es")) s.append(new Option("es", "es")); s.value = "es";
        document.querySelector('input[name="c-source"][value="words"]').click();
        document.getElementById("c-words").value = "muy, realmente";
        document.querySelectorAll("#c-upos input").forEach(i => i.checked = i.value === "ADJ");
        const m = document.getElementById("c-meta"); m.value = "meta.csv"; m.dispatchEvent(new Event("change", { bubbles: true })); return true; })()`);
  await until(
    `[...document.getElementById("c-key").options].some(o => o.value === "id")`,
    5000,
    "key column picker reads sheet",
  );
  await js(`location.hash = "#find"`);
  check(
    await js(
      `!document.getElementById("c-exclude").closest("details").open && !document.getElementById("a-opts").open`,
    ),
    "advanced options collapsed",
  );
  check(
    (await js(visible("#src-words"))) && !(await js(visible("#src-model"))),
    "word list source shows word box",
  );
  check(
    await js("getConfig().parser.pos && getConfig().parser.depparse"),
    "both parser stages default on",
  );
  await js('document.getElementById("c-parser-pos").click()');
  check(
    await js(
      '!getConfig().parser.pos && !getConfig().parser.depparse && document.getElementById("c-parser-depparse").disabled',
    ),
    "turning off tagging also turns off dependency parsing",
  );
  await js('document.getElementById("c-parser-pos").click()');
  check(
    await js(
      'getConfig().parser.pos && !getConfig().parser.depparse && !document.getElementById("c-parser-depparse").disabled',
    ),
    "tagging can run without dependency parsing",
  );
  await js(`location.hash = "#run"`);
  await until(
    `/2 documents/.test(${txt("run-summary")}) && /muy, realmente/.test(${txt("run-summary")})`,
    5000,
    "run summary lists files + words",
  );
  await js(`document.getElementById("run-btn").click()`);
  await until(
    `/Done in|err/.test(document.getElementById("run-status").innerHTML)`,
    90000,
    "word list run",
  );
  const runText = await js(`document.getElementById("run-out").innerText`);
  check(
    /\b5\s*tokens/.test(runText) && /4 \(80\.0%\)/.test(runText),
    "word list counts: " +
      (await js(`document.getElementById("run-status").innerText`)) +
      " " +
      runText.slice(0, 200),
  );
  const csv = await js(
    `fetch(document.querySelector('#run-out a[href$="/tokens.csv"]').href).then(r => r.text())`,
  );
  check(
    /^doc,sentence_id,token,/.test(csv) &&
      csv.includes("realmente") &&
      csv.includes(",f"),
    "tokens CSV: " + csv.slice(0, 120),
  );
  check(
    csv.split("\n")[0].split(",").includes("upos") &&
      !csv.split("\n")[0].split(",").includes("deprel"),
    "run uses the selected parser stages",
  );

  // settings round trip as downloaded json
  const saved =
    await js(`(() => { let got; const orig = URL.createObjectURL; URL.createObjectURL = b => { got = b; return "blob:x"; };
        const click = HTMLAnchorElement.prototype.click; HTMLAnchorElement.prototype.click = function () {};
        document.getElementById("cfg-save").click(); URL.createObjectURL = orig; HTMLAnchorElement.prototype.click = click; return got.text(); })()`);
  const cfg = JSON.parse(saved);
  check(
    cfg.parser.pos && !cfg.parser.depparse,
    "settings export includes parser stages",
  );
  await js('document.getElementById("c-parser-depparse").click()');
  check(
    cfg.variants.source === "words" &&
      cfg.variants.words.join() === "muy,realmente" &&
      cfg.metadata.key === "id",
    "settings json: " + saved.slice(0, 200),
  );

  // variable kind presets + language names
  check(
    await js(
      `[...document.getElementById("c-language").options].some(o => /Spanish \\(es\\)/.test(o.text))`,
    ),
    "language select shows names",
  );
  await js(
    `document.querySelector('#c-kinds [data-kind="alternation"]').click(); true`,
  );
  check(
    await js(
      `document.querySelector('input[name="c-mode"]:checked').value === "variants" && document.getElementById("win-box").classList.contains("hidden") && /every place a variant/.test((drawRunSummary(), document.getElementById("run-summary").textContent))`,
    ),
    "alternation preset: slots = variant matches",
  );
  await js(
    `document.querySelector('#c-kinds [data-kind="presence"]').click(); true`,
  );
  check(
    await js(
      `document.getElementById("c-side").value === "both" && document.getElementById("c-scope").value === "linked" && !document.getElementById("win-box").classList.contains("hidden")`,
    ),
    "presence preset: linked words either side",
  );
  await js(
    `document.querySelector('#c-relpick [data-rel="acl:relcl"]').click(); true`,
  );
  check(
    (await js(`document.getElementById("c-deprel").value`)) === "acl:relcl",
    "relation chip fills relation box",
  );
  await js(
    `document.querySelector('#c-relpick [data-rel="acl:relcl"]').click(); true`,
  );

  // error shown: no slot rule
  await js(
    `document.querySelectorAll("#c-upos input").forEach(i => i.checked = false); document.getElementById("run-btn").click()`,
  );
  await until(
    `!!document.querySelector("#run-status .err")`,
    30000,
    "config error shown",
  );
  check(
    /at least one token rule/.test(await js(txt("run-status"))),
    "slot rule error text",
  );

  // analysis on own run
  await js(`location.hash = "#analysis"`);
  await until(`/5 tokens/.test(${txt("an-info")})`, 10000, "analysis header");
  const outputs =
    await js(`[...document.querySelectorAll("#a-kinds optgroup")].map(group =>
        [group.label, [...group.children].map(option => option.text)])`);
  check(
    JSON.stringify(outputs) ===
      JSON.stringify([
        [
          "Charts with tables",
          [
            "Vertical bar chart",
            "Horizontal bar chart",
            "Stacked bar chart",
            "Line chart",
            "Dot plot",
            "Scatterplot (correspondence map)",
          ],
        ],
        [
          "Tables only",
          ["Count table", "Chi-square results table", "Odds ratio table"],
        ],
      ]),
    "analysis options grouped by output",
  );
  const kind = (k) =>
    js(`(() => {
        const select = document.getElementById("a-kinds");
        select.value = ${JSON.stringify(k)};
        select.dispatchEvent(new Event("change"));
    })()`);
  const runAn = async (n, what) => {
    await js(`document.getElementById("a-run").click()`);
    await until(
      `document.querySelectorAll("#a-results > .panel").length >= ${n} || !!document.querySelector("#a-status .err")`,
      30000,
      what,
    );
    check(
      !(await js(`!!document.querySelector("#a-status .err")`)),
      `${what}: ` + (await js(txt("a-status"))),
    );
  };
  await kind("rates");
  check(
    await js(`document.getElementById("a-params").innerText.includes("Y-axis · Percent with")
        && document.getElementById("p-by0").required && document.getElementById("p-by1").value === ""`),
    "rates exposes both axes and optional legend",
  );
  await js(`document.getElementById("p-by0").value = "sex"; true`);
  await runAn(1, "rates by sex");
  const cardSettings = (index = 0) =>
    js(
      `(() => {
            const details = document.querySelectorAll("#a-results > .panel > details")[${index}];
            if (details.open) throw new Error("Result settings should start collapsed");
            details.querySelector("summary").click();
            const settings = details.innerText;
            details.querySelector("summary").click();
            return settings;
        })()`,
    );
  await js(`document.getElementById("p-by0").value = "doc"; true`);
  check(
    await js(
      `document.querySelector("#a-results > .panel h3").textContent === "Vertical bar chart"`,
    ),
    "result card uses the selected output name",
  );
  const rateSettings = await cardSettings();
  check(
    /X-axis\s+sex/.test(rateSettings) &&
      !/Legend|Any variant|Denominator|Zero variant|Filters|New columns/.test(
        rateSettings,
      ),
    "rates settings preserve the submitted axis and omit defaults",
  );
  const rates = await js(
    `document.querySelector("#a-results > .panel").innerText`,
  );
  check(
    /f\s+3\s+2\s+66\.7/.test(rates) &&
      !!(await js(`!!document.querySelector("#a-results > .panel img")`)),
    "rates table + chart: " + rates.slice(0, 200),
  );

  // token review: drop one slot, change one variant, save -> analysis uses corrected table
  await js(`location.hash = "#run"`);
  await until(
    visible("#review-panel summary"),
    10000,
    "corrections toggle shown",
  );
  check(
    !(await js(`document.getElementById("review-panel").open`)),
    "corrections closed by default",
  );
  check(
    !(await js(`!!document.querySelector("#run-out table")`)),
    "no raw tokens table",
  );
  await js(`document.querySelector("#review-panel summary").click()`);
  check(await js(visible("#rv-table")), "corrections shown after click");
  await until(
    `document.querySelectorAll("#rv-grid tbody tr").length === 5`,
    10000,
    "review table 5 rows",
  );
  await js(`(() => { const rows = document.querySelectorAll("#rv-grid tbody tr");
        const k = rows[0].querySelector(".rv-keep"); k.checked = false; k.dispatchEvent(new Event("change", { bubbles: true }));
        const v = rows[1].querySelector(".rv-var"); v.value = "tan"; v.dispatchEvent(new Event("change", { bubbles: true })); return true; })()`);
  check(
    /\(2\)/.test(await js(txt("rv-save"))),
    "save button counts 2 corrections",
  );
  await js(`document.getElementById("rv-save").click()`);
  await until(
    `/Saved: 1 dropped, 1 changed; 4 tokens/.test(${txt("rv-status")})`,
    10000,
    "review saved",
  );
  await js(
    `document.getElementById("rv-show").value = "edited"; document.getElementById("rv-show").dispatchEvent(new Event("change")); true`,
  );
  await until(
    `document.querySelectorAll("#rv-grid tbody tr").length === 2`,
    10000,
    "edited filter shows 2 rows",
  );
  await shot("review");
  await js(`location.hash = "#analysis"`);
  await until(
    `/^4 tokens/.test(${txt("an-info")}) && /Corrected by hand: 1 tokens dropped, 1 variants changed/.test(${txt("an-info")})`,
    10000,
    "analysis uses corrected table",
  );
  await js(`document.getElementById("rv-show").value = "all"; true`);

  // demo: settings + model run, Stop first
  await js(`location.hash = "#start"`);
  await js(`document.getElementById("demo-btn").click()`);
  await until(
    `/Demo files and settings loaded/.test(${txt("run-status")}) && location.hash === "#run"`,
    60000,
    "demo loads, opens run tab",
  );
  check(
    await js(`document.getElementById("c-language").value === "en"`),
    "demo uses English parser",
  );
  check(
    (await js(`document.getElementById("c-meta").value`)) === "genres.csv",
    "demo metadata sheet",
  );
  check(
    await js(`!document.getElementById("c-gold")`),
    "scoring controls removed",
  );
  await js(`document.getElementById("preview-btn").click()`);
  await until(
    `/Preview done|err/.test(document.getElementById("run-status").innerHTML)`,
    120000,
    "demo preview",
  );
  const pv = await js(`document.getElementById("run-out").innerText`);
  const kwic = await js(
    `document.querySelectorAll("#preview-kwic tbody tr").length`,
  );
  check(
    kwic > 0 &&
      kwic <= 40 &&
      /Preview: \d+ tokens in the first \d+ sentences of (?:[1-9]|1[0-9]|2[0-4]) of 24 documents/.test(
        pv,
      ) &&
      (await js(`!!document.querySelector("#preview-kwic td.ks")`)),
    "preview KWIC lines: " + pv.slice(0, 200),
  );
  await shot("preview_demo");
  await js(`document.getElementById("run-btn").click()`);
  await until(visible("#run-stop"), 5000, "stop shown");
  await sleep(3000);
  await js(`document.getElementById("run-stop").click()`);
  await until(`/Stopped/.test(${txt("run-status")})`, 15000, "run stopped");
  await js(`document.getElementById("run-btn").click()`);
  await until(
    `/Document \\d+ of 24/.test(${txt("run-status")})`,
    120000,
    "progress shown",
  );
  await until(
    `/Done in|err/.test(document.getElementById("run-status").innerHTML)`,
    480000,
    "demo run",
  );
  const demo = await js(`document.getElementById("run-out").innerText`);
  const nSlots = +(demo.match(/(\d+)\s*tokens/) || [])[1];
  check(
    nSlots > 0 && !/F1|precision|recall|scoring/i.test(demo),
    "English demo tokens without scoring output: " +
      (await js(txt("run-status"))) +
      " " +
      demo.slice(0, 300),
  );
  await shot("model_demo");
  check(
    !(await js(`document.getElementById("review-panel").open`)),
    "corrections closed after new run",
  );
  await js(`document.querySelector("#review-panel summary").click()`);
  await until(
    `/^1-${Math.min(50, nSlots)} of ${nSlots}$/.test(${txt("rv-page")})`,
    10000,
    "review reloads for new run",
  );

  // demo analysis cards
  await js(`document.querySelector('#run-out a[href="#analysis"]').click()`);
  await until(
    `/^${nSlots} tokens/.test(${txt("an-info")})`,
    10000,
    "demo analysis header",
  );
  check(await js(visible("#an-demo")), "demo results offered for demo run");
  await js(`document.getElementById("an-demo").click()`);
  await until(
    `/Four demo results/.test(${txt("a-status")}) || /err/.test(document.getElementById("a-status").innerHTML)`,
    60000,
    "demo results loaded",
  );
  check(
    (await js(`document.querySelectorAll("#a-results > .panel").length`)) === 4,
    "four demo results: " + (await js(txt("a-status"))),
  );
  const sharesSettings = await cardSettings();
  check(
    /Y-axis \(optional\)\s+Genre/.test(sharesSettings) &&
      /Legend\s+Variant groups/.test(sharesSettings) &&
      !/Count distinct|Top variants|New column/.test(sharesSettings),
    "demo shares omit default settings",
  );
  const auxiliarySettings = await cardSettings(1);
  check(
    /Legend \(optional\)\s+lemma/.test(auxiliarySettings) &&
      /Filter by lemma\s+be, do/.test(auxiliarySettings) &&
      /Contracted \(variant group\)/.test(auxiliarySettings) &&
      !/New column|Rename values/.test(auxiliarySettings),
    "demo rates use existing columns",
  );
  check(
    await js(
      `!document.querySelectorAll("#a-results > .panel")[3].querySelector("details")`,
    ),
    "default overview has no settings disclosure",
  );
  const demoCards = await js(txt("a-results"));
  check(
    /negator shares by genre/.test(demoCards) &&
      /contraction by auxiliary and genre/.test(demoCards),
    "genre and auxiliary cards",
  );
  await js(
    `document.getElementById("a-clear").click(); document.getElementById("a-addbin").click(); true`,
  );
  await js(`(() => { const s = document.querySelector("#a-derive > div select"); s.value = "Document words"; s.dispatchEvent(new Event("change"));
        const ins = document.querySelectorAll("#a-derive > div input"); ins[0].value = "document size"; ins[0].dispatchEvent(new Event("input")); ins[0].dispatchEvent(new Event("change"));
        ins[1].value = "0, 800, 2500"; ins[1].dispatchEvent(new Event("input")); return true; })()`);
  await js(`document.getElementById("a-outcome").value = "don't"; true`);
  await kind("chisq");
  await js(
    `document.querySelectorAll("#p-factors input").forEach(i => i.checked = ["document size", "Genre"].includes(i.value)); true`,
  );
  await runAn(1, "chisq");
  const chi = await js(
    `document.querySelector("#a-results > .panel").innerText`,
  );
  check(
    /document size/.test(chi) && /Genre/.test(chi),
    "chisq rows: " + chi.slice(0, 300),
  );
  await kind("logit");
  await js(
    `document.querySelectorAll("#p-factors input").forEach(i => i.checked = ["document size", "Genre"].includes(i.value)); true`,
  );
  await runAn(2, "logit");
  await kind("variants");
  await js(`document.getElementById("p-by").value = "Genre"; true`);
  await runAn(3, "variants");
  check(
    await js(
      `document.getElementById("a-outcome").disabled && document.getElementById("a-denom").disabled`,
    ),
    "variant shares fixes the outcome to all variants",
  );
  check(
    !/Outcome|Any variant/.test(await cardSettings()),
    "variant shares omits the default outcome",
  );
  await kind("speakers");
  await js(`document.getElementById("p-min_slots").value = "1"; true`);
  await runAn(4, "speakers");
  await kind("trend");
  await js(`document.getElementById("p-x").value = "Document words"; true`);
  await runAn(5, "trend");
  await kind("collocates");
  await runAn(6, "collocates");
  await kind("summary");
  await js(
    `(() => { document.getElementById("a-addfilter").click(); const s = document.querySelector("#a-filters select"); s.value = "Genre"; s.dispatchEvent(new Event("change")); return true; })()`,
  );
  await js(
    `(() => { const c = document.querySelector("#a-filters input[type=checkbox]"); c.checked = true; c.dispatchEvent(new Event("change", { bubbles: true })); return true; })()`,
  );
  await js(`document.getElementById("a-denom").value = "target_zero"; true`);
  await runAn(7, "summary filtered");
  const filteredSettings = await cardSettings();
  check(
    /Filter by Genre\s+\S/.test(filteredSettings) &&
      /Ranges of Document words · 0, 800, 2500/.test(filteredSettings) &&
      /Only tokens with this variant or zero/.test(filteredSettings),
    "filtered summary shows exact shared settings",
  );
  check(
    /1 filter, 1 new column/.test(await js(txt("a-opts-sum"))),
    "options summary: " + (await js(txt("a-opts-sum"))),
  );
  check(
    (await js(`document.querySelectorAll("#a-results img").length`)) >= 4,
    "analysis charts",
  );
  await shot("analysis_demo");

  await js(`location.hash = "#models"`);
  await until(visible("#hf-form"), 10000, "Hugging Face import form");
  await js(`document.getElementById("hf-repo").value = "Hydragon123/spanish-intensifier-tagger";
        document.getElementById("hf-form").requestSubmit()`);
  await until(
    `${txt("hf-status")} && ${txt("hf-status")} !== "Downloading"`,
    480000,
    "Spanish tagger import",
  );
  check(
    (await js(txt("hf-status"))) === "Added spanish-intensifier-tagger",
    "Spanish tagger import: " + (await js(txt("hf-status"))),
  );
  await until(
    `document.querySelector("#models-out table")?.innerText.includes("spanish-intensifier-tagger")`,
    10000,
    "imported Spanish tagger listed",
  );

  await js(`location.hash = "#start"`);
  await until(visible("#demo-spanish-btn"), 10000, "Spanish demo choice");
  await js(`document.getElementById("demo-spanish-btn").click()`);
  await until(
    `/Demo files and settings loaded/.test(${txt("run-status")}) && location.hash === "#run"`,
    480000,
    "Spanish demo loads",
  );
  check(
    await js(`document.getElementById("c-language").value === "es" &&
        document.getElementById("c-model").value === "spanish-intensifier-tagger" &&
        document.getElementById("c-meta").value === "speakers.csv"`),
    "Spanish parser, full checkpoint, speaker metadata",
  );
  await js(`document.getElementById("preview-btn").click()`);
  await until(
    `/Preview done|err/.test(document.getElementById("run-status").innerHTML)`,
    120000,
    "Spanish preview",
  );
  check(
    /Preview done/.test(await js(txt("run-status"))),
    "Spanish preview succeeded",
  );
  await js(`document.getElementById("run-btn").click()`);
  await until(
    `/Done in|err/.test(document.getElementById("run-status").innerHTML)`,
    480000,
    "Spanish run",
  );
  check(/Done in/.test(await js(txt("run-status"))), "Spanish run succeeded");
  await js(`location.hash = "#analysis"`);
  await until(
    `/^[1-9]\\d* tokens, [1-9]\\d* with an overt variant, 24 documents/.test(${txt("an-info")}) &&
        ${visible("#an-demo")}`,
    10000,
    "Spanish tokens and variants",
  );
  await js(`document.getElementById("an-demo").click()`);
  await until(
    `/Six demo results/.test(${txt("a-status")}) ||
        /err/.test(document.getElementById("a-status").innerHTML)`,
    60000,
    "Spanish demo analyses",
  );
  const spanish =
    await js(`Array.from(document.querySelectorAll("#a-results > .panel")).map(card =>
        ({ title: card.querySelector("h3").textContent,
            charts: card.querySelectorAll("img").length, tables: card.querySelectorAll("table").length }))`);
  check(
    spanish.length === 6 &&
      spanish.every((card) => card.tables > 0) &&
      spanish.reduce((n, card) => n + card.charts, 0) === 4,
    "six Spanish result cards with tables and four charts: " +
      (await js(txt("a-status"))),
  );
  const spanishResults = await js(txt("a-results"));
  check(
    /errors grouped by doc/.test(spanishResults) &&
      !/expected count < 5|one level only/.test(spanishResults),
    "Spanish tests use clustered errors and adequate expected counts",
  );
  await shot("analysis_spanish_demo");

  // models section
  await js(`location.hash = "#models"`);
  await until(
    `document.querySelector("#models-out table")?.innerText.includes("spanish-intensifier-tagger")`,
    10000,
    "models list shows downloaded model",
  );
  check(
    (await js(visible("#upload-form"))) && (await js(visible("#hf-form"))),
    "upload + HF forms",
  );
  check(
    await js(
      `[...document.querySelectorAll("a")].some(a => a.href.endsWith("/api/demo/train.ipynb"))`,
    ),
    "train notebook link",
  );
  await shot("models");
} catch (err) {
  failures.push(String(err.stack || err));
} finally {
  chrome.kill();
}
errors.forEach((e) => failures.push(`page error: ${e}`));
console.log(
  failures.length
    ? `FAIL\n${failures.join("\n")}`
    : `OK, screenshots in ${OUT}`,
);
process.exit(failures.length ? 1 : 0);
