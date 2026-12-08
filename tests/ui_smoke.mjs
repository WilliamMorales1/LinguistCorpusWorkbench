// ui_smoke drives headless Chromium over CDP through Start, Files, Find, Run, Analysis, Models tabs; usage: node tests/ui_smoke.mjs [base] [outdir]
import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const BASE = process.argv[2] || "http://localhost:8001";
const OUT = process.argv[3] || tmpdir();
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// Port 0 + DevToolsActivePort: a fixed port would attach to a leftover browser and its stale localStorage.
const PROFILE = mkdtempSync(join(tmpdir(), "cw-"));
const chrome = spawn(
  process.env.CHROMIUM || "chromium",
  [
    "--headless=new",
    "--disable-gpu",
    "--remote-debugging-port=0",
    `--user-data-dir=${PROFILE}`,
    "--window-size=1280,1000",
    "about:blank",
  ],
  { stdio: "ignore", env: { ...process.env, TMPDIR: PROFILE } },
);
const chromeClosed = new Promise((resolve) => chrome.once("close", resolve));
let chromeError;
chrome.once("error", (error) => {
  chromeError = error;
});
const failures = [],
  errors = [];
let ws,
  seq = 0;
const pending = new Map();

async function closeBrowser() {
  ws?.close();
  chrome.kill();
  await chromeClosed;
  rmSync(PROFILE, { recursive: true, force: true, maxRetries: 3 });
}

process.once("SIGINT", async () => {
  await closeBrowser();
  process.exit(130);
});
process.once("SIGTERM", async () => {
  await closeBrowser();
  process.exit(143);
});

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
// tipShows focuses (or hovers) the first visible underlined term and reports whether its tooltip shows inside the viewport.
async function tipShows(term, hover = false) {
  const sel = `[data-term="${term}"]`;
  const pos =
    await js(`(() => { const b = [...document.querySelectorAll('${sel}')].find(e => e.offsetParent !== null);
    if (!b) return null; b.scrollIntoView({ block: "center" }); const r = b.getBoundingClientRect();
    ${hover ? "" : "b.focus();"} return [r.x + r.width / 2, r.y + r.height / 2]; })()`);
  if (!pos) return false;
  if (hover)
    await send("Input.dispatchMouseEvent", {
      type: "mouseMoved",
      x: pos[0],
      y: pos[1],
    });
  const shown =
    await js(`(() => { const t = document.getElementById("term-tip"), r = t.getBoundingClientRect();
    return !t.hidden && t.textContent.length > 20 && r.left >= 0 && r.top >= 0
      && r.right <= innerWidth && r.bottom <= innerHeight; })()`);
  await js("document.activeElement && document.activeElement.blur()");
  await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: 1, y: 1 });
  return shown;
}
const visible = (sel) =>
  `(() => { const e = document.querySelector(${JSON.stringify(sel)}); return !!e && e.offsetParent !== null; })()`;
try {
  let target;
  for (let i = 0; i < 40 && !target; i++) {
    if (chromeError) throw chromeError;
    try {
      const port = readFileSync(join(PROFILE, "DevToolsActivePort"), "utf8").split("\n")[0];
      target = await (
        await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, {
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
  await smoke(txt);
} catch (err) {
  failures.push(String(err.stack || err));
} finally {
  await closeBrowser();
}

async function smoke(txt) {
  await shot("start");
  check(
    (await js(visible("#demo-btn"))) && !(await js(visible("#drop"))),
    "start tab first, other steps hidden",
  );
  check(!(await js(visible("#a-run"))), "analysis hidden on start tab");
  check(
    !(await js(`!!document.getElementById("glossary")`)) &&
      !(await js(`!!document.querySelector(".term-q")`)),
    "no glossary or ? icons",
  );
  await js(`location.hash = "#analysis"`);
  await until(visible("#an-empty"), 5000, "analysis asks for model run first");
  await js(`location.hash = "#files"`);
  await until(visible("#drop"), 5000, "files tab shows drop zone");
  check(await tipShows("parser", true), "files tooltip shows on hover");

  check(
    await js(
      `(() => { const r = [...document.querySelectorAll('input[name="c-source"]')]; return r[0].value === "model" && r[0].checked && getConfig().variants.source === "model"; })()`,
    ),
    "neural model is first and default",
  );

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
  check(await tipShows("pos"), "find tooltip shows on focus");
  check(await tipShows("envelope", true), "find tooltip shows on hover");
  await js(`document.querySelector("#envelope-settings details").open = true`);
  check(await tipShows("dependent", true), "dependent tooltip stays on screen");
  await js(`document.querySelector("#envelope-settings details").open = false`);
  check(
    await js(
      String.raw`JSON.stringify(wordList("a\\, b, c\\\\d\nx")) === JSON.stringify(["a, b", "c\\d", "x"]) && wordList(["a, b", "c\\d"].map(wordEscape).join("\n")).join("|") === "a, b|c\\d"`,
    ),
    "variant list escapes comma and backslash",
  );
  const savedCfg = await js(`JSON.stringify(getConfig())`);
  await js(
    `(() => { const w = document.getElementById("c-words"); w.value = ""; w.dispatchEvent(new Event("change", { bubbles: true })); return true; })()`,
  );
  check(
    /at least one variant/.test(
      await js(
        `document.querySelector('[data-err-for="c-words"]')?.textContent || ""`,
      ),
    ),
    "empty variant list warns next to the field",
  );
  await js(
    `(() => { const p = document.getElementById("c-pattern"); p.value = "(ing"; p.dispatchEvent(new Event("change", { bubbles: true })); return true; })()`,
  );
  check(
    !!(await js(
      `document.querySelector('[data-err-for="c-pattern"]')?.textContent`,
    )),
    "bad pattern warns next to the field",
  );
  await js(`setConfig(${savedCfg}); showProblems(); true`);
  check(
    !(await js(`document.querySelector("[data-err-for]")?.textContent || ""`)),
    "restored settings have no warnings",
  );
  check(
    await js(
      `!document.getElementById("c-feats").closest("details").open && !document.getElementById("detail-settings").open && !document.getElementById("a-opts").open`,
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
  check(await tipShows("preview"), "run tooltip shows on focus");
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
  check(/cpu\s*device/.test(runText), "run reports cpu device");
  await js(`document.getElementById("where-panel").open = true`);
  await until(
    `/no GPU|has a GPU/.test(${txt("dev-info")})`,
    30000,
    "device info shown",
  );
  await js(
    `(() => { const c = document.getElementById("run-device"); c.value = "remote"; c.dispatchEvent(new Event("change")); return true; })()`,
  );
  check(
    await js(`!document.getElementById("rw-box").classList.contains("hidden")`),
    "remote worker fields shown",
  );
  await until(
    `/Sign in/.test(${txt("cl-login")}) && document.getElementById("cl-who").textContent !== "Colab CLI missing on this server."`,
    90000,
    "Colab sign-in button ready (CLI found)",
  );
  await js(
    `(() => { const u = document.getElementById("rw-url"); u.value = "http://127.0.0.1:9"; u.dispatchEvent(new Event("change")); document.getElementById("rw-test").click(); return true; })()`,
  );
  await until(
    `/Cannot reach/.test(${txt("rw-status")})`,
    20000,
    "unreachable worker message",
  );
  check(
    /remote worker/.test(await js(txt("where-now"))),
    "where summary shows remote",
  );
  await js(
    `(() => { const c = document.getElementById("run-device"); c.value = "cpu"; c.dispatchEvent(new Event("change")); document.getElementById("where-panel").open = false; return true; })()`,
  );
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
    /^document,sentence_id,token,/.test(csv) &&
      csv.includes("realmente") &&
      csv.includes(",f"),
    "tokens CSV: " + csv.slice(0, 120),
  );
  check(
    csv.split("\n")[0].split(",").includes("part_of_speech") &&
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

  check(
    await js(`(() => {
      const pick = (v) => document.querySelector('input[name="c-source"][value="' + v + '"]').click();
      const model = document.getElementById("c-model");
      const hidden = () => document.getElementById("detail-settings").classList.contains("hidden") + "";
      const select = (name) => { model.value = name; model.dispatchEvent(new Event("change", { bubbles: true })); };
      const was = model.value;
      pick("model");
      MODELS.push({ name: "custom", labels: ["B-X"], mb: 0 });
      model.append(new Option("custom", "custom"));
      select("custom");
      const custom = hidden();
      MODELS.pop();
      fillModels(was);
      pick("words");
      return custom === "false" && hidden() === "false";
    })()`),
    "neural models keep variant details",
  );

  // variable context modes + language names
  check(
    await js(
      `[...document.getElementById("c-language").options].some(o => /Spanish \\(es\\)/.test(o.text))`,
    ),
    "language select shows names",
  );
  await js(
    `document.querySelector('input[name="c-mode"][value="variants"]').click(); true`,
  );
  check(
    await js(
      `document.querySelector('input[name="c-mode"]:checked').value === "variants" && document.getElementById("window-settings").classList.contains("hidden") && /every place a variant/.test((drawRunSummary(), document.getElementById("run-summary").textContent))`,
    ),
    "variant-found mode: slots = variant matches",
  );
  check(
    await js(`(() => {
      const box = document.getElementById("zero-rules"), z = document.getElementById("c-zero-deprel");
      if (box.classList.contains("hidden")) return false;
      z.value = "acl:relcl"; box.dispatchEvent(new Event("input", { bubbles: true }));
      const ok = !document.getElementById("window-settings").classList.contains("hidden") &&
        getConfig().slots.zero.deprel.join() === "acl:relcl" &&
        /plus zero tokens \\(relation acl:relcl\\)/.test((drawRunSummary(), document.getElementById("run-summary").textContent));
      z.value = ""; box.dispatchEvent(new Event("input", { bubbles: true }));
      return ok && document.getElementById("window-settings").classList.contains("hidden");
    })()`),
    "variant mode: zero rules show window and reach config",
  );
  await js(
    `document.querySelector('input[name="c-mode"][value="words"]').click(); true`,
  );
  check(
    await js(
      `!document.getElementById("window-settings").classList.contains("hidden") && !document.getElementById("kind-settings") && [...document.querySelectorAll("#cfg-form > fieldset")].map(f => f.id).join() === "source-settings,word-settings,envelope-settings,window-settings,dontcount-settings" && document.querySelector("#dontcount-settings #c-exclude") && document.querySelector("#dontcount-settings #c-nodeprel")`,
    ),
    "eligible-word mode shows window; tab follows variants, context, don't-count",
  );
  check(
    await js(
      `document.querySelector("#cfg-form fieldset").id === "source-settings" && document.querySelector("#c-rels").className === document.querySelector("#c-upos").className && /Describes a noun/.test(document.querySelector("#c-upos [data-note]").dataset.note) && /Noun phrase/.test(document.querySelector("#c-rels [data-note]").dataset.note) && [...document.querySelectorAll("legend, h2, .tab")].every(e => !/^\\s*([A-D]|Step \\d|\\d)[.:] /.test(e.textContent))`,
    ),
    "source first, relation picker mirrors POS, POS defined",
  );
  check(
    await js(
      `[...document.querySelectorAll("input[placeholder],textarea[placeholder]")].every(e => !/=>|e\\.g\\.|[:=$]/.test(e.placeholder))`,
    ),
    "no example placeholders",
  );
  await js(
    `document.querySelector('#c-rels input[value="acl:relcl"]').click(); true`,
  );
  check(
    (await js(`document.getElementById("c-deprel").value`)) === "acl:relcl",
    "relation chip fills relation box",
  );
  await js(
    `document.querySelector('#c-rels input[value="acl:relcl"]').click(); true`,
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
  await js(`document.getElementById("a-opts").open = true`);
  check(await tipShows("outcome"), "analysis outcome tooltip shows");
  await js(`document.getElementById("a-opts").open = false`);
  const kindBefore = await js(`document.getElementById("a-kinds").value`);
  const setKind = (k) =>
    js(
      `(() => { const s = document.getElementById("a-kinds"); s.value = "${k}"; s.dispatchEvent(new Event("change")); return true; })()`,
    );
  await setKind("chisq");
  check(
    /expected counts/.test(await js(txt("a-kind-about"))) &&
      (await tipShows("p")),
    "chi-square note and p value tooltip",
  );
  await setKind(kindBefore);
  const outputs =
    await js(`[...document.querySelectorAll("#a-kinds optgroup")].map(group =>
        [group.label, [...group.children].map(option => option.text)])`);
  check(
    JSON.stringify(outputs) ===
      JSON.stringify([
        [
          "Charts with tables",
          [
            "Rate bar chart",
            "Horizontal bar chart",
            "Stacked bar chart",
            "Line chart",
            "Dot plot",
            "Correspondence map",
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
    await js(`document.getElementById("a-params").innerText.includes("Percent with")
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
      `document.querySelector("#a-results > .panel h3").textContent === "Rate bar chart"`,
    ),
    "result card uses the selected output name",
  );
  const rateSettings = await cardSettings();
  check(
    /Category\s+sex/.test(rateSettings) &&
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

  for (const [study, language, setting, groups, hasZero] of [
    ["french", "fr", 'getConfig().variants.scope === "linked"', ["ne"], true],
  ]) {
    await js(`location.hash = "#start"`);
    await until(visible(`#demo-${study}-btn`), 5000, `${study} demo choice`);
    await js(`document.getElementById("demo-${study}-btn").click()`);
    await until(
      `/Demo files and settings loaded/.test(${txt("run-status")}) && location.hash === "#run"`,
      60000,
      `${study} demo loads`,
    );
    check(
      await js(`getConfig().language === "${language}" && (${setting})`),
      `${study} demo settings`,
    );
    await js(`document.getElementById("run-btn").click()`);
    await until(
      `/Done in|err/.test(document.getElementById("run-status").innerHTML)`,
      240000,
      `${study} demo run`,
    );
    await until(
      `!!document.querySelector('#run-out a[href="#analysis"]')`,
      5000,
      `${study} demo analysis link`,
    );
    check(
      !/Variants with no group/.test(await js(txt("run-out"))),
      `${study} demo has no ungrouped warning`,
    );
    await js(`document.querySelector('#run-out a[href="#analysis"]').click()`);
    await until(
      `/^[1-9][0-9]* tokens/.test(${txt("an-info")})`,
      10000,
      `${study} demo analysis header`,
    );
    const factors = await js(
      `api("/api/analysis/factors?state=" + S.model.state)`,
    );
    check(
      groups.every((group) => factors.variant_groups.includes(group)) &&
        (!hasZero || factors.report.slots > factors.report.applied),
      `${study} demo variant groups`,
    );
  }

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
    await js(
      `document.getElementById("c-words").value.startsWith("aren't, isn't,") && getConfig().variants.words.length === 42`,
    ),
    "demo variant words comma separated",
  );
  check(
    (await js(`document.getElementById("c-meta").value`)) === "genres.csv",
    "demo metadata sheet",
  );
  check(
    await js(`/\\(run takes about \\d+ (s|min)\\)/.test(${txt("run-summary")})`),
    "English demo run estimate",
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
  await until(
    `!document.getElementById("a-runall").disabled`,
    15000,
    "demo suggestions load",
  );
  const nSteps = await js(`document.querySelectorAll("#a-steps > li").length`);
  check(
    nSteps >= 4 &&
      /Contracted/.test(await js(txt("a-steps"))) &&
      /Genre/.test(await js(txt("a-steps"))),
    `demo suggestions list (${nSteps})`,
  );
  await js(
    `document.getElementById("a-clear").click(); document.getElementById("a-runall").click()`,
  );
  await until(
    `/results? below/.test(${txt("a-suggest-status")}) || /err/.test(document.getElementById("a-suggest-status").innerHTML)`,
    90000,
    "suggested analyses run",
  );
  check(
    (await js(`document.querySelectorAll("#a-results > .panel").length`)) ===
      nSteps &&
      /^Suggested 1:/.test(
        await js(
          `document.querySelector("#a-results > .panel h3").textContent`,
        ),
      ),
    "run all gives one card per suggestion in order: " +
      (await js(txt("a-suggest-status"))) +
      " " +
      (await js(
        `JSON.stringify([...document.querySelectorAll("#a-results > .panel h3")].map(h => h.textContent))`,
      )),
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
  // 81,632 chars: model 25 s load + chars / 430, plus parser
  check(
    await js(`/\\(run takes about 6 min\\)/.test(${txt("run-summary")})`),
    "neural model run estimate: " + (await js(txt("run-summary"))).slice(0, 120),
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
    900000,
    "Spanish run",
  );
  check(/Done in/.test(await js(txt("run-status"))), "Spanish run succeeded");
  await js(`location.hash = "#analysis"`);
  await until(
    `/^[1-9]\\d* tokens, [1-9]\\d* with an overt variant, 24 documents/.test(${txt("an-info")}) &&
        !document.getElementById("a-runall").disabled`,
    10000,
    "Spanish tokens and variants",
  );
  await js(`document.getElementById("a-clear").click(); document.getElementById("a-runall").click()`);
  await until(
    `/results? below/.test(${txt("a-suggest-status")}) ||
        /err/.test(document.getElementById("a-suggest-status").innerHTML)`,
    90000,
    "Spanish suggested analyses",
  );
  const spanish =
    await js(`Array.from(document.querySelectorAll("#a-results > .panel")).map(card =>
        ({ charts: card.querySelectorAll("img").length, tables: card.querySelectorAll("table").length }))`);
  check(
    spanish.length >= 4 &&
      spanish.every((card) => card.tables > 0) &&
      spanish.some((card) => card.charts > 0),
    "Spanish suggestion cards with tables and charts: " +
      (await js(txt("a-suggest-status"))),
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
}
errors.forEach((e) => failures.push(`page error: ${e}`));
console.log(
  failures.length
    ? `FAIL\n${failures.join("\n")}`
    : `OK, screenshots in ${OUT}`,
);
process.exit(failures.length ? 1 : 0);
