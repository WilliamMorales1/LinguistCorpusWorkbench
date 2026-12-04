# AGENTS.md

Corpus Workbench. Language-agnostic variationist linguistics web app: upload cleaned files, then two no-code GUI tabs: Model (slots + variants via parser + neural model or word list, gold scoring) and Analysis (stats, charts). For linguists who do not code. FastAPI backend, single-page HTML frontend, Docker.
CSC 4343 final project. UI and backend stay general: the Start tab offers English contractions across GUM genres and Spanish intensifiers across 24 Colombian interview excerpts. The Spanish demo uses the full `Hydragon123/spanish-intensifier-tagger` checkpoint.

## Course requirements (FinalProject.pdf)

App must:
1. Meet new and realistic need.
2. Browser frontend.
3. FastAPI backend, runs in Docker.
4. Use deep neural network model(s) for a task (own or third-party API).

Stages:
1. Idea sketch talk: motivation, user community size + commitment, technology maturity. Done.
2. Final talk with slides: recap of sketch, functionality list + design, live demo.

Submission:
1. Dockerfile + all source + docker config. Image builds and runs app, downloads weights.
2. Report PDF: design docs; tests run to validate app; reflection (dev experience, model capability, how well app delivers, test completeness, limitations).

Grading: novelty/benefit/impact; full functionality + how validated; learning (market/user, DNN capability).
Instructor feedback: useful for more users; more stats after model runs; fix plateauing F1; ship test/validation data so graders can confirm app works.

## Doc rules

- Two docs only: `AGENTS.md` (stable facts) and `STATE.md` (current phase plan + open items).
- Finished plan or phase: delete its plan and detail from `STATE.md`. Keep one status line in AGENTS.md. Record facts needed later (report numbers, gotchas) in AGENTS.md "Facts", terse.
- No new md files. Report material goes to "Facts".

## Core concepts

- Variable: phenomenon studied ((ING), intensification, future tense). Defined by Model tab settings (config JSON).
- Slot: one eligible context (envelope). Rate denominator = slots.
- Variant: value at slot. Zero is a variant.
- Factor: column of `slots`, linguistic (tagger/parser) or social (metadata sheet merged by doc id).
- Input: user uploads already-cleaned text; upload gives `docs` (one row per document). No cleaning step.
- Model run: Stanza parse; slot = token matching UPOS / lemma list / word regex (minus exclude); variant = model span (chosen labels) or word-list match on slot or within N words before; none = zero; optional slot_names (on-slot pattern => name), groups -> `variant_group`. Leaves `slots` (one row per slot) + `errors` (gold disagreements).
- Analysis reads stored `slots`. Never re-runs the model. Shared params: outcome (any variant, one variant, or one variant group), target-vs-zero denominator, filters, derived columns (bin, recode).
- Pitch: no single tool goes raw files -> custom tagger (rules or neural) -> variationist stats. LVS/Rbrul need pre-coded sheets; AntConc/LancsBox no models or regression; INCEpTION/doccano no stats. "LVS + AntConc + annotation tool, connected."

## Layout

- `app/main.py`: all routes. `/api/files` (upload -> state with `docs`, detected language), `/api/files/{fid}[/columns?name=]`, `/api/model/run` {state, config} -> {state, frames, report, seconds, slots, applied} (X-Run-Id), `/api/model/preview` (same body; first 40 slots or 400 sentences, KWIC left/slot/right, nothing stored), `/api/review/rows` {state, offset, limit, show all/applied/zero/edited, q, edits} (paged KWIC), `/api/review/save` {state, edits {row: {exclude}|{variant}}} -> child state step review, `/api/progress/{rid}`, `/api/config/default`, `/api/analysis/factors?state=`, `/api/analysis/{kind}` {state, params} -> {items}, `/api/states/{sid}[/{name}.csv]`, `/api/languages` (GET installed, POST download), `/api/models` (list, upload zip, HF import, delete, zip), `/api/demo/{config,load,files/*,sources,train.ipynb,train-data.zip}`, `/api/cancel/{id}`, `/health` {status, versions}. OpenAPI at `/docs`.
- `app/tagger.py`: `run(docs, cfg, cwd, models_root, progress, preview=0)` -> (slots, report). `DEFAULT` config; long paragraphs chunked (2k chars).
- `app/jobs.py`: model run in child python (pickle in/out), RLIMIT_AS 6 GB + CPU, Stop kills child, progress file `$DATA_DIR/progress/<rid>.json`, HF offline env. `app/cancel.py`: Stop (X-Run-Id, 499).
- `app/analysis.py`: kinds summary, rates, variants, chisq, logit (statsmodels, LR tests), speakers, trend, collocates, ca; items table/text/png. Runs in server process on cached slots.
- `app/review.py`: token review; edits keyed by row of base model slots, kept in review meta; variant_group recomputed; full runs store `slot_at` (char offset, skipped as factor).
- `app/states.py`: frames per run as gzipped split JSON `$DATA_DIR/states/<id>/`, meta (step, parent, files, config, report, seconds, versions); newest 200.
- `app/files.py`: uploads `$DATA_DIR/uploads/<id>/`, zips unpacked under zip stem folder, `..`/dot paths dropped; text readers -> `docs` (doc, file, text, reader meta). csv/xlsx/json not docs (metadata or model training records).
- `app/models.py`: registry `$DATA_DIR/models/<name>/` (HF folders), seeded from `app/demo/models/`.
- `app/plugins/readers/` (txt, md, csv/tsv, xlsx, json/jsonl, docx, pdf, html, eaf, TextGrid, cha, srt/vtt, conllu, TEI), `app/corpus.py` (zip expand, ignore rules).
- `app/static/index.html`: UI (Tailwind, vanilla JS, no editor). Tabs (hash routes): Start (#start: overview, glossary, English and Spanish demos -> load + open Run), 1. Files (#files: text, language, and speaker data upload/settings), 2. What to find (#find: slots and variants; rare options in "More options" details; save/load settings JSON collapsed), 3. Run (#run: plain summary of files + settings with change links, Run/Preview 40 slots (KWIC)/Stop, progress, results, csv; "Check and correct slots" panel: keep box, variant input, show filter, search, 50/page, save -> Analysis uses corrected state), 4. Analysis (#analysis: output picker grouped into charts with tables and tables only, axes and optional legend where applicable, collapsed "Options for every analysis" (outcome, filters, new columns) with one-line summary, result cards showing nondefault settings), Models (#models: list, upload zip, HF import, Colab train links and scoring notebook). Ticks on Files/Run tabs when done. Config in localStorage, state ids in sessionStorage (`cw.v3.*`).
- `app/demo/`: English GUM contraction preset, sources, and 24 texts plus `genres.csv`. `spanish/`: 24 cleaned interview excerpts, speaker metadata, model preset, native XLM-R inference, and pinned checkpoint downloader. `data/train/` and `train.ipynb`: optional Spanish BIO example and exact-span evaluation.
- `tests/eval/`: tokenizer A/B, `int_gold.py` -> True Values, `build_dev_variables.py <ud_dir>` -> `tests/dev/`.
- `tests/dev/`: non-intensifier dev cases (en future/relativizer/quotative from GUM spoken, fr ne from ParisStories, ja ra-nuki hand-written); `cases.json` + `test_dev_variables.py`, skipped unless DEV_CASES=1 (~10 min, tmux).
- `tests/`: pytest plus `ui_smoke.mjs` (headless Chromium via CDP: Files language detection and speaker metadata, word-list run, settings JSON, demo preview + Stop + progress + full run, token review, analysis cards, Models).

## Run

- Docker: `docker compose up --build` -> :8000. One service, volume `data`. Stanza en and es baked in image (`/code/stanza_resources`). The Spanish demo downloads its pinned 2.25 GB checkpoint on first use into the data volume's HF cache. English needs no checkpoint download.
- Build long: tmux per global rule.
- Dev container `ia-dev` (:8001, reload, image final-web, ro mounts app/tests/sample_corpus, /silver = `~/Public/SpanishIntensifiers/data/text`, `--memory 6g`). Data dir holds stanza es under `/code/data/stanza`.
  - Recreate: `docker run -d --name ia-dev -p 8001:8000 --memory 6g --memory-swap 6g -v $PWD/app:/code/app:ro -v $PWD/tests:/code/tests:ro -v $PWD/sample_corpus:/code/sample_corpus:ro final-web uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload` then `docker exec ia-dev pip install --user pytest`.
  - Tests: `docker exec ia-dev python -m pytest -q -p no:cacheprovider tests` (~90 s; tests use temp DATA_DIR).
  - UI smoke: `node tests/ui_smoke.mjs http://localhost:8001 <existing outdir>` (~4 min).
- Local conda envs lack torch + fastapi together; use container.

## Rules

- Analysis reads stored DataFrames; never re-run a model.
- Every state records parent, config, package versions.
- No user code execution. Settings are data (config JSON).
- Language logic only in user config or `app/demo/`.
- Never commit tokens or `.env`.
- Verify end to end (pytest + UI smoke) before done.
- Heavy training / full-corpus inference: Colab/Kaggle.

## Status

Phases 0-6 done (readers, cleaning, rules, analysis, neural train/eval, R sidecar, report PDF); details in old backups (`~/Backups/Final-pre-N-2026-11-29.tgz`, `../Final_pre_cells_backup.tar.gz`).
N notebook rework done 2026-11-29: settings/recipes/forms/rule engine/stats modules/R sidecar/Pyodide removed; 3 Python cells + states + Models tab + Colab train notebook. 40 pytest, dev UI smoke OK; image not rebuilt. Report text still describes old app.
Cleaning cell removed 2026-11-30: demo docx -> cleaned txt (old clean.py regex), speakers merge moved to analysis cell. Same 421 slots, F1 .866. 40 pytest + dev UI smoke OK.
G no-code GUI done 2026-11-30: cells/sandbox/code_intel/Monaco removed; tagger.py + jobs.py + analysis.py, Model/Analysis tabs. 36 pytest + UI smoke OK on dev and rebuilt prod image.
Novice UX fixes done 2026-12-01: low-memory parse batches, paragraph mode (auto/line/blank), deprel filters, accent fold, add-files upload, ETA, sheet key match count, plain-language warnings, logit speaker clustering (>= 20 groups), APA p. 36 pytest + UI smoke on dev and prod.
Demo txt cleanup done 2026-12-01: edited to fluent text (caps, punctuation, accents, false starts/stutters/fillers/self-repairs removed, interviewer lines removed; intensifier repeats like "muy, muy" kept). 41k -> 35k chars, 401 slots, F1 .866. 36 pytest + dev UI smoke OK; prod image not rebuilt.
Tabbed UI done 2026-12-01: Model tab split into Start / Files / What to find / Run / Models; rare options collapsed; Run summary; analysis shared options collapsed. 36 pytest + dev UI smoke OK; prod image not rebuilt.
Chart style done 2026-12-01: ORO look (serif, palette, dashed value grid, white bar edges, value labels, markers + linestyles, legends outside), dpi 200 (PNG 65-155 KB), process-wide rcParams. 36 pytest + dev UI smoke OK; prod image not rebuilt.
What to find rework done 2026-12-02: variable-kind presets (alternation/presence/form), slot mode variants, relation/feature/head/dependent rules, empty POS = all, window side + scope (window/dependents/linked), slot forms, lemma value, word-boundary fix (apostrophes, no-space scripts), language names, model language warning, new factors (feats, subject, prev/next word). 46 pytest + dev UI smoke OK; prod image not rebuilt.

Slot preview (B8) done 2026-12-02: Preview 40 slots on Run tab, demo preview 15 s (2 of 8 docs, 70 sents). 49 pytest + dev UI smoke OK; prod image not rebuilt.
Token review (B9) done 2026-12-02: Run tab review panel, drop slot / change variant, saved as child state (step review), Analysis uses it. 50 pytest + dev UI smoke OK; prod image not rebuilt.
Files setup and training evaluation updated 2026-12-03: language and speaker-sheet settings moved to Files; upload-time language guess with manual override; removed model scoring controls and in-app scoring data. The Models notebook reports exact-span precision, recall, and F1 on development and test sets. Full pytest: 50 passed, 5 skipped; final API retest: 9 passed; UI smoke passed.
Model subword span fix 2026-12-03: predictions expand to full Unicode words and BIO I- labels join across whitespace; 51 pytest + 5 skipped and dev UI smoke pass. XLM-R exact-span F1 still needs verification.
Txt speaker prefixes + demo tables done 2026-12-03: Files option removes `Speaker: ` per turn and records speaker factor; Analysis demo button shows 4 preset result cards after demo run. 53 pytest + 5 skipped and dev UI smoke pass.
Public UI terminology updated 2026-12-03: token / envelope of variation replace slot; API fields kept for compatibility. `final_tables` Docker volume removed after checking no containers used it. 53 pytest + 5 skipped and dev UI smoke pass.

English demo, report, and six-slide deck updated. Full dev pytest: 53 passed, 5 skipped. Chromium smoke passed. Fresh Docker image passed offline demo, analysis, and both CSV exports. Browser exports use `tokens.csv`; legacy `slots.csv` and JSON keys remain available.

Wikipedia demo replaces fictional transcripts. ORO-inspired topic rates, modifier shares, and adjective collocates. Rebuilt report and slides. Full pytest: 53 passed, 5 skipped. Chromium and offline Docker passed.

GUM speech demo replaces Wikipedia. Full pytest: 53 passed, 5 skipped. Chromium smoke passed. Report and slides rebuilt.

GUM negative contraction demo replaces speeches. Full pytest: 53 passed, 5 skipped. Chromium smoke and offline Docker preview passed. Report and slides rebuilt. Local Compose updated.

Run defaults to four CPU threads or the available affinity count if lower. What to find has POS and dependency parsing toggles, both on by default. Full dev pytest: 54 passed, 5 skipped. Chromium smoke passed.

Interface copy shortened across six tabs (1,489 to 636 template words). Full dev pytest: 54 passed, 5 skipped. Chromium smoke passed.

Analysis cards show submitted settings for demo and manual runs. Outcome controls reflect the analysis. Full dev pytest: 54 passed, 5 skipped. Chromium smoke passed.

Analysis chart controls use axes and optional legends. Demo cards use stored variant groups and lemmas. Result cards omit defaults. Full dev pytest: 54 passed, 5 skipped. Chromium smoke passed.

Analysis picker groups formats by output. Result cards use format names for manual runs. Full dev pytest: 54 passed, 5 skipped. Chromium smoke passed.

Spanish intensifier demo uses the full pinned XLM-R checkpoint. Removed bundled ALBERT. Full pytest: 54 passed, 5 skipped. Both Chromium demos and Spanish offline Docker passed. Report and six-slide deck rebuilt with native TikZ.

Spanish demo expanded to 24 speakers. First use downloads the model. Collocate charts hide zero rates. Pytest: 55 passed, 5 skipped. Chromium and fresh Docker download passed. Slides and report rebuilt.

## Facts (report material)

- Spanish XLM-R demo on dev CPU: 24 excerpts, 1,199 candidates, 158 intensified (13.2%), 167.1 s. Regression used 24 speaker clusters. Both chi-square tables met the expected-count threshold. Some excerpts overlap the development corpus.

- Real-corpus novice run (dev CPU): 7 transcripts, 62k chars, 105-124 s, 504 slots, 111 (22.0%) with variant; chisq Gender p .627, Edu .055, Corpus .162; CA chi2 56.93 df 16 p < .0001. Run-time ETA = 15 s + chars / 800.
- Contraction demo: 24 GUM texts, 141 candidates in 113 s on dev CPU. Contracted shares: conversation 56/65, fiction 37/55, textbook 3/21. Across genres: do 58/72, be 10/29.
- Earlier speech demo: eight GUM excerpts. Preset finds subject relative markers `that` and `which`. Review for restrictive meaning and inanimate antecedents. Demo cards show marker rates and shares by speech type and clause predicates. Dev run flagged 30 candidates (25 that, 5 which) in 62 s.
- Earlier Spanish demo GUI run (CPU): 42-62 s, 401 slots, 127 applied (31.7%), F1 .866 (raw txt: 437 / 126; older Stanza es pos model: 421 / 125) (gold also scores spans: 500 sents, 23 with disagreements).
- Old demo cells (ia-dev CPU): cell 1 23 s (stanza + es-int-albert, 421 slots, True Values exact span P .813 R .926 F1 .866, tp 87 fp 20 fn 7), cell 2 2.8 s (29.7% intensified; age_group chi2 11.00 df 2 p .004, Edu 10.20 df 1 p .001, Gender p .688; logit + bar plot).
- Train notebook (`app/demo/train.ipynb`): CPU 16 s, dev F1 .87-.93, test .77-.80 (runs vary); its zip uploaded, run in cell 1: True Values P .879 R .926 F1 .902. Demo train data 111/39/62 sents (S01-04 / S05-06 / S07-08), 71/20/12 INT spans.
- Gotcha: albert tokenizer breaks in transformers 5; notebook pins `transformers>=4.46,<5` and saves tokenizer as PreTrainedTokenizerFast (no spiece.model), loads in 4.57 and 5.24.
- Tokenizer A/B (500 gold rows, Colab T4): regex host F1 .964 vs Stanza .965; Stanza 2311 s vs regex 0.1 s.
- Old app True Values: rules P .851 R .968 F1 .905; es-int-albert (trained on rule weak labels) F1 .886 (token-level eval); XLM-R large P .917 R .819 F1 .865. Rule = ceiling for model trained on rule output (cause of F1 plateau).
- Gotcha: Stanza es pos `combined_charlm.pt` changes between downloads (same name, new md5) -> slot count drift; tests accept 370-430 slots.
- Gotchas: Stanza superlinear on >2k char paragraphs (chunk; demo txt one turn per paragraph, single-newline joins OOM at 6 GB); ia-dev 3g cap OOM at model load; editing .py on ia-dev during long request triggers reload.
- Dev cases: 2026-12-01 0/5 pass; 2026-12-02 1/5 (agreement future .83, relativizer .905, quotative .44, ne .567, ra-nuki .81), ~16 min.
- Gotcha: Stanza es lemma of "muy" = "mucho". Stanza fr 320 MB, ja 340 MB. Empty or omitted slots.upos = every POS.
- Earlier Spanish demo data: 8 speakers from real training corpus, ~900-word excerpts, IDs S01-S08, first names scrubbed. Other names inside text not scrubbed.
- User community (sketch): "just a few other linguists".
- Sources: LVS (scholarworks.iu.edu c23a92f9), Rbrul manual (talkbank), Johnson 2009 GoldVarb, Variationist FBK arXiv 2406.17647, CQPweb, #LancsBox X, ALANNO arXiv 2211.06224. Terminology: Bleaman & Kommerell 2024 DOI 10.1515/lingvan-2023-0157 describes envelope of variation and tokens of the variable.
