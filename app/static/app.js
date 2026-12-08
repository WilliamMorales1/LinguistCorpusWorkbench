const $ = (id) => document.getElementById(id);
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      })[c],
  );
const fmt = (s) => esc(s).replace(/\[\[(.+?)\]\]/g, "<i>$1</i>");
const mk = (tag, cls = "", html = "") => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (html) e.innerHTML = html;
  return e;
};
const KEY = "cw.v3.";
const S = JSON.parse(sessionStorage.getItem(KEY + "session") || "{}");
const saveS = () => sessionStorage.setItem(KEY + "session", JSON.stringify(S));
// One definition per term; underlined words and analysis notes read it.
const GLOSS = {
  document: [
    "Document",
    "An uploaded text file. Its filename without the extension is its ID.",
  ],
  token: [
    "Token",
    "One eligible context in the envelope of variation. One row in the CSV. Rates use all eligible tokens.",
  ],
  envelope: [
    "Variable context",
    "Also called the envelope of variation. All contexts where any variant could occur. Each one is a token.",
  ],
  dontcount: [
    "Don't-count cases",
    "Contexts where only one variant is possible, or where the variants cannot be told apart. They stay out of rates.",
  ],
  variant: ["Variant", "The form used in a token, such as [[don't]] or [[do not]]."],
  zero: ["Zero", "The variant for a token with no overt form."],
  factor: [
    "Factor",
    "A column used to compare variants, such as [[genre]] or [[speaker age]].",
  ],
  parser: [
    "Parser",
    "Stanza software. It splits sentences and labels each word with lemma, part of speech, and relations.",
  ],
  pos: [
    "Part of speech",
    "Grammatical category of a word, from the Universal Dependencies set. NOUN: [[dog]], [[idea]]. VERB: [[run]]. ADJ: [[big]].",
  ],
  lemma: ["Lemma", "Dictionary form of a word. [[said]], [[says]] -> [[say]]."],
  relation: [
    "Relation",
    "Grammatical link from a word to its head, such as [[nsubj]] (subject) or [[acl:relcl]] (relative clause).",
  ],
  feature: [
    "Feature",
    "Grammatical detail on a word, written Name=Value, such as [[Tense=Past]] or [[Number=Plur]].",
  ],
  head: [
    "Head",
    "The word another word depends on. In [[big dog]], [[dog]] is the head of [[big]].",
  ],
  dependent: [
    "Dependent",
    "A word attached to another word. In [[big dog]], [[big]] is a dependent of [[dog]].",
  ],
  regex: [
    "Regular expression",
    "A text pattern. [[^un]] matches words starting with [[un]]. [[ing$]] matches words ending in [[ing]].",
  ],
  model: [
    "Neural model",
    "A trained network that marks variant spans in text. Choose its labels below.",
  ],
  window: [
    "Window",
    "How many words around the token to search for a variant.",
  ],
  scope: [
    "Counting",
    "All words in range: any nearby word. Dependents: words attached to the token. Linked: head or dependents.",
  ],
  group: [
    "Variant group",
    "Several variants counted together, such as all intensifiers other than [[muy]].",
  ],
  sheet: [
    "Speaker sheet",
    "A csv or xlsx table with one row per document or speaker. Its columns become factors.",
  ],
  outcome: [
    "Outcome",
    "What the rate counts: any overt variant, one variant, or one variant group.",
  ],
  denominator: [
    "Denominator",
    "What the percent is out of: all tokens, or only tokens with the outcome or zero.",
  ],
  filter: ["Filter", "Keep only tokens whose column has chosen values."],
  derive: [
    "New column",
    "Ranges bin a number ([[age 20-39]]). Renamed values merge levels ([[Bogota]], [[Cali]] -> [[urban]]).",
  ],
  preview: [
    "Preview",
    "Parses the first sentences only and lists up to 40 tokens. Nothing is saved.",
  ],
  device: [
    "Device",
    "CPU works everywhere. A GPU runs neural models about 10 times faster. Auto uses a GPU when the server has one.",
  ],
  worker: [
    "Remote worker",
    "A copy of this app on a Colab GPU. Runs go there; results come back here.",
  ],
  review: [
    "Review",
    "Drop wrong tokens or change their variant. Analysis then uses the corrected tokens.",
  ],
  chisq: [
    "Chi-square test",
    "Tests whether variant rates differ across a factor's levels. Needs expected counts of 5 or more per cell.",
  ],
  p: [
    "p value",
    "Chance of a difference this large if the factor had no effect. Below .05 is the usual cutoff.",
  ],
  logit: [
    "Logistic regression",
    "Tests several factors at once. Each odds ratio is one factor's effect with the others held constant.",
  ],
  odds: [
    "Odds ratio",
    "Above 1: the level favors the outcome. Below 1: it disfavors it. Compared with the reference level.",
  ],
  cluster: [
    "Speaker clustering",
    "Corrects standard errors when one speaker gives many tokens. Used with 20 or more speakers.",
  ],
  ca: [
    "Correspondence analysis",
    "Places factor levels and variants on a map. Close points co-occur more than chance.",
  ],
  collocate: [
    "Collocate",
    "A word in the token column. Shows which words favor each variant.",
  ],
  speakers: [
    "Speaker spread",
    "One dot per speaker or document. Shows whether a few people drive the overall rate.",
  ],
  trend: [
    "Trend",
    "Rate across a numeric factor, such as [[age]] or [[year]], in bins.",
  ],
  summary: ["Count table", "Tokens and variants per document, with totals."],
};
// Underlined word with a hover definition; note adds text after the glossary entry.
function termTip(term, text, note) {
  const w = mk("span", "", esc(text));
  if (term) w.dataset.term = term;
  if (note) w.dataset.note = note;
  w.tabIndex = 0;
  return w;
}
const TERM_SEL = "[data-term],[data-note]";
function addTerms(root = document) {
  for (const el of root.querySelectorAll(TERM_SEL)) el.tabIndex = 0;
}
const TIP = mk("div", "term-tip");
TIP.id = "term-tip";
TIP.setAttribute("role", "tooltip");
TIP.hidden = true;
document.body.append(TIP);
let tipFor = null;
function showTip(el) {
  if (tipFor === el) return;
  const g = GLOSS[el.dataset.term],
    note = el.dataset.note;
  if (!g && !note) return;
  hideTip();
  tipFor = el;
  TIP.innerHTML =
    (g ? `<b>${esc(g[0])}.</b> ${fmt(g[1])}` : "") +
    (note ? (g ? " " : "") + fmt(note) : "");
  TIP.hidden = false;
  el.setAttribute("aria-describedby", "term-tip");
  placeTip();
}
// Fixed position clamped to the viewport so tips near an edge stay readable.
function placeTip() {
  if (!tipFor) return;
  if (!tipFor.isConnected) return hideTip();
  const r = tipFor.getBoundingClientRect(),
    m = 8;
  const x = Math.min(Math.max(m, r.left), innerWidth - TIP.offsetWidth - m);
  let y = r.bottom + 6;
  if (y + TIP.offsetHeight > innerHeight - m)
    y = Math.max(m, r.top - TIP.offsetHeight - 6);
  TIP.style.left = `${x}px`;
  TIP.style.top = `${y}px`;
}
function hideTip() {
  if (!tipFor) return;
  tipFor.removeAttribute("aria-describedby");
  tipFor = null;
  TIP.hidden = true;
}
document.addEventListener("mouseover", (e) => {
  const t = e.target.closest?.(TERM_SEL);
  if (t) showTip(t);
  else if (!document.activeElement?.matches?.(TERM_SEL)) hideTip();
});
document.addEventListener("focusin", (e) =>
  e.target.matches?.(TERM_SEL) ? showTip(e.target) : hideTip(),
);
document.addEventListener("focusout", hideTip);
document.addEventListener("keydown", (e) => e.key === "Escape" && hideTip());
addEventListener("scroll", placeTip, true);
addEventListener("resize", placeTip);
// [tag, name, definition, examples]; POS and relation pickers share one layout.
const UPOS = [
  ["ADJ", "adjective", "Describes a noun.", "big, old"],
  ["ADV", "adverb", "Modifies a verb, adjective, or clause.", "very, often"],
  ["NOUN", "noun", "Names a person, place, thing, or idea.", "dog, idea"],
  [
    "PROPN",
    "proper noun",
    "Name of a specific person, place, or group.",
    "Paris, Ana",
  ],
  ["VERB", "verb", "Names an action, event, or state.", "run, say"],
  [
    "AUX",
    "auxiliary",
    "Helper verb that marks tense, mood, or voice.",
    "will, has, is",
  ],
  ["PRON", "pronoun", "Stands in for a noun phrase.", "she, who"],
  [
    "DET",
    "determiner",
    "Marks which or how much a noun refers to.",
    "the, this",
  ],
  [
    "ADP",
    "preposition",
    "Links a noun phrase to the rest of the clause.",
    "in, of",
  ],
  ["NUM", "number", "Counts or orders.", "two, 3"],
  ["CCONJ", "conjunction", "Joins two equal parts.", "and, but"],
  ["SCONJ", "subordinator", "Introduces a dependent clause.", "that, if"],
  [
    "PART",
    "particle",
    "Small function word that fits no other class.",
    "not, to",
  ],
  [
    "INTJ",
    "interjection",
    "Stands alone as an exclamation or reply.",
    "oh, yes",
  ],
];
const RELS = [
  [
    "nsubj",
    "subject",
    "Noun phrase doing the action of the verb.",
    "she in 'she left'",
  ],
  [
    "obj",
    "object",
    "Noun phrase receiving the action of the verb.",
    "book in 'read a book'",
  ],
  ["root", "main verb", "Head of the whole sentence.", "left in 'she left'"],
  [
    "aux",
    "auxiliary",
    "Helper verb attached to a main verb.",
    "will in 'will go'",
  ],
  [
    "acl:relcl",
    "relative clause verb",
    "Verb of a clause that modifies a noun.",
    "saw in 'the man I saw'",
  ],
  [
    "ccomp",
    "complement clause",
    "Clause with its own subject that completes a verb.",
    "left in 'said she left'",
  ],
  [
    "xcomp",
    "open complement",
    "Clause or phrase whose subject comes from the main verb.",
    "go in 'want to go'",
  ],
  [
    "amod",
    "adjective modifier",
    "Adjective inside a noun phrase.",
    "big in 'big dog'",
  ],
  [
    "advmod",
    "adverb modifier",
    "Adverb attached to a word.",
    "very in 'very big'",
  ],
];
const pickHtml = (list) =>
  list
    .map(
      ([u, n, def, ex]) =>
        `<label><input type="checkbox" value="${esc(u)}"> <span data-note="${esc(`${u}. ${def} Examples: [[${ex}]].`)}" tabindex="0">${esc(n)}</span></label>`,
    )
    .join("");
// Relation boxes mirror the relation list field, which stays the saved value.
function syncRels() {
  const cur = wordList($("c-deprel").value);
  $("c-rels")
    .querySelectorAll("input")
    .forEach((i) => (i.checked = cur.includes(i.value)));
}
let DEFAULT = null,
  MODELS = [],
  FILES = [];

async function api(url, opts) {
  const res = await fetch(url, opts);
  const body = await res.json().catch(() => ({}));
  if (!res.ok)
    throw new Error(
      res.status === 499
        ? "Stopped"
        : typeof body.detail === "string"
          ? body.detail
          : JSON.stringify(body.detail || body),
    );
  return body;
}
const post = (url, data, extra = {}) =>
  api(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(extra.headers || {}),
    },
    body: JSON.stringify(data),
    signal: extra.signal,
  });
const newRunId = () =>
  crypto.randomUUID
    ? crypto.randomUUID().replace(/-/g, "")
    : `${Date.now()}${Math.random().toString(36).slice(2)}`;
// Stop flags the run on the server (kills its process), then aborts the fetch
function stoppable(stopBtn) {
  const run = { id: newRunId(), ctl: new AbortController() };
  run.post = (url, data) =>
    post(url, data, {
      headers: { "X-Run-Id": run.id },
      signal: run.ctl.signal,
    });
  run.api = (url, opts = {}) =>
    api(url, {
      ...opts,
      signal: run.ctl.signal,
      headers: { ...(opts.headers || {}), "X-Run-Id": run.id },
    });
  stopBtn.disabled = false;
  stopBtn.classList.remove("hidden");
  stopBtn.onclick = () => {
    stopBtn.disabled = true;
    fetch(`/api/cancel/${run.id}`, { method: "POST" })
      .catch(() => {})
      .finally(() => run.ctl.abort());
  };
  run.done = () => {
    stopBtn.classList.add("hidden");
    stopBtn.onclick = null;
  };
  return run;
}
const isStop = (e) =>
  !!e && (e.name === "AbortError" || /^stopped/i.test(e.message || ""));

// ---- views ----
function showView() {
  const v = (location.hash || "").slice(1) || (S.files ? "files" : "start");
  const view = document.querySelector(`[data-view="${v}"]`) ? v : "start";
  document
    .querySelectorAll("[data-view]")
    .forEach((s) => s.classList.toggle("hidden", s.dataset.view !== view));
  document
    .querySelectorAll("[data-view-link]")
    .forEach((a) =>
      a.dataset.viewLink === view
        ? a.setAttribute("aria-current", "page")
        : a.removeAttribute("aria-current"),
    );
  if (view === "analysis") loadAnalysis();
  if (view === "find") fitBoxes();
  if (view === "run") {
    drawRunSummary();
    loadReview();
  }
  ticks();
  window.scrollTo(0, 0);
}
function ticks() {
  const done = { files: !!S.files, run: !!S.model };
  document
    .querySelectorAll("[data-tick]")
    .forEach((t) => (t.textContent = done[t.dataset.tick] ? "\u2713" : ""));
}
// plain-language recap of files + settings, so Run tab shows what will happen
function drawRunSummary() {
  const box = $("run-summary"),
    c = getConfig(),
    v = c.variants;
  const upos = c.slots.upos.map(
    (u) => (UPOS.find((x) => x[0] === u) || [u, u])[1],
  );
  const rules = [
    upos.length ? upos.join(" or ") : "",
    c.slots.lemmas.length
      ? `lemmas: ${c.slots.lemmas.slice(0, 6).join(", ")}${c.slots.lemmas.length > 6 ? ", ..." : ""}`
      : "",
    c.slots.pattern ? `matching ${c.slots.pattern}` : "",
    c.slots.deprel.length ? `relation ${c.slots.deprel.join(" or ")}` : "",
    c.slots.feats.length ? `features ${c.slots.feats.join(", ")}` : "",
    c.slots.has_dependent.length
      ? `with dependent ${c.slots.has_dependent.join(" or ")}`
      : "",
    c.slots.head_upos.length ||
    c.slots.head_deprel.length ||
    c.slots.head_feats.length
      ? `head ${[...c.slots.head_upos, ...c.slots.head_deprel, ...c.slots.head_feats].join(", ")}`
      : "",
  ]
    .filter(Boolean)
    .join("; ");
  const byVariant = c.slots.mode === "variants";
  const zero = Object.entries(c.slots.zero || {})
    .map(
      ([k, xs]) =>
        `${k === "has_dependent" ? "with dependent" : k === "deprel" ? "relation" : k} ${xs.join(" or ")}`,
    )
    .join("; ");
  const slots = byVariant
    ? `every place a variant occurs${rules ? ` (${rules})` : ""}${zero ? `, plus zero tokens (${zero})` : ""}`
    : rules;
  const vars =
    v.source === "model"
      ? v.model
        ? `model ${esc(v.model)}${v.labels.length ? ` (${esc(v.labels.join(", "))})` : ""}`
        : `<span class="err">no model chosen</span>`
      : v.words.length
        ? `word list: ${esc(v.words.slice(0, 6).join(", "))}${v.words.length > 6 ? ", ..." : ""}`
        : `<span class="err">word list is empty</span>`;
  const row = (k, val, href) =>
    `<div><span class="muted inline-block w-28">${k}</span> ${val} <a class="chip" href="${href}">change</a></div>`;
  box.innerHTML =
    row(
      "Files",
      S.files
        ? `${S.files.docs} documents, ${FILES.length} files${usesModel() || c.parser.depparse ? ` (run takes ${estimate(S.files.chars)})` : ""}`
        : `<span class="err">none yet</span>`,
      "#files",
    ) +
    row("Language", esc(c.language || "-"), "#files") +
    row(
      "Parser stages",
      (c.parser.depparse
          ? "Part-of-speech tagging and dependency parsing"
          : c.parser.pos
            ? "Part-of-speech tagging"
            : "Tokenization only") +
        (c.parser.from_file ? "; CoNLL-U files keep their annotation" : ""),
      "#find",
    ) +
    row(
      "Envelope",
      slots
          ? esc(slots)
          : `<span class="err">no token rule yet</span>`,
      "#find",
    ) +
    row(
      "Variants",
      byVariant
        ? vars
        : `${vars}${v.before ? `, ${{ linked: "linked words", dependents: "dependent words" }[v.scope] || `up to ${v.before} words`} ${{ before: "before", after: "after", both: "on either side of" }[v.side]} the token` : ""}${v.slot_forms.length ? `; token word forms: ${esc(v.slot_forms.map((x) => x[1]).join(", "))}` : ""}`,
      "#find",
    ) +
    row(
      "Speaker sheet",
      c.metadata.file
        ? esc(`${c.metadata.file} (id column ${c.metadata.key || "first"})`)
        : "none",
      "#files",
    );
}
window.addEventListener("hashchange", showView);

// ---- output rendering ----
const isNum = (v) => typeof v === "number";
function csvOf(columns, rows) {
  const q = (v) =>
    v === null || v === undefined
      ? ""
      : /[",\n]/.test(String(v))
        ? `"${String(v).replace(/"/g, '""')}"`
        : String(v);
  return [columns, ...rows].map((r) => r.map(q).join(",")).join("\n") + "\n";
}
function download(name, data, type) {
  const a = mk("a");
  a.href = URL.createObjectURL(new Blob([data], { type }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
const fileSafe = (s) => (s || "table").replace(/[^\w.-]+/g, "_").slice(0, 60);
// stored column names -> UI terms (analysis and tokens.csv already use these)
const COL_NAMES = {
  doc: "document",
  slot: "token",
  slots: "tokens",
  slot_at: "token_offset",
};
const colName = (c) => COL_NAMES[c] || c;
function tableEl(columns, rows, shape, title) {
  const wrap = mk("div", "space-y-1");
  const box = mk("div", "overflow-auto max-h-96");
  const displayColumns = columns.map(colName);
  const head = displayColumns.map((c) => `<th>${esc(c)}</th>`).join("");
  const body = rows
    .map(
      (r) =>
        "<tr>" +
        r
          .map(
            (v) =>
              `<td class="${isNum(v) ? "num" : ""}" title="${esc(v)}">${esc(v === null ? "" : v)}</td>`,
          )
          .join("") +
        "</tr>",
    )
    .join("");
  box.innerHTML = `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
  wrap.append(box);
  const foot = mk("div", "text-xs flex gap-3 items-center");
  const n = shape
    ? shape[0] > rows.length
      ? `first ${rows.length} of ${shape[0]} rows`
      : `${shape[0]} rows`
    : `${rows.length} rows`;
  foot.append(mk("span", "muted", n));
  const b = mk("button", "chip", "csv");
  b.type = "button";
  b.onclick = () =>
    download(fileSafe(title) + ".csv", csvOf(displayColumns, rows), "text/csv");
  foot.append(b);
  wrap.append(foot);
  return wrap;
}
function renderItems(box, items) {
  for (const it of items) {
    if (it.title) box.append(mk("h4", "", esc(it.title)));
    if (it.type === "text") {
      const p = mk("pre");
      p.textContent = it.text;
      box.append(p);
    } else if (it.type === "table")
      box.append(tableEl(it.columns, it.data, it.shape, it.title));
    else if (it.type === "image") {
      const img = mk("img");
      img.src = `data:image/png;base64,${it.png}`;
      img.alt = it.title || "chart";
      const a = mk("a", "chip", "png");
      a.href = img.src;
      a.download = "chart.png";
      const foot = mk("div", "text-xs");
      foot.append(a);
      box.append(img, foot);
    }
  }
}

// ---- files ----
// Rough CPU rates (chars per second, load excluded): parser on demo and real transcripts;
// any neural model uses the XLM-R base fit on 3, 12, 24 Spanish excerpts (46, 148, 208 s)
const CHARS_PER_S = 800,
  LOAD_S = 15,
  MODEL_CHARS_PER_S = 430,
  MODEL_LOAD_S = 25;
function aboutTime(s) {
  return s < 90
    ? `about ${Math.round(s / 10) * 10 || 10} s`
    : `about ${Math.round(s / 60)} min`;
}
function usesModel() {
  return radio("c-source") === "model" && !!$("c-model").value;
}
function runSeconds(chars) {
  const parse = LOAD_S + chars / CHARS_PER_S;
  if (!usesModel()) return parse;
  return (
    MODEL_LOAD_S +
    chars / MODEL_CHARS_PER_S +
    (getConfig().parser.depparse ? parse : 0)
  );
}
function estimate(chars) {
  return aboutTime(runSeconds(chars));
}
function showFiles(r) {
  S.files = {
    demo: r.demo,
    state: r.state,
    files: r.files,
    saved: r.saved,
    docs: (r.frames.docs || [0])[0],
    chars: r.chars || 0,
  };
  saveS();
  FILES = r.saved;
  const out = $("files-out");
  out.innerHTML = "";
  const tables = r.saved.filter((f) => /\.(csv|tsv|xlsx|xls)$/i.test(f));
  $("files-status").textContent =
    `${r.saved.length} files saved. ${S.files.docs} documents (${S.files.chars < 10000 ? S.files.chars : `${Math.round(S.files.chars / 1000)}k`} characters; run takes ${estimate(S.files.chars)}).` +
    (tables.length ? ` Sheets: ${tables.join(", ")}.` : "");
  if (runSeconds(S.files.chars) > 1800)
    out.append(
      mk(
        "p",
        "warn text-xs",
        `Large corpus: the run takes ${estimate(S.files.chars)} on this server. Try a few files first to check the settings; run the rest after.`,
      ),
    );
  for (const e of r.errors || [])
    out.append(
      mk(
        "pre",
        "err",
        esc(typeof e === "string" ? e : `${e.file}: ${e.error}`),
      ),
    );
  if (r.preview) {
    out.append(mk("h4", "", "First 300 characters of each document"));
    out.append(
      tableEl(r.preview.columns, r.preview.data, r.preview.shape, "documents"),
    );
  }
  fillFileSelects();
  $("run-out").innerHTML = "";
  ticks();
  $("run-status").innerHTML = S.model
    ? `Files changed. Analysis still shows the last run; press Find tokens and variants to include the new files.`
    : "";
}
async function upload(list) {
  if (!list.length) return;
  const autoDetectLanguage = !S.files;
  const fd = new FormData();
  for (const f of list) fd.append("files", f, f.webkitRelativePath || f.name);
  if (S.files) fd.append("add", S.files.files);
  $("files-status").textContent = `Uploading ${list.length} files`;
  try {
    const result = await api("/api/files", {
      method: "POST",
      body: fd,
    });
    showFiles(result);
    if (autoDetectLanguage && result.detected_language) {
      const code = result.detected_language,
        sel = $("c-language");
      ensureOption(sel, code, `${langName(code)} (${code})`);
      sel.value = code;
      $("lang-status").textContent = LANGS?.includes(code)
        ? `Detected ${langName(code)}. Change this selection if needed.`
        : `Detected ${langName(code)}. Download its parser under More options.`;
      pendingCfg = null;
      saveCfg();
      modelWarn();
    }
  } catch (e) {
    $("files-status").innerHTML =
      `<span class="err">Upload failed: ${esc(e.message)}</span>`;
  }
}
$("file-input").onchange = (e) => {
  upload([...e.target.files]);
  e.target.value = "";
};
$("folder-btn").onclick = () => $("folder-input").click();
$("files-clear").onclick = () => {
  delete S.files;
  delete S.model;
  saveS();
  $("review-panel").classList.add("hidden");
  FILES = [];
  fillFileSelects();
  $("files-out").innerHTML = "";
  $("run-out").innerHTML = "";
  $("run-status").textContent = "";
  $("files-status").textContent = "No files.";
  ticks();
};
$("folder-input").onchange = (e) => {
  upload([...e.target.files]);
  e.target.value = "";
};
const drop = $("drop");
drop.addEventListener("dragover", (e) => {
  e.preventDefault();
  drop.classList.add("over");
});
drop.addEventListener("dragleave", () => drop.classList.remove("over"));
drop.addEventListener("drop", (e) => {
  e.preventDefault();
  drop.classList.remove("over");
  upload([...e.dataTransfer.files]);
});

const demoButtons = [...document.querySelectorAll('[data-view="start"] button[data-study]')];
async function loadDemo(selected) {
  const study = selected.dataset.study;
  const startView = location.hash;
  const startFiles = S.files;
  demoButtons.forEach((button) => {
    button.disabled = true;
  });
  $("demo-status").textContent =
    selected.dataset.modelSize
      ? `Loading ${selected.textContent.trim()}. The first load downloads a ${selected.dataset.modelSize} model.`
      : `Loading ${selected.textContent.trim()}…`;
  try {
    const [r, cfg] = await Promise.all([
      api(`/api/demo/load?study=${study}`, { method: "POST" }),
      api(`/api/demo/config?study=${study}`),
    ]);
    await loadModels();
    if (location.hash !== startView || S.files !== startFiles) {
      $("demo-status").textContent = "";
      return;
    }
    showFiles({ ...r, demo: study });
    setConfig(cfg);
    showProblems();
    $("files-status").textContent += " Demo files loaded.";
    $("demo-status").textContent = "";
    $("run-status").textContent =
      "Demo files and settings loaded. Press Find tokens and variants.";
    location.hash = "#run";
    drawRunSummary();
  } catch (e) {
    $("demo-status").innerHTML =
      `<span class="err">Demo failed: ${esc(e.message)}</span>`;
  } finally {
    demoButtons.forEach((button) => {
      button.disabled = false;
    });
  }
}
demoButtons.forEach((button) => {
  button.onclick = () => loadDemo(button);
});

// ---- settings form <-> config ----
// List boxes: comma or newline separates; \, is a literal comma, \\ a literal backslash.
function wordList(s) {
  const out = [];
  let cur = "";
  for (let i = 0; i < s.length; i++) {
    const ch = s[i];
    if (ch === "\\" && (s[i + 1] === "," || s[i + 1] === "\\")) cur += s[++i];
    else if (ch === "," || ch === "\n") {
      out.push(cur);
      cur = "";
    } else cur += ch;
  }
  out.push(cur);
  return out.map((x) => x.trim()).filter(Boolean);
}
const wordEscape = (w) => w.replace(/\\/g, "\\\\").replace(/,/g, "\\,");
const joinList = (list, sep = ", ") => (list || []).map(wordEscape).join(sep);
const arrows = (s) =>
  s
    .split("\n")
    .map((l) => l.split("=>"))
    .filter((p) => p.length === 2 && p[0].trim())
    .map((p) => [p[0].trim(), p[1].trim()]);
const radio = (name) =>
  document.querySelector(`input[name="${name}"]:checked`).value;
const setRadio = (name, v) => {
  const r = document.querySelector(`input[name="${name}"][value="${v}"]`);
  if (r) r.checked = true;
};
function getConfig() {
  const groups = {};
  for (const [vs, g] of arrows($("c-groups").value))
    for (const v of wordList(vs)) groups[v] = g;
  const config = {
    language: $("c-language").value,
    parser: {
      pos: $("c-parser-pos").checked,
      depparse: $("c-parser-pos").checked && $("c-parser-depparse").checked,
      from_file: $("c-parser-from-file").checked,
    },
    slots: {
      mode: radio("c-mode"),
      upos: [...$("c-upos").querySelectorAll("input:checked")].map(
        (i) => i.value,
      ),
      lemmas: wordList($("c-lemmas").value),
      pattern: $("c-pattern").value.trim(),
      exclude: wordList($("c-exclude").value),
      deprel: wordList($("c-deprel").value),
      exclude_deprel: wordList($("c-nodeprel").value),
      feats: wordList($("c-feats").value),
      head_upos: wordList($("c-headupos").value).map((x) => x.toUpperCase()),
      head_deprel: wordList($("c-headdeprel").value),
      head_feats: wordList($("c-headfeats").value),
      has_dependent: wordList($("c-hasdep").value),
      zero: Object.fromEntries(
        [
          ["deprel", wordList($("c-zero-deprel").value)],
          ["lemmas", wordList($("c-zero-lemmas").value)],
          ["has_dependent", wordList($("c-zero-hasdep").value)],
        ].filter((x) => x[1].length),
      ),
    },
    paragraphs: $("c-paragraphs").value,
    speaker_prefix: $("c-speaker-prefix").checked,
    variants: {
      source: radio("c-source"),
      model: $("c-model").value,
      labels: [...$("c-labels").querySelectorAll("input:checked")].map(
        (i) => i.value,
      ),
      words: wordList($("c-words").value),
      before: +$("c-before").value || 0,
      side: $("c-side").value,
      scope: $("c-scope").value,
      on_slot: $("c-onslot").checked,
      value: radio("c-value"),
      slot_forms: arrows($("c-slotforms").value),
      zero: $("c-zero").value.trim() || "zero",
      slot_names: arrows($("c-slotnames").value),
      groups,
      group_default: $("c-groupdef").value.trim() || "other",
      fold_accents: $("c-fold").checked,
    },
    metadata: { file: $("c-meta").value, key: $("c-key").value },
  };
  return config;
}
let pendingCfg = null,
  LANGS = null,
  LANG_NAMES = {};
const langName = (code) =>
  LANG_NAMES[code] ||
  (() => {
    try {
      return new Intl.DisplayNames(["en"], { type: "language" }).of(code);
    } catch {
      return code;
    }
  })();
function pickLanguage(want) {
  const sel = $("c-language");
  $("lang-status").textContent = "";
  if (!LANGS || !LANGS.length || LANGS.includes(want)) {
    ensureOption(sel, want, `${want} (not installed)`);
    if (want) sel.value = want;
    return;
  }
  sel.value = LANGS[0];
  // built-in default language is a placeholder, not the user's choice
  if (want && want !== DEFAULT?.language)
    $("lang-status").innerHTML =
      `<span class="warn">Settings asked for "${esc(want)}", which is not installed here; using ${esc(LANGS[0])}. To get it, open More options below, type the language name, and press Download parser.</span>`;
}
function setConfig(cfg) {
  const d = JSON.parse(JSON.stringify(DEFAULT || {}));
  for (const [k, v] of Object.entries(cfg || {}))
    d[k] =
      v && typeof v === "object" && !Array.isArray(v)
        ? { ...(d[k] || {}), ...v }
        : v;
  pendingCfg = d;
  pickLanguage(d.language);
  $("c-parser-pos").checked = d.parser?.pos !== false;
  $("c-parser-depparse").checked = d.parser?.depparse !== false;
  $("c-parser-from-file").checked = !!d.parser?.from_file;
  parserStagesShown();
  setRadio("c-mode", d.slots.mode || "words");
  $("c-upos")
    .querySelectorAll("input")
    .forEach((i) => (i.checked = (d.slots.upos || []).includes(i.value)));
  $("c-feats").value = joinList(d.slots.feats);
  $("c-hasdep").value = joinList(d.slots.has_dependent);
  const zero = d.slots.zero || {};
  $("c-zero-deprel").value = joinList(zero.deprel);
  $("c-zero-lemmas").value = joinList(zero.lemmas);
  $("c-zero-hasdep").value = joinList(zero.has_dependent);
  $("c-headupos").value = joinList(d.slots.head_upos);
  $("c-headdeprel").value = joinList(d.slots.head_deprel);
  $("c-headfeats").value = joinList(d.slots.head_feats);
  $("c-lemmas").value = joinList(d.slots.lemmas, "\n");
  $("c-exclude").value = joinList(d.slots.exclude);
  $("c-pattern").value = d.slots.pattern || "";
  $("c-deprel").value = joinList(d.slots.deprel);
  syncRels();
  $("c-nodeprel").value = joinList(d.slots.exclude_deprel);
  $("c-paragraphs").value = d.paragraphs || "auto";
  $("c-speaker-prefix").checked = !!d.speaker_prefix;
  const v = d.variants;
  setRadio("c-source", v.source);
  fillModels(v.model, v.labels);
  $("c-words").value =
    typeof v.words === "string"
      ? v.words
      : joinList(v.words, "\n");
  $("c-before").value = v.before ?? 3;
  $("c-side").value = v.side || "before";
  $("c-scope").value = v.scope || "window";
  $("c-slotforms").value = (v.slot_forms || [])
    .map((p) => `${p[0]} => ${p[1]}`)
    .join("\n");
  $("c-onslot").checked = v.on_slot !== false;
  setRadio("c-value", v.value || "text");
  $("c-zero").value = v.zero || "zero";
  $("c-slotnames").value = (v.slot_names || [])
    .map((p) => `${p[0]} => ${p[1]}`)
    .join("\n");
  const byGroup = {};
  for (const [w, g] of Object.entries(v.groups || {}))
    (byGroup[g] ||= []).push(w);
  $("c-groups").value = Object.entries(byGroup)
    .map(([g, ws]) => `${joinList(ws)} => ${g}`)
    .join("\n");
  $("c-groupdef").value = v.group_default || "other";
  $("c-fold").checked = !!v.fold_accents;
  fillFileSelects();
  sourceShown();
  modeShown();
  openFilled();
  saveCfg();
  fitBoxes();
}
// Collapsed groups open when loaded settings use them, so nothing active stays out of sight.
function openFilled() {
  const c = getConfig(),
    s = c.slots,
    v = c.variants;
  $("c-feats").closest("details").open = [
    s.deprel,
    s.feats,
    s.has_dependent,
    s.head_upos,
    s.head_deprel,
    s.head_feats,
  ].some((x) => x.length);
  $("zero-rules").open = Object.keys(s.zero || {}).length > 0;
  $("detail-settings").open =
    v.zero !== "zero" ||
    v.value !== "text" ||
    v.fold_accents ||
    v.slot_names.length > 0;
}
// Grows What to find boxes to their text; hidden boxes measure 0, so refit on show and toggle.
function fitBox(el) {
  if (!el.offsetParent) return;
  if (el.tagName === "TEXTAREA") {
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight + el.offsetHeight - el.clientHeight}px`;
  } else if (el.type === "text" && !el.classList.contains("w-full")) {
    el.style.width = `${Math.max(7, el.value.length + 2)}ch`;
  }
}
function fitBoxes() {
  $("find-view").querySelectorAll("textarea, input[type=text]").forEach(fitBox);
}
$("find-view").addEventListener("input", (e) => fitBox(e.target));
$("find-view").addEventListener("toggle", fitBoxes, true);
const saveCfg = () =>
  localStorage.setItem(KEY + "config", JSON.stringify(getConfig()));
function parserStagesShown() {
  const dependency = $("c-parser-depparse");
  dependency.disabled = !$("c-parser-pos").checked;
  if (dependency.disabled) dependency.checked = false;
}
function ensureOption(sel, value, label) {
  if (value && ![...sel.options].some((o) => o.value === value))
    sel.append(new Option(label || value, value));
}
function sourceShown() {
  const m = radio("c-source") === "model";
  $("src-model").classList.toggle("hidden", !m);
  $("src-words").classList.toggle("hidden", m);
  modeShown();
  modelWarn();
}
function modeShown() {
  const byVariant = radio("c-mode") === "variants";
  // the window only matters in variant mode when zero tokens look for a nearby variant
  const zeroRules = ["c-zero-deprel", "c-zero-lemmas", "c-zero-hasdep"].some(
    (id) => $(id).value.trim(),
  );
  const hide = (id, off) => $(id).classList.toggle("hidden", off);
  hide("window-settings", byVariant && !zeroRules);
  hide("form-rules", byVariant);
  hide(
    "value-label",
    radio("c-source") !== "model" && radio("c-value") !== "label",
  );
  $("zero-rules").classList.toggle("hidden", !byVariant);
  $("slot-rules-lbl").textContent = byVariant
    ? "Keep only variants on words like these"
    : "Which words are eligible";
  const pos = $("c-upos-lbl");
  pos.dataset.note = byVariant
    ? "Optional. A variant match counts only if one of its words passes these rules."
    : "A word matches if it has any checked part of speech. None checked means every part of speech.";
  if (tipFor === pos) hideTip();
}
// a model trained on one language tags another one badly, and it says so nowhere else
function modelWarn() {
  const m = MODELS.find((x) => x.name === $("c-model").value),
    lang = $("c-language").value;
  $("c-model-warn").textContent =
    radio("c-source") === "model" &&
    m &&
    m.language &&
    lang &&
    m.language !== lang
      ? `This model was trained on ${langName(m.language)} texts; the parser language is ${langName(lang)}. It will mark little or nothing. Use a word list, or train a model on your own texts on the Models tab.`
      : "";
}
// Field-level checks shown next to the field; Run still validates server-side.
function configProblems(c) {
  const out = {};
  const s = c.slots,
    v = c.variants;
  const words = v.source === "words";
  if (words && !v.words.length && !(s.mode === "words" && v.slot_forms.length))
    out["c-words"] =
      s.mode === "variants"
        ? "List at least one variant. Each match becomes a token."
        : "List at least one variant, or add word form rules.";
  if (s.pattern) {
    try {
      new RegExp(s.pattern);
    } catch {
      out["c-pattern"] = "This pattern is not valid.";
    }
  }
  for (const id of ["c-feats", "c-headfeats"]) {
    const bad = wordList($(id).value).filter(
      (f) => !/^[A-Za-z]+(\[\w+\])?=\w+$/.test(f),
    );
    if (bad.length) out[id] = `Write features as Name=Value, not ${bad[0]}.`;
  }
  if (
    s.mode === "words" &&
    !s.upos.length &&
    !s.lemmas.length &&
    !s.pattern &&
    !s.deprel.length &&
    !s.feats.length &&
    !s.has_dependent.length &&
    !s.head_upos.length &&
    !s.head_deprel.length &&
    !s.head_feats.length
  )
    out["c-lemmas"] =
      "Choose at least one token rule: a part of speech, lemmas, or a relation.";
  if (
    s.mode === "words" &&
    words &&
    !v.on_slot &&
    v.scope === "window" &&
    !v.before &&
    v.words.length
  )
    out["c-before"] = "Window is 0 words, so listed variants are never found.";
  if (!c.parser.depparse) {
    const dep =
      s.deprel.length ||
      s.has_dependent.length ||
      s.head_upos.length ||
      s.head_deprel.length ||
      v.scope !== "window" ||
      !!(s.zero?.deprel || s.zero?.has_dependent);
    if (dep)
      out["c-deprel"] =
        "Relation rules need dependency parsing. Turn it on under Parser stages.";
  }
  if (!c.parser.pos && (s.upos.length || s.lemmas.length || s.feats.length))
    out["c-lemmas"] =
      "Part of speech, lemma, and feature rules need tagging. Turn it on under Parser stages.";
  return out;
}
function showProblems() {
  const probs = configProblems(getConfig());
  document.querySelectorAll("[data-err-for]").forEach((e) => e.remove());
  for (const [id, msg] of Object.entries(probs)) {
    const field = $(id);
    const p = mk("p", "warn text-xs mt-1", esc(msg));
    p.dataset.errFor = id;
    p.setAttribute("role", "status");
    (field.closest("label") || field).after(p);
    const group = field.closest("details");
    if (group) group.open = true;
  }
  return probs;
}
function fillModels(want, labels) {
  const sel = $("c-model");
  const cur = want ?? sel.value;
  sel.innerHTML = "";
  for (const m of MODELS)
    if (m.labels.some((l) => l !== "O"))
      sel.append(new Option(`${m.name}, ${m.mb} MB`, m.name));
  if (!sel.options.length)
    sel.append(new Option("no models yet: add one in the Models tab", ""));
  if (cur && [...sel.options].some((o) => o.value === cur)) sel.value = cur;
  fillLabels(labels);
  modeShown();
  modelWarn();
  const m = MODELS.find((x) => x.name === sel.value);
  const tags = m ? m.labels.filter((l) => l !== "O") : [];
  const bio = tags.some((l) => l.startsWith("B-"))
    ? " B- marks the first word of a span, I- the next words."
    : "";
  $("c-model-desc").textContent = m
    ? m.description || `Labels: ${tags.join(", ")}.${bio}`
    : "";
}
function fillLabels(want) {
  const m = MODELS.find((x) => x.name === $("c-model").value);
  const kinds = [
    ...new Set(
      (m ? m.labels : [])
        .filter((l) => l !== "O")
        .map((l) => l.replace(/^[BIES]-/, "")),
    ),
  ];
  const keep =
    want ??
    [...$("c-labels").querySelectorAll("input:checked")].map((i) => i.value);
  $("c-labels").innerHTML =
    kinds
      .map(
        (k) =>
          `<label><input type="checkbox" value="${esc(k)}" ${!keep.length || keep.includes(k) ? "checked" : ""}> ${esc(k)}</label>`,
      )
      .join("") || `<span class="hint">none</span>`;
}
async function fillKeys() {
  const sel = $("c-key"),
    f = $("c-meta").value;
  const want = pendingCfg?.metadata?.key || sel.value;
  sel.innerHTML = "";
  $("c-keyinfo").textContent = "";
  if (!f || !S.files) {
    sel.append(new Option("-", ""));
    return;
  }
  try {
    const r = await api(
      `/api/files/${S.files.files}/columns?name=${encodeURIComponent(f)}&state=${S.files.state}`,
    );
    const m = r.matches || {},
      cols = r.columns;
    for (const c of cols)
      sel.append(new Option(m[c] ? `${c} (${m[c]} ids match)` : c, c));
    const best = cols.reduce(
      (a, c) => ((m[c] || 0) > (m[a] || 0) ? c : a),
      cols[0],
    );
    sel.value = cols.includes(want) && (m[want] || !m[best]) ? want : best;
    const showKey = () => {
      const n = m[sel.value] || 0;
      $("c-keyinfo").innerHTML =
        r.documents == null
          ? ""
          : n === r.documents
            ? `All ${n} documents found in the sheet.`
            : `<span class="warn">${n} of ${r.documents} documents found in this column. Ids must equal file names without extension.</span>`;
    };
    sel.onchange = showKey;
    showKey();
  } catch (e) {
    sel.append(new Option(want || "first column", want || ""));
  }
}
function fillFileSelects() {
  const cfg = pendingCfg || getConfig();
  const tables = FILES.filter((f) => /\.(csv|tsv|xlsx|xls)$/i.test(f));
  const fill = (sel, opts, want, none) => {
    sel.innerHTML = "";
    sel.append(new Option(none, ""));
    for (const o of opts) sel.append(new Option(o, o));
    sel.value = opts.includes(want) ? want : "";
  };
  // one sheet and nothing chosen: assume it is the metadata sheet
  fill(
    $("c-meta"),
    tables,
    cfg.metadata?.file || (tables.length === 1 ? tables[0] : ""),
    "none",
  );
  fillKeys().then(() => {
    if (S.files) saveCfg();
  });
}
function buildForm() {
  $("c-upos").innerHTML = pickHtml(UPOS);
  $("c-rels").innerHTML = pickHtml(RELS);
  document.querySelectorAll('input[name="c-source"]').forEach(
    (r) =>
      (r.onchange = () => {
        sourceShown();
        saveCfg();
      }),
  );
  document.querySelectorAll('input[name="c-mode"]').forEach(
    (r) =>
      (r.onchange = () => {
        modeShown();
        saveCfg();
      }),
  );
  $("c-rels").addEventListener("change", (e) => {
    const cur = wordList($("c-deprel").value),
      r = e.target.value;
    $("c-deprel").value = joinList(
      e.target.checked ? [...new Set([...cur, r])] : cur.filter((x) => x !== r),
    );
  });
  $("c-deprel").addEventListener("input", syncRels);
  $("c-language").addEventListener("change", modelWarn);
  $("zero-rules").addEventListener("input", modeShown);
  $("c-parser-pos").addEventListener("change", parserStagesShown);
  $("files-settings").addEventListener("change", () => {
    pendingCfg = null;
    saveCfg();
  });
  $("files-settings").addEventListener("input", saveCfg);
  $("c-model").onchange = () => {
    fillModels($("c-model").value, []);
    saveCfg();
  };
  $("c-meta").onchange = () => {
    pendingCfg = null;
    fillKeys().then(saveCfg);
  };
  $("cfg-form").addEventListener("change", () => {
    pendingCfg = null;
    saveCfg();
    showProblems();
  });
  $("cfg-form").addEventListener("input", () => {
    saveCfg();
    clearTimeout(showProblems.t);
    showProblems.t = setTimeout(showProblems, 400);
  });
  $("find-preview").onclick = () => {
    location.hash = "#run";
    $("preview-btn").click();
  };
  $("cfg-save").onclick = () =>
    download(
      "settings.json",
      JSON.stringify(getConfig(), null, 2),
      "application/json",
    );
  $("cfg-load").onclick = () => $("cfg-file").click();
  $("cfg-file").onchange = async (e) => {
    const f = e.target.files[0];
    e.target.value = "";
    if (!f) return;
    try {
      setConfig(JSON.parse(await f.text()));
    } catch (err) {
      alert(`Not a settings file: ${err.message}`);
    }
  };
  $("cfg-reset").onclick = () => {
    if (confirm("Reset all settings?")) setConfig({});
  };
  $("lang-add").onclick = async () => {
    const typed = $("lang-code").value.trim(),
      low = typed.toLowerCase();
    const code =
      Object.keys(LANG_NAMES).find(
        (k) => k === low || LANG_NAMES[k].toLowerCase() === low,
      ) || low;
    if (!code) return;
    $("lang-status").textContent = `Downloading ${code} (may take a minute)`;
    try {
      await post(`/api/languages/${encodeURIComponent(code)}`, {});
      await loadLanguages(code);
      $("lang-status").textContent = `${code} ready`;
      saveCfg();
    } catch (e) {
      $("lang-status").innerHTML = `<span class="err">${esc(e.message)}</span>`;
    }
  };
}
async function loadLanguages(pick) {
  const sel = $("c-language"),
    cur = pick || sel.value || pendingCfg?.language;
  const { installed, names } = await api("/api/languages");
  sel.innerHTML = "";
  LANGS = installed;
  LANG_NAMES = names || {};
  for (const l of installed) sel.append(new Option(`${langName(l)} (${l})`, l));
  $("lang-list").innerHTML = Object.keys(LANG_NAMES)
    .filter((k) => !installed.includes(k))
    .sort((a, b) => langName(a).localeCompare(langName(b)))
    .map((k) => `<option value="${esc(langName(k))}">${esc(k)}</option>`)
    .join("");
  pickLanguage(cur);
}

// ---- run ----
function stat(n, label) {
  return `<div class="stat"><b>${esc(n)}</b><span>${esc(label)}</span></div>`;
}
function showRun(r) {
  const out = $("run-out");
  out.innerHTML = "";
  const rep = r.report,
    pct = rep.slots ? ((100 * rep.applied) / rep.slots).toFixed(1) : "0";
  let html =
    stat(rep.documents, "documents") +
    stat(rep.slots, "tokens") +
    stat(`${rep.applied} (${pct}%)`, "with a variant") +
    stat(`${r.seconds} s`, "run time") +
    (rep.device
      ? stat(rep.worker ? `${rep.device} (remote)` : rep.device, "device")
      : "");
  out.append(mk("div", "flex flex-wrap gap-3", html));
  if (!rep.slots)
    out.append(
      mk(
        "p",
        "warn text-xs",
        `No tokens found. Check that the parser language, ${esc($("c-language").value)}, is the language of the texts. Check the token rules on What to find. Lemmas are dictionary forms as the parser writes them; the lemma column of a small run shows them.`,
      ),
    );
  else if (S.files?.chars > 2000 * rep.slots)
    out.append(
      mk(
        "p",
        "warn text-xs",
        `Very few tokens: ${rep.slots} in ${Math.round(S.files.chars / 1000)}k characters. If that is unexpected, check that Parser language (${esc($("c-language").value)}) is the language of the texts.`,
      ),
    );
  if (rep.slots && !rep.applied)
    out.append(
      mk(
        "p",
        "warn text-xs",
        "No token has an overt variant. Check the variant word list or the model labels, and the number of words before the token.",
      ),
    );
  if (rep.dropped_variant_words)
    out.append(
      mk(
        "p",
        "warn text-xs",
        `${rep.dropped_variant_words} words passed the token rules but are themselves variant words, so they were not counted as tokens. To count them, list their lemmas explicitly or set the look-up window to 0.`,
      ),
    );
  if (rep.ungrouped)
    out.append(
      mk(
        "p",
        "warn text-xs",
        `Variants with no group, put in "${esc($("c-groupdef").value || "other")}": ${esc(
          Object.entries(rep.ungrouped)
            .map(([k, n]) => `${k} (${n})`)
            .join(", "),
        )}. Add them under More variant options to group them.`,
      ),
    );
  if (rep.metadata_missing)
    out.append(
      mk(
        "p",
        "warn text-xs",
        `No speaker sheet row for: ${esc(rep.metadata_missing.join(", "))}. Check the document id column.`,
      ),
    );
  const links = mk("div", "flex flex-wrap gap-2 items-center");
  links.innerHTML =
    Object.keys(r.frames)
      .map(
        (n) =>
          `<a class="btn-2" href="/api/states/${r.state}/${n === "slots" ? "tokens" : n}.csv" download>Download ${n === "slots" ? "full tokens table" : "disagreements"} (.csv)</a>`,
      )
      .join("") + `<a class="btn-1" href="#analysis">Next: Analysis</a>`;
  out.append(links);
}
function showPreview(r) {
  const out = $("run-out"),
    rep = r.report,
    L = r.lines,
    ix = (n) => L.columns.indexOf(n);
  out.innerHTML = "";
  const zero = $("c-zero")?.value || "zero",
    vi = ix("variant");
  const withV = L.data.filter((x) => x[vi] !== zero).length;
  out.append(
    mk(
      "p",
      "text-xs",
      `Preview: ${L.shape[0]} tokens in the first ${rep.preview_sentences} sentences of ${rep.preview_documents} of ${rep.documents} documents (${r.seconds} s); ${withV} have a variant. Nothing was saved. Fix the settings in <a class="underline" href="#find">step 2</a> if these tokens or variants look wrong, then preview again or run all.`,
    ),
  );
  if (!L.shape[0]) {
    out.append(
      mk(
        "p",
        "warn text-xs",
        `No tokens in the first ${rep.preview_sentences} sentences. Check the language in Files and the token rules in What to find.`,
      ),
    );
    return;
  }
  const rest = L.columns.filter(
    (c) => !["left", "slot", "right", "variant"].includes(c),
  );
  const body = L.data
    .map(
      (x) =>
        `<tr><td class="kl"><span>${esc((x[ix("left")] || "").slice(-80))}</span></td><td class="ks">${esc(x[ix("slot")])}</td><td>${esc((x[ix("right")] || "").slice(0, 80))}</td><td>${esc(x[vi])}</td>${rest.map((c) => `<td>${esc(x[ix(c)] ?? "")}</td>`).join("")}</tr>`,
    )
    .join("");
  const box = mk("div", "overflow-x-auto");
  box.id = "preview-kwic";
  box.innerHTML = `<table><thead><tr><th>before</th><th>token</th><th>after</th><th>variant</th>${rest.map((c) => `<th>${esc(colName(c))}</th>`).join("")}</tr></thead><tbody>${body}</tbody></table>`;
  out.append(box);
}
// ---- where to run: device choice and optional remote worker; token kept per tab only ----
const WHERE = {
  get() {
    const w = JSON.parse(localStorage.getItem(KEY + "where") || "{}");
    return {
      device: w.on ? "remote" : w.device || "auto",
      url: w.url || "",
      token: sessionStorage.getItem(KEY + "wtoken") || "",
    };
  },
  save() {
    localStorage.setItem(
      KEY + "where",
      JSON.stringify({
        device: $("run-device").value,
        url: $("rw-url").value.trim(),
      }),
    );
    sessionStorage.setItem(KEY + "wtoken", $("rw-token").value.trim());
    whereShow();
  },
};
function whereBody() {
  const w = WHERE.get();
  return {
    // worker resolves its own device; a CPU Colab machine is allowed
    device: w.device === "remote" ? "auto" : w.device,
    ...(w.device === "remote" && w.url
      ? { remote: { url: w.url, token: w.token } }
      : {}),
  };
}
function whereShow() {
  const w = WHERE.get();
  const on = w.device === "remote";
  $("rw-box").classList.toggle("hidden", !on);
  const dev = { auto: "auto device", cpu: "CPU", gpu: "GPU" }[w.device];
  $("where-now").textContent = on
    ? w.url
      ? "remote worker"
      : "remote worker, not connected"
    : `this computer, ${dev}`;
}
(function whereInit() {
  const w = WHERE.get();
  $("run-device").value = w.device;
  $("rw-url").value = w.url;
  $("rw-token").value = w.token;
  ["run-device", "rw-url", "rw-token"].forEach(
    (id) => ($(id).onchange = WHERE.save),
  );
  whereShow();
  api("/api/device")
    .then(
      (d) =>
        ($("dev-info").textContent = d.gpu
          ? `This server has a GPU: ${d.name}`
          : "This server has no GPU."),
    )
    .catch(() => {});
  $("rw-test").onclick = async () => {
    WHERE.save();
    const w = WHERE.get();
    $("rw-status").textContent = "Testing";
    try {
      const h = await post("/api/worker/test", { url: w.url, token: w.token });
      $("rw-status").textContent = h.gpu
        ? `Connected. GPU: ${h.name}`
        : "Connected. Worker has no GPU.";
    } catch (e) {
      $("rw-status").innerHTML = `<span class="err">${esc(e.message)}</span>`;
    }
  };
})();
// ---- Colab worker through the server's Colab CLI: sign in with a pasted code, then start/stop ----
const COLAB = {
  timer: null,
  show(st) {
    const w = st.worker || {};
    $("cl-login").textContent = st.signed_in
      ? "Sign in again"
      : "Sign in to Google";
    $("cl-who").textContent = !st.cli
      ? "Colab CLI missing on this server."
      : st.signed_in
        ? "Signed in."
        : "";
    $("cl-code-box").classList.toggle("hidden", !st.waiting_code);
    const busy = w.phase === "starting";
    $("cl-start").disabled = !st.signed_in || busy;
    $("cl-stop").classList.toggle(
      "hidden",
      !["starting", "ready"].includes(w.phase),
    );
    $("cl-status").innerHTML =
      w.phase === "error"
        ? `<span class="err">${esc(w.message)}</span>`
        : w.phase === "ready"
          ? `Worker ready. Machine: ${esc(w.gpu)}.`
          : esc(w.message || "") +
            (busy && w.left != null
              ? w.left > 0
                ? ` (${aboutTime(w.left)} left)`
                : " (taking longer than usual)"
              : "");
    if (w.phase === "ready" && w.url && $("rw-url").value !== w.url) {
      $("rw-url").value = w.url;
      $("rw-token").value = w.token;
      $("run-device").value = "remote";
      WHERE.save();
    }
    clearTimeout(this.timer);
    if (busy) this.timer = setTimeout(() => this.poll(), 3000);
  },
  async poll() {
    try {
      this.show(await api("/api/colab/status"));
    } catch (e) {
      $("cl-status").innerHTML = `<span class="err">${esc(e.message)}</span>`;
    }
  },
};
(function colabInit() {
  $("cl-login").onclick = async () => {
    // Open the tab inside the click so popup blockers allow it.
    const tab = window.open("about:blank", "_blank");
    $("cl-who").textContent = "Opening Google sign-in";
    try {
      const r = await post("/api/colab/login", {});
      if (tab) tab.location = r.url;
      else window.open(r.url, "_blank");
      $("cl-who").textContent =
        "Allow access in the new tab, then paste the code.";
      $("cl-code-box").classList.remove("hidden");
      $("cl-code").focus();
    } catch (e) {
      tab?.close();
      $("cl-who").innerHTML = `<span class="err">${esc(e.message)}</span>`;
    }
  };
  $("cl-code-send").onclick = async () => {
    $("cl-who").textContent = "Checking code";
    try {
      await post("/api/colab/code", { code: $("cl-code").value });
      $("cl-code").value = "";
    } catch (e) {
      $("cl-who").innerHTML = `<span class="err">${esc(e.message)}</span>`;
      return;
    }
    COLAB.poll();
  };
  // A false return from onkeydown cancels every non-Enter key, paste included.
  $("cl-code").addEventListener("keydown", (e) => {
    if (e.key === "Enter") $("cl-code-send").click();
  });
  $("cl-start").onclick = async () => {
    try {
      COLAB.show({
        cli: true,
        signed_in: true,
        worker: await post("/api/colab/start", { gpu: $("cl-gpu").value }),
      });
    } catch (e) {
      $("cl-status").innerHTML = `<span class="err">${esc(e.message)}</span>`;
    }
  };
  $("cl-stop").onclick = async () => {
    await post("/api/colab/stop", {}).catch(() => {});
    $("rw-url").value = "";
    $("rw-token").value = "";
    WHERE.save();
    COLAB.poll();
  };
  $("run-device").addEventListener(
    "change",
    () => $("run-device").value === "remote" && COLAB.poll(),
  );
  if (WHERE.get().device === "remote") COLAB.poll();
})();
// runJob posts settings to a tagger route with progress, Stop, and status; preview and full run share it
async function runJob(url, onDone) {
  if (!S.files) {
    $("run-status").innerHTML =
      `<span class="err">Add files first: <a class="underline" href="#files">step 1</a> (or choose a demo on Start).</span>`;
    return;
  }
  const lang = $("c-language").value;
  if (LANGS && !LANGS.includes(lang)) {
    $("run-status").innerHTML =
      `<span class="err">No parser for "${esc(lang)}" on this server. Pick an installed language or download it in <a class="underline" href="#files">Files</a>.</span>`;
    return;
  }
  const files = S.files;
  const btns = [$("run-btn"), $("preview-btn"), ...demoButtons];
  btns.forEach((b) => (b.disabled = true));
  const run = stoppable($("run-stop"));
  const bar = $("run-bar");
  bar.classList.remove("hidden");
  bar.firstElementChild.style.width = "0";
  $("run-status").textContent = "Loading parser and model";
  $("run-out").innerHTML = "";
  const t0 = Date.now();
  let running = true;
  const tick = setInterval(async () => {
    const p = await api(`/api/progress/${run.id}`).catch(() => ({}));
    if (!running) return;
    const s = Math.round((Date.now() - t0) / 1000);
    if (p.stage) {
      bar.firstElementChild.style.width = "100%";
      $("run-status").textContent = `${p.stage}, ${s} s`;
    } else if (p.total) {
      bar.firstElementChild.style.width = `${(100 * p.done) / p.total}%`;
      $("run-status").textContent =
        `Document ${Math.min(p.done + 1, p.total)} of ${p.total}, ${s} s`;
    } else $("run-status").textContent = `Loading parser and model, ${s} s`;
  }, 1000);
  try {
    onDone(
      await run.post(url, {
        state: files.state,
        config: getConfig(),
        ...whereBody(),
      }),
      files,
    );
  } catch (e) {
    $("run-status").innerHTML = isStop(e)
      ? "Stopped"
      : `<span class="err">${esc(e.message)}</span>`;
    if (S.files === files && /unknown state/.test(e.message)) {
      delete S.files;
      saveS();
    }
  } finally {
    running = false;
    clearInterval(tick);
    bar.classList.add("hidden");
    run.done();
    btns.forEach((b) => (b.disabled = false));
  }
}
$("run-btn").onclick = () =>
  runJob("/api/model/run", (r, files) => {
    S.model = {
      state: r.state,
      demo: files.demo || (files.files === S.demoFiles ? "english" : null),
    };
    saveS();
    ticks();
    AN.loaded = null;
    $("review-panel").open = false;
    loadReview(true);
    $("run-status").textContent = `Done in ${r.seconds} s.`;
    showRun(r);
  });
$("preview-btn").onclick = () =>
  runJob("/api/model/preview", (r) => {
    $("run-status").textContent = `Preview done in ${r.seconds} s.`;
    showPreview(r);
  });

// ---- token review: edits keyed by row of the model run's slots table ----
const RV = {
  loaded: null,
  base: null,
  edits: {},
  offset: 0,
  page: 50,
  data: null,
};
const rvCount = () => Object.keys(RV.edits).length;
function rvStatus(msg) {
  const n = rvCount(),
    saved = S.model?.state !== RV.base;
  $("rv-save").textContent = n ? `Save corrections (${n})` : "Save corrections";
  $("rv-status").textContent =
    msg ??
    (saved
      ? `Analysis uses the corrected table (${S.model.report?.slots ?? "?"} tokens).`
      : "Analysis uses the model output.") +
      (RV.dirty ? " Unsaved changes." : "");
}
async function loadReview(force) {
  $("review-panel").classList.toggle("hidden", !S.model);
  if (!S.model || (!force && RV.loaded === S.model.state)) return;
  RV.offset = 0;
  RV.dirty = false;
  await drawReview(true);
}
async function drawReview(fresh) {
  let r;
  try {
    r = await post("/api/review/rows", {
      state: S.model.state,
      offset: RV.offset,
      limit: RV.page,
      show: $("rv-show").value,
      q: $("rv-q").value,
      ...(fresh ? {} : { edits: RV.edits }),
    });
  } catch (e) {
    $("rv-status").innerHTML = `<span class="err">${esc(e.message)}</span>`;
    return;
  }
  if (fresh) {
    RV.edits = r.edits;
    RV.base = r.base;
    RV.loaded = S.model.state;
  }
  RV.data = r;
  $("rv-variants").innerHTML = r.variants
    .map((v) => `<option value="${esc(v)}">`)
    .join("");
  $("rv-page").textContent = r.matched
    ? `${r.offset + 1}-${r.offset + r.rows.length} of ${r.matched}` +
      (r.matched < r.total ? ` (of ${r.total} tokens)` : "")
    : "no tokens match";
  $("rv-prev").disabled = r.offset <= 0;
  $("rv-next").disabled = r.offset + r.rows.length >= r.matched;
  const body = r.rows
    .map((x) => {
      const e = RV.edits[x.row] || {},
        v = e.variant ?? x.variant;
      return (
        `<tr data-row="${x.row}" class="${e.exclude ? "opacity-40" : ""}"><td><input type="checkbox" class="rv-keep" ${e.exclude ? "" : "checked"} aria-label="keep token ${x.row + 1}"></td>` +
        `<td class="kl"><span>${esc(x.left.slice(-80))}</span></td><td class="ks">${esc(x.slot)}</td><td>${esc(x.right.slice(0, 80))}</td>` +
        `<td><input class="rv-var w-28${e.variant ? " font-semibold" : ""}" list="rv-variants" value="${esc(v)}" data-orig="${esc(x.variant)}" aria-label="variant of token ${x.row + 1}" ${e.exclude ? "disabled" : ""}></td>` +
        `<td>${esc(x.doc)}</td><td>${esc(x.lemma)}</td><td>${esc(x.part_of_speech)}</td></tr>`
      );
    })
    .join("");
  $("rv-table").innerHTML =
    `<table id="rv-grid"><thead><tr><th>keep</th><th>before</th><th>token</th><th>after</th><th>variant</th><th>document</th><th>lemma</th><th>part_of_speech</th></tr></thead><tbody>${body}</tbody></table>`;
  rvStatus();
}
$("rv-table").addEventListener("change", (e) => {
  const tr = e.target.closest("tr[data-row]");
  if (!tr) return;
  const row = tr.dataset.row,
    vi = tr.querySelector(".rv-var");
  if (e.target.classList.contains("rv-keep")) {
    if (e.target.checked) {
      delete RV.edits[row];
      vi.value = vi.dataset.orig;
      vi.classList.remove("font-semibold");
    } else RV.edits[row] = { exclude: true };
    vi.disabled = !e.target.checked;
    tr.classList.toggle("opacity-40", !e.target.checked);
  } else if (e.target === vi) {
    const v = vi.value.trim();
    if (!v || v === vi.dataset.orig) {
      delete RV.edits[row];
      vi.value = vi.dataset.orig;
    } else RV.edits[row] = { variant: v };
    vi.classList.toggle("font-semibold", !!RV.edits[row]);
  }
  RV.dirty = true;
  rvStatus();
});
$("rv-show").onchange = () => {
  RV.offset = 0;
  drawReview();
};
let rvT;
$("rv-q").oninput = () => {
  clearTimeout(rvT);
  rvT = setTimeout(() => {
    RV.offset = 0;
    drawReview();
  }, 300);
};
$("rv-prev").onclick = () => {
  RV.offset = Math.max(0, RV.offset - RV.page);
  drawReview();
};
$("rv-next").onclick = () => {
  RV.offset += RV.page;
  drawReview();
};
$("rv-save").onclick = async () => {
  if (!rvCount()) {
    rvStatus("No corrections yet: untick keep or change a variant first.");
    return;
  }
  try {
    const r = await post("/api/review/save", {
      state: RV.base,
      edits: RV.edits,
    });
    S.model = { state: r.state, report: r.report, demo: S.model.demo };
    saveS();
    RV.loaded = r.state;
    RV.dirty = false;
    AN.loaded = null;
    const rv = r.report.review;
    rvStatus(
      `Saved: ${rv.excluded} dropped, ${rv.changed} changed; ${r.report.slots} tokens, ${r.report.applied} with an overt variant. Analysis now uses the corrected table.`,
    );
  } catch (e) {
    $("rv-status").innerHTML = `<span class="err">${esc(e.message)}</span>`;
  }
};
$("rv-undo").onclick = () => {
  RV.edits = {};
  RV.dirty = false;
  if (S.model.state !== RV.base) {
    S.model = { state: RV.base, demo: S.model.demo };
    saveS();
    RV.loaded = RV.base;
    AN.loaded = null;
  }
  drawReview();
};

// ---- models registry ----
async function loadModels() {
  const box = $("models-out");
  try {
    MODELS = (await api("/api/models")).models;
    fillModels(pendingCfg?.variants?.model, pendingCfg?.variants?.labels);
    if (!MODELS.length) {
      box.innerHTML = `<p class="hint">No models yet.</p>`;
      return;
    }
    const t = mk("table");
    t.innerHTML =
      "<thead><tr><th>name</th><th>architecture</th><th>labels</th><th>MB</th><th>source</th><th></th></tr></thead>";
    const tb = mk("tbody");
    for (const m of MODELS) {
      const tr = mk("tr");
      tr.innerHTML = `<td>${esc(m.name)}</td><td>${esc(m.architecture || "")}</td><td>${esc(m.labels.join(" "))}</td><td>${m.mb}</td><td>${esc(m.repo_id || m.source || "bundled")}</td>
                        <td>${
                          !m.path
                            ? `<a class="chip" href="https://huggingface.co/${esc(m.repo_id)}">Model card</a>`
                            : `<a class="chip" href="/api/models/${encodeURIComponent(m.name)}/download" download>zip</a> <button class="chip" type="button" data-del="${esc(m.name)}">delete</button>`
                        }</td>`;
      tb.append(tr);
    }
    t.append(tb);
    box.innerHTML = "";
    box.append(t);
    box.querySelectorAll("[data-del]").forEach(
      (b) =>
        (b.onclick = async () => {
          if (!confirm(`Delete model ${b.dataset.del}?`)) return;
          try {
            await api(`/api/models/${encodeURIComponent(b.dataset.del)}`, {
              method: "DELETE",
            });
          } catch (e) {
            alert(e.message);
          }
          loadModels();
        }),
    );
  } catch (e) {
    box.innerHTML = `<pre class="err">${esc(e.message)}</pre>`;
  }
}
$("upload-form").onsubmit = async (e) => {
  e.preventDefault();
  const f = $("up-file").files[0];
  if (!f) return;
  const fd = new FormData();
  fd.append("file", f);
  fd.append("name", $("up-name").value.trim());
  $("up-status").textContent = "Uploading";
  try {
    const m = await api("/api/models/upload", {
      method: "POST",
      body: fd,
    });
    $("up-status").textContent = `Added ${m.name}`;
    e.target.reset();
  } catch (err) {
    $("up-status").textContent = err.message;
  }
  loadModels();
};
$("hf-form").onsubmit = async (e) => {
  e.preventDefault();
  const run = stoppable($("hf-stop"));
  $("hf-status").textContent = "Downloading";
  try {
    const m = await run.post("/api/models/import", {
      repo_id: $("hf-repo").value.trim(),
      name: $("hf-name").value.trim(),
    });
    $("hf-status").textContent = `Added ${m.name}`;
    e.target.reset();
  } catch (err) {
    $("hf-status").textContent = isStop(err) ? "Stopped" : err.message;
  } finally {
    run.done();
  }
  loadModels();
};

// ---- analysis ----
const AN = {
  loaded: null,
  loading: null,
  info: null,
  steps: [],
  kind: "summary",
  derive: [],
  filters: [],
};
const OUTCOME_LABEL = "Outcome";
const RATE_AXIS = "Y-axis · Percent with";
const DENOMINATOR_LABEL = "Denominator";
const TARGET_ZERO_LABEL = "Only tokens with this variant or zero";
const ALL_TOKENS_LABEL = "All tokens after filters";
const KINDS = [
  {
    kind: "rates",
    name: "Rate bar chart",
    outcomeAxis: "Percent with",
    params: [
      { key: "by0", label: "Category", type: "factor", required: true },
      {
        key: "by1",
        label: "Legend",
        note: "Optional.",
        type: "factor",
        optional: true,
      },
    ],
  },
  {
    kind: "collocates",
    term: "collocate",
    name: "Horizontal bar chart",
    outcomeAxis: "X-axis · Percent with",
    params: [
      {
        key: "column",
        label: "Y-axis · Word column",
        type: "factor",
        def: "lemma",
      },
      { key: "variants", label: "Top variants", type: "int", def: 6 },
      {
        key: "top",
        label: "Top words per variant",
        type: "int",
        def: 10,
      },
      {
        key: "min_slots",
        label: "Minimum tokens per word",
        type: "int",
        def: 5,
      },
    ],
  },
  {
    kind: "variants",
    name: "Stacked bar chart",
    xAxis: "Percent of variant tokens",
    allVariants: true,
    params: [
      {
        key: "by",
        label: "Y-axis",
        note: "Optional.",
        type: "factor",
        optional: true,
      },
      {
        key: "form_column",
        label: "Legend",
        type: "choice",
        options: [
          ["variant", "Variants"],
          ["variant_group", "Variant groups"],
        ],
      },
      {
        key: "speaker",
        label: "Speaker or document column",
        type: "factor",
        def: "document",
      },
      {
        key: "unit",
        label: "Count distinct",
        type: "choice",
        options: [
          ["document", "Documents"],
          ["speaker", "Speakers"],
        ],
      },
      { key: "top", label: "Top variants", type: "int", def: 7 },
    ],
  },
  {
    kind: "trend",
    term: "trend",
    name: "Line chart",
    outcomeAxis: RATE_AXIS,
    params: [
      { key: "x", label: "X-axis", type: "numeric", required: true },
      {
        key: "by",
        label: "Legend",
        note: "Optional.",
        type: "factor",
        optional: true,
      },
      { key: "width", label: "Bin width", type: "int", def: 10 },
    ],
  },
  {
    kind: "speakers",
    term: "speakers",
    name: "Dot plot",
    outcomeAxis: RATE_AXIS,
    params: [
      {
        key: "by",
        label: "X-axis",
        note: "Optional.",
        type: "factor",
        optional: true,
      },
      {
        key: "speaker",
        label: "Speaker column",
        type: "factor",
        def: "document",
      },
      {
        key: "min_slots",
        label: "Minimum tokens per speaker",
        type: "int",
        def: 10,
      },
    ],
  },
  {
    kind: "ca",
    term: "ca",
    name: "Correspondence map",
    allVariants: true,
    params: [
      { key: "by0", label: "Rows: factor", type: "factor", def: "document" },
      {
        key: "by1",
        label: "Combined with",
        note: "Optional.",
        type: "factor",
        optional: true,
      },
      { key: "top", label: "Top variants", type: "int", def: 8 },
    ],
  },
  {
    kind: "summary",
    term: "summary",
    name: "Count table",
    tableOnly: true,
    params: [],
  },
  {
    kind: "chisq",
    term: "chisq",
    name: "Chi-square results table",
    tableOnly: true,
    params: [
      { key: "factors", label: "Factors", type: "factors", term: "factor" },
      {
        key: "table",
        label: "Test",
        type: "choice",
        options: [
          ["applied", "outcome yes/no"],
          ["variants", "choice among variants"],
        ],
      },
    ],
  },
  {
    kind: "logit",
    term: "logit",
    name: "Odds ratio table",
    tableOnly: true,
    params: [
      { key: "factors", label: "Factors", type: "factors", term: "factor" },
      {
        key: "cluster",
        term: "cluster",
        label: "Speaker column",
        note: "Corrects for many tokens per speaker. None turns it off.",
        type: "factor",
        def: "document",
        optional: true,
      },
    ],
  },
];
function factorNames(numericOnly) {
  const base = (AN.info?.factors || [])
    .filter((f) => !numericOnly || f.numeric)
    .map((f) => f.name);
  const derived = numericOnly
    ? []
    : AN.derive.map((d) => d.name).filter(Boolean);
  return [...new Set([...derived, ...base])];
}
async function loadAnalysis() {
  const has = !!S.model;
  $("an-empty").classList.toggle("hidden", has);
  $("an-main").classList.toggle("hidden", !has);
  if (!has || AN.loaded === S.model.state || AN.loading === S.model.state)
    return;
  const state = (AN.loading = S.model.state);
  // Old header and steps would match the next run's checks while the new state loads.
  $("an-info").textContent = "Loading tokens…";
  $("a-steps").replaceChildren();
  AN.steps = [];
  $("a-runall").disabled = true;
  $("a-suggest-status").textContent = "";
  let info;
  try {
    info = await api(`/api/analysis/factors?state=${state}`);
  } catch (e) {
    if (AN.loading !== state) return;
    AN.loading = null;
    $("an-empty").innerHTML =
      `Results expired on the server (${esc(e.message)}). Run the model again.`;
    $("an-empty").classList.remove("hidden");
    $("an-main").classList.add("hidden");
    delete S.model;
    saveS();
    return;
  }
  if (AN.loading !== state) return;
  AN.loading = null;
  AN.loaded = state;
  AN.info = info;
  const i = info;
  $("an-info").textContent =
    `${i.slots} tokens, ${i.report?.applied ?? "?"} with an overt variant, ${i.report?.documents ?? "?"} documents` +
    "." +
    (i.report?.review
      ? ` Corrected by hand: ${i.report.review.excluded} tokens dropped, ${i.report.review.changed} variants changed on the Run tab.`
      : "");
  $("an-csv").href = `/api/states/${S.model.state}/tokens.csv`;
  const o = $("a-outcome");
  o.replaceChildren(new Option(anyOutcome(i.zero), "__any__"));
  for (const variant of i.variants) o.append(new Option(variant, variant));
  if (i.variant_groups?.length) {
    const groups = mk("optgroup");
    groups.label = "Variant groups";
    o.append(groups);
    for (const group of i.variant_groups) {
      let value = `variant_group:${group}`;
      while ([...o.options].some((option) => option.value === value))
        value += "_";
      const option = new Option(group, value);
      option.dataset.group = group;
      groups.append(option);
    }
  }
  loadSuggestions();
  $("a-denom").value = "";
  AN.previousOutcome = "__any__";
  AN.filters = [];
  AN.derive = [];
  drawFilters();
  drawDerive();
  drawKinds();
}
function anyOutcome(zero) {
  return `Any variant except ${zero}`;
}
function selectedOutcome() {
  return KINDS.find((k) => k.kind === AN.kind).allVariants
    ? "__any__"
    : $("a-outcome").value;
}
$("a-outcome-label").textContent = OUTCOME_LABEL;
$("a-denom-label").textContent = DENOMINATOR_LABEL;
$("a-denom").append(
  new Option(ALL_TOKENS_LABEL, ""),
  new Option(TARGET_ZERO_LABEL, "target_zero"),
);
function optsSummary() {
  const o = $("a-outcome"),
    nf = AN.filters.filter((f) => f.column && f.values.length).length,
    nd = AN.derive.filter((d) => d.column && d.name).length;
  const fixed = KINDS.find((k) => k.kind === AN.kind).allVariants;
  const shown = o.value;
  if (fixed && !o.disabled) AN.previousOutcome = shown;
  if (!fixed && o.disabled && AN.previousOutcome != null) {
    o.value = AN.previousOutcome;
    if (!o.value) o.value = "__any__";
  }
  if (fixed && o.options.length) o.value = "__any__";
  o.disabled = !!fixed;
  const denom = $("a-denom");
  denom.disabled = selectedOutcome() === "__any__";
  if (denom.disabled) denom.value = "";
  $("a-opts-sum").textContent = [
    fixed || KINDS.find((k) => k.kind === AN.kind).outcomeAxis
      ? ""
      : o.selectedOptions[0]?.text,
    denom.value ? TARGET_ZERO_LABEL : "",
    nf ? `${nf} filter${nf > 1 ? "s" : ""}` : "no filters",
    nd ? `${nd} new column${nd > 1 ? "s" : ""}` : "no new columns",
  ]
    .filter(Boolean)
    .join(", ");
}
$("a-opts").addEventListener("change", optsSummary);
$("a-outcome").addEventListener("change", optsSummary);
$("a-opts").addEventListener("input", optsSummary);
function drawKinds() {
  const select = $("a-kinds");
  const charts = mk("optgroup");
  charts.label = "Charts with tables";
  const tables = mk("optgroup");
  tables.label = "Tables only";
  for (const kind of KINDS) {
    const group = kind.tableOnly ? tables : charts;
    group.append(new Option(kind.name, kind.kind));
  }
  select.replaceChildren(charts, tables);
  select.value = AN.kind;
  drawKindAbout();
  drawParams();
  optsSummary();
}
function drawKindAbout() {
  const k = KINDS.find((x) => x.kind === AN.kind);
  const box = $("a-kind-about");
  box.replaceChildren();
  if (!k.term) return;
  box.append(GLOSS[k.term][1]);
  if (k.term === "chisq")
    box.append(" Read the ", termTip("p", "p value"), ".");
  if (k.term === "logit")
    box.append(
      " Read the ",
      termTip("p", "p value"),
      " and ",
      termTip("odds", "odds ratio"),
      ".",
    );
}
$("a-kinds").onchange = () => {
  AN.kind = $("a-kinds").value;
  drawKindAbout();
  drawParams();
  optsSummary();
};
function factorDefault(p) {
  return p.def === "lemma" && !factorNames(false).includes("lemma")
    ? "token"
    : p.def;
}
function factorAbout(name) {
  return (AN.info?.factors || []).find((f) => f.name === name)?.about || "";
}
function factorSelect(id, names, def, optional, required = false) {
  const s = mk("select");
  s.id = id;
  if (optional || required)
    s.append(new Option(required ? "Choose a column" : "None", ""));
  s.required = required;
  for (const n of names) {
    const o = new Option(n, n);
    o.title = factorAbout(n);
    s.append(o);
  }
  if (def && names.includes(def)) s.value = def;
  return s;
}
function drawParams() {
  const box = $("a-params");
  const outcome = $("a-outcome-field");
  $("a-shared-fields").prepend(outcome);
  box.replaceChildren();
  const k = KINDS.find((x) => x.kind === AN.kind);
  $("a-outcome-label").textContent = k.outcomeAxis || OUTCOME_LABEL;
  outcome.hidden = !!k.allVariants;
  if (k.xAxis) box.append(setting("X-axis", k.xAxis));
  const names = factorNames(false);
  for (const p of k.params) {
    const w = mk("label");
    const lbl = mk("span", "lbl");
    lbl.append(p.term || p.note ? termTip(p.term, p.label, p.note) : p.label);
    w.append(lbl);
    const id = `p-${p.key}`;
    if (p.type === "factor" || p.type === "numeric")
      w.append(
        factorSelect(
          id,
          p.type === "numeric" ? factorNames(true) : names,
          factorDefault(p),
          p.optional,
          p.required,
        ),
      );
    else if (p.type === "int") {
      const i = mk("input");
      i.type = "number";
      i.min = 1;
      i.value = p.def;
      i.id = id;
      i.className = "w-24";
      w.append(i);
    } else if (p.type === "choice") {
      const s = mk("select");
      s.id = id;
      for (const [v, l] of p.options) {
        if (v !== "variant_group" || AN.info?.variant_groups?.length) {
          s.append(new Option(l, v));
        }
      }
      w.append(s);
    } else if (p.type === "factors") {
      const c = mk("div", "checks");
      c.id = id;
      c.innerHTML = names
        .filter((n) => n !== "document" && n !== "token")
        .map(
          (n) =>
            `<label title="${esc(factorAbout(n))}"><input type="checkbox" value="${esc(n)}"> ${esc(n)}</label>`,
        )
        .join("");
      w.className = "w-full";
      w.append(c);
    }
    box.append(w);
  }
  if (k.outcomeAxis) {
    const xAxis = k.params.findIndex((p) => p.label.startsWith("X-axis"));
    box.insertBefore(outcome, box.children[xAxis + 1] || null);
  }
}
function readParams() {
  const k = KINDS.find((x) => x.kind === AN.kind);
  const p = {};
  for (const q of k.params) {
    const el = $(`p-${q.key}`);
    if (q.type === "factors")
      p[q.key] = [...el.querySelectorAll("input:checked")].map((i) => i.value);
    else if (q.type === "int") p[q.key] = +el.value || q.def;
    else p[q.key] = el.value;
  }
  if ("by0" in p) {
    p.by = [p.by0, p.by1].filter(Boolean);
    delete p.by0;
    delete p.by1;
  }
  p.outcome = selectedOutcome();
  const group = $("a-outcome").selectedOptions[0]?.dataset.group;
  if (group && !k.allVariants) {
    p.outcome = group;
    p.outcome_column = "variant_group";
  }
  if (p.outcome !== "__any__" && $("a-denom").value) {
    p.denominator = $("a-denom").value;
  }
  p.zero = AN.info.zero;
  p.filters = Object.fromEntries(
    AN.filters
      .filter((f) => f.column && f.values.length)
      .map((f) => [f.column, f.values]),
  );
  p.derive = AN.derive.filter((d) => d.column && d.name);
  return { title: k.name, params: p };
}
function drawFilters() {
  const box = $("a-filters");
  box.innerHTML = "";
  AN.filters.forEach((f, n) => {
    const row = mk("div", "flex flex-wrap gap-2 items-center");
    const cols = (AN.info.factors || []).filter((x) => x.values.length);
    const s = factorSelect(
      "",
      cols.map((x) => x.name),
      f.column,
      true,
    );
    s.onchange = () => {
      f.column = s.value;
      f.values = [];
      drawFilters();
    };
    row.append(s);
    const fac = cols.find((x) => x.name === f.column);
    if (fac) {
      const c = mk("div", "checks");
      c.innerHTML = fac.values
        .map(
          (v) =>
            `<label><input type="checkbox" value="${esc(v)}" ${f.values.includes(v) ? "checked" : ""}> ${esc(v)}</label>`,
        )
        .join("");
      c.onchange = () => {
        f.values = [...c.querySelectorAll("input:checked")].map((i) => i.value);
      };
      row.append(c);
    }
    const x = mk("button", "chip", "remove");
    x.type = "button";
    x.onclick = () => {
      AN.filters.splice(n, 1);
      drawFilters();
    };
    row.append(x);
    box.append(row);
  });
  optsSummary();
}
$("a-addfilter").onclick = () => {
  AN.filters.push({ column: "", values: [] });
  drawFilters();
};
function drawDerive() {
  const box = $("a-derive");
  box.innerHTML = "";
  AN.derive.forEach((d, n) => {
    const row = mk("div", "flex flex-wrap gap-2 items-center");
    const cols =
      d.type === "bin"
        ? factorNames(true)
        : (AN.info.factors || []).map((x) => x.name);
    const s = factorSelect("", cols, d.column, true);
    s.onchange = () => {
      d.column = s.value;
      if (!d.touched) d.name = s.value ? `${s.value}_group` : "";
      drawDerive();
    };
    const name = mk("input");
    name.type = "text";
    name.value = d.name;
    name.placeholder = "new column name";
    name.className = "w-40";
    name.oninput = () => {
      d.name = name.value.trim();
      d.touched = true;
    };
    name.onchange = drawParams;
    const spec = mk("input");
    spec.type = "text";
    spec.className = "w-80";
    if (d.type === "bin") {
      spec.value = (d.edges || []).join(", ");
      spec.oninput = () => {
        d.edges = spec.value
          .split(/[,\s]+/)
          .filter(Boolean)
          .map(Number)
          .filter((x) => !isNaN(x));
      };
    } else {
      spec.value = Object.entries(d.map || {})
        .map(([a, b]) => `${a} => ${b}`)
        .join(", ");
      spec.oninput = () => {
        d.map = Object.fromEntries(
          spec.value
            .split(",")
            .map((p) => p.split("=>").map((x) => x.trim()))
            .filter((p) => p.length === 2 && p[0]),
        );
      };
    }
    const x = mk("button", "chip", "remove");
    x.type = "button";
    x.onclick = () => {
      AN.derive.splice(n, 1);
      drawDerive();
    };
    row.append(
      mk("span", "hint", d.type === "bin" ? "ranges of" : "rename values of"),
      s,
      mk("span", "hint", "into"),
      name,
      d.type === "bin"
        ? termTip(
            null,
            "cut at",
            "Numbers separated by commas. Example: [[0, 35, 55, 120]]",
          )
        : termTip(
            null,
            "renaming",
            "Write old => new, separated by commas. Example: [[Bogota => urban]], [[Cali => urban]]",
          ),
      spec,
      x,
    );
    box.append(row);
  });
  optsSummary();
  drawParams();
}
$("a-addbin").onclick = () => {
  AN.derive.push({ type: "bin", column: "", name: "", edges: [] });
  drawDerive();
};
$("a-addrecode").onclick = () => {
  AN.derive.push({ type: "recode", column: "", name: "", map: {} });
  drawDerive();
};
$("a-clear").onclick = () => {
  $("a-results").innerHTML = "";
};
function setting(label, value) {
  const field = mk("div", "min-w-0");
  field.append(
    mk("dt", "lbl", esc(label)),
    mk("dd", "break-words", esc(value)),
  );
  return field;
}
function settingsList(...fields) {
  const list = mk("dl", "flex flex-wrap gap-x-5 gap-y-2 text-xs");
  list.append(...fields);
  return list;
}
function analysisSettings(kind, params) {
  const k = KINDS.find((item) => item.kind === kind);
  const details = mk("details", "panel space-y-2");
  details.append(mk("summary", "text-xs font-semibold", "Settings used"));
  const fields = [];
  for (const p of k.params) {
    const key = p.key;
    const value =
      key === "by0" || key === "by1"
        ? params.by?.[Number(key.at(-1))]
        : params[key];
    const defaultValue = factorDefault(p) ?? p.options?.[0][0];
    if (
      value == null ||
      value === defaultValue ||
      (p.def == null && value.length === 0)
    )
      continue;
    const label = p.options?.find(([v]) => v === value)?.[1];
    fields.push(
      setting(p.label, label ?? ([].concat(value).join(", ") || "None")),
    );
  }
  if (params.outcome !== "__any__") {
    const outcome =
      params.outcome_column === "variant_group"
        ? `variant group ${params.outcome}`
        : params.outcome;
    fields.push(setting(k.outcomeAxis || OUTCOME_LABEL, outcome));
  }
  if (params.denominator === "target_zero") {
    fields.push(setting(DENOMINATOR_LABEL, TARGET_ZERO_LABEL));
  }
  for (const [column, values] of Object.entries(params.filters || {})) {
    fields.push(
      setting(`Filter by ${column}`, values.map(analysisValue).join(", ")),
    );
  }
  for (const d of params.derive || []) {
    const bin = d.type === "bin";
    const spec = bin
      ? [...d.edges].sort((a, b) => a - b).join(", ")
      : Object.entries(d.map || {})
          .map(([from, to]) => `${analysisValue(from)} => ${analysisValue(to)}`)
          .join(", ");
    fields.push(
      setting(
        `New column · ${d.name}`,
        `${bin ? "Ranges of" : "Rename values of"} ${d.column} · ${spec || "Keep original values"}`,
      ),
    );
  }
  if (!fields.length) return null;
  details.append(settingsList(...fields));
  return details;
}
function analysisValue(value) {
  return value.trim() && !/[,\"\n]/.test(value) ? value : JSON.stringify(value);
}
async function showAnalysis(state, kind, title, params) {
  const snapshot = structuredClone(params);
  const settings = analysisSettings(kind, snapshot);
  const r = await post(`/api/analysis/${kind}`, { state, params: snapshot });
  const card = mk("div", "panel out space-y-2");
  const head = mk("div", "flex items-center gap-3");
  head.append(mk("h3", "font-semibold", esc(title)));
  const x = mk("button", "chip ml-auto", "remove");
  x.type = "button";
  x.onclick = () => card.remove();
  head.append(x);
  card.append(head);
  if (settings) card.append(settings);
  renderItems(card, r.items);
  $("a-results").prepend(card);
}
const kindName = (kind) => KINDS.find((k) => k.kind === kind)?.name || kind;
async function loadSuggestions() {
  const list = $("a-steps");
  list.replaceChildren();
  AN.steps = [];
  $("a-runall").disabled = true;
  const state = S.model.state;
  let steps;
  try {
    steps = (await api(`/api/analysis/recommend?state=${state}`)).steps;
  } catch (e) {
    if (S.model?.state !== state) return;
    $("a-suggest-status").innerHTML =
      `<span class="err">${esc(e.message)}</span>`;
    return;
  }
  if (S.model?.state !== state) return;
  AN.steps = steps;
  AN.stepsState = state;
  AN.steps.forEach((st, i) => {
    const li = mk("li", "space-y-1");
    const head = mk("div", "flex flex-wrap items-center gap-2");
    const b = mk("span", "font-semibold", `${i + 1}. ${esc(st.title)}`);
    const kt = KINDS.find((k) => k.kind === st.kind)?.term;
    const kn = mk("span", "text-xs muted");
    kn.append(kt ? termTip(kt, kindName(st.kind)) : kindName(st.kind));
    head.append(b, kn);
    const run = mk("button", "chip", "Run");
    run.type = "button";
    run.dataset.step = i;
    run.onclick = () => runSteps([i]);
    head.append(run);
    li.append(head, mk("p", "hint", esc(st.why)));
    list.append(li);
  });
  $("a-runall").disabled = !AN.steps.length;
  $("a-suggest-status").textContent = "";
}
async function runSteps(which) {
  const btn = $("a-runall");
  const steps = AN.steps,
    state = AN.stepsState;
  if (!which.length || state !== S.model?.state) return;
  btn.disabled = true;
  try {
    // Cards prepend, so run last first to keep suggestion order top-down.
    for (const i of [...which].reverse()) {
      if (S.model?.state !== state) return;
      const st = steps[i];
      $("a-suggest-status").textContent = `Running ${i + 1}. ${st.title}`;
      await showAnalysis(
        state,
        st.kind,
        `Suggested ${i + 1}: ${st.title}`,
        st.params,
      );
    }
    $("a-suggest-status").textContent =
      `${which.length} result${which.length > 1 ? "s" : ""} below.`;
  } catch (e) {
    if (S.model?.state === state)
      $("a-suggest-status").innerHTML =
        `<span class="err">${esc(e.message)}</span>`;
  } finally {
    btn.disabled = !AN.steps.length || AN.stepsState !== S.model?.state;
  }
}
$("a-runall").onclick = () => runSteps(AN.steps.map((_, i) => i));
$("a-run").onclick = async () => {
  for (const select of $("a-params").querySelectorAll("select[required]")) {
    if (!select.reportValidity()) return;
  }
  const { title, params } = readParams();
  if (params.by?.length === 2 && params.by[0] === params.by[1]) {
    $("a-status").innerHTML =
      '<span class="err">Choose two different columns.</span>';
    return;
  }
  const btn = $("a-run");
  btn.disabled = true;
  $("a-status").textContent = "Running";
  try {
    await showAnalysis(S.model.state, AN.kind, title, params);
    $("a-status").textContent = "";
  } catch (e) {
    $("a-status").innerHTML = `<span class="err">${esc(e.message)}</span>`;
  } finally {
    btn.disabled = false;
  }
};
// ---- start ----
(async () => {
  buildForm();
  addTerms();
  try {
    const h = await api("/health");
    const v = h.versions || {};
    $("server-badge").textContent = "Server OK";
    $("server-badge").title =
      `torch ${v.torch || "-"}, transformers ${v.transformers || "-"}, stanza ${v.stanza || "-"}`;
  } catch (e) {
    $("server-badge").textContent = "Server unreachable";
  }
  DEFAULT = await api("/api/config/default").catch(() => ({}));
  pendingCfg =
    JSON.parse(localStorage.getItem(KEY + "config") || "null") || DEFAULT;
  await Promise.all([
    loadLanguages(pendingCfg.language).catch(() => {}),
    loadModels(),
  ]);
  if (S.files) {
    FILES = S.files.saved || [];
    $("files-status").textContent =
      `${FILES.length} files saved. ${S.files.docs} documents.`;
    api(`/api/states/${S.files.state}`).catch(() => {
      delete S.files;
      delete S.model;
      saveS();
      FILES = [];
      fillFileSelects();
      $("files-status").textContent =
        "Files expired on the server; add them again.";
    });
  }
  setConfig(pendingCfg);
  showProblems();
  if (S.model)
    $("run-status").innerHTML =
      `Last results kept. <a class="underline" href="#analysis">Go to step 4: Analysis</a>`;
  showView();
})();
